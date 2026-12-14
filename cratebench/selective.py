"""Constrained Qwen label choices and validation-only selective prediction."""

import json, math
from crateprep.semantic import DOMAINS, METHODS
from .learn import WORDS, digest

FIELDS = {
    "domain": [*DOMAINS, "unknown"],
    "method": [*METHODS, "unknown"],
    "access": list(WORDS.values()),
}
TARGET = 0.9
MINIMUM = 10


def choose_threshold(samples, target=TARGET, minimum=MINIMUM):
    """Maximise accepted examples subject to observed precision. Never split ties."""
    ordered = sorted(samples, reverse=True)
    threshold = None
    hits = 0
    for i, (score, correct) in enumerate(ordered, 1):
        hits += int(correct)
        if i < len(ordered) and score == ordered[i][0]:
            continue
        if i >= minimum and hits / i >= target:
            threshold = score
    return threshold


def fit_policy(rows, version):
    if not rows or any(r["suite"] != "validation" for r in rows):
        raise ValueError("Calibration must only use validation rows")
    limits = {}
    for field in FIELDS:
        samples = [
            (r["confidence"], r["prediction"] == r["gold"])
            for r in rows
            if r["field"] == field
            and r["gold"] != "unknown"
            and r["prediction"] not in ("unknown", "none")
            and r["rules"] in ("unknown", "none")
            and r["eligible"]
        ]
        limits[field] = choose_threshold(samples)
    return dict(
        model=version,
        language=digest(FIELDS),
        thresholds=limits,
        target=TARGET,
        minimum=MINIMUM,
        validation=digest(rows),
    )


def check(policy, version):
    if (
        policy["model"] != version
        or policy["language"] != digest(FIELDS)
        or set(policy["thresholds"]) != set(FIELDS)
    ):
        raise ValueError("Wrong model or vocabulary for thresholds")
    for x in policy["thresholds"].values():
        if x is not None and (type(x) not in (int, float) or not 0 <= x <= 1):
            raise ValueError("Invalid threshold")


def decide(field, prediction, confidence, policy):
    limit = policy["thresholds"][field]
    if (
        prediction not in FIELDS[field]
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Invalid prediction")
    if limit is not None and confidence >= limit:
        return prediction
    return "none" if field == "access" else "unknown"


class Decoder:
    """One branching token per choice, with all remaining label tokens forced."""

    def __init__(self, model, tok):
        self.model = (
            model.get_base_model() if hasattr(model, "get_base_model") else model
        )
        self.tok = tok
        enc = lambda s: tok.encode(s, add_special_tokens=False)
        self.starts = {}
        for field, names in FIELDS.items():
            first = [enc(s)[0] for s in names]
            if len(set(first)) != len(names):
                raise ValueError("Labels must have distinct first tokens")
            self.starts[field] = first
        self.prefix = {d: enc(d + "|") for d in FIELDS["domain"]}
        for d, p in self.prefix.items():
            for m in FIELDS["method"]:
                if enc(d + "|" + m) != p + enc(m) or enc(d)[0] != p[0]:
                    raise ValueError("Tokenizer requires a different grammar")

    def shared(self, prompts):
        """Cache an identical prompt prefix for offline batches of one model."""
        import os, torch

        ids = [self.tok.encode(p, add_special_tokens=False) for p in prompts]
        prefix = os.path.commonprefix(ids)[: min(map(len, ids)) - 1]
        if not prefix:
            return None
        with torch.inference_mode():
            cache = self.model.model(
                input_ids=torch.tensor([prefix], device=self.model.device),
                use_cache=True,
            ).past_key_values
        return prefix, cache

    def batch(self, prompts, task, shared=None):
        import torch

        if task not in ("flow", "semantic"):
            raise ValueError(task)
        with torch.inference_mode():
            m = self.model

            def pick(field, h):
                w = m.lm_head.weight[self.starts[field]]
                scores = torch.nn.functional.linear(h, w).float().softmax(-1)
                conf, idx = scores.max(-1)
                return [
                    (FIELDS[field][j], v) for j, v in zip(idx.tolist(), conf.tolist())
                ]

            ids = [self.tok.encode(p, add_special_tokens=False) for p in prompts]
            width = max(map(len, ids))
            if width > 2028 or min(map(len, ids)) == 0:
                raise ValueError("Outside context budget")
            from transformers import DynamicCache

            cached = None
            skip = 0
            if shared:
                prefix, kv = shared
                skip = len(prefix)
                if not all(v[:skip] == prefix and len(v) > skip for v in ids):
                    raise ValueError("Incompatible prefix")
                cached = DynamicCache()
                for j, (k, v) in enumerate(kv):
                    cached.update(
                        k.expand(len(ids), -1, -1, -1),
                        v.expand(len(ids), -1, -1, -1),
                        j,
                    )
            lengths = torch.tensor(list(map(len, ids)), device=m.device)
            x = torch.tensor(
                [[self.tok.eos_token_id] * (width - len(v)) + v[skip:] for v in ids],
                device=m.device,
            )
            indices = torch.arange(width, device=m.device)[None, :]
            mask = (
                (indices < skip) | (indices >= skip + width - lengths[:, None])
            ).long()
            pos = (mask.cumsum(-1) - 1).clamp(min=0)
            out = m.model(
                input_ids=x,
                attention_mask=mask,
                position_ids=pos[:, skip:],
                past_key_values=cached,
                use_cache=bool(shared) or task == "semantic",
            )
            h = out.last_hidden_state[:, -1]
            if task == "flow":
                return {"access": pick("access", h)}
            domain = pick("domain", h)
            suffix = [self.prefix[d] for d, _ in domain]
            lengths2 = torch.tensor(list(map(len, suffix)), device=m.device)
            y = torch.nn.utils.rnn.pad_sequence(
                [torch.tensor(v, device=m.device) for v in suffix], batch_first=True
            )
            indices = torch.arange(y.shape[1], device=m.device)
            mask2 = torch.cat(
                [mask, (indices[None, :] < lengths2[:, None]).long()], dim=1
            )
            second = m.model(
                input_ids=y,
                attention_mask=mask2,
                position_ids=lengths[:, None] + indices[None, :],
                past_key_values=out.past_key_values,
                use_cache=True,
            )
            method = pick(
                "method",
                second.last_hidden_state[
                    torch.arange(len(ids), device=m.device), lengths2 - 1
                ],
            )
            return dict(domain=domain, method=method)
