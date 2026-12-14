"""Local Qwen2.5 adapter learning curves and held-out comparisons."""

import gc
import hashlib
import json
import random

from crateprep.semantic import semantic_prompt

from .holdout import scores, write_csv
from .learn import allowed, digest, load, save
from .public import suite


def filehash(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def identity(base):
    return {
        f.name: filehash(f)
        for f in sorted(base.iterdir())
        if f.suffix in (".safetensors", ".json", ".txt") and f.is_file()
    }


def setup(base, cpu, seed):
    import torch
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        set_seed,
    )

    set_seed(seed)
    opts = {"local_files_only": True, "use_safetensors": True}
    if cpu:
        torch.set_num_threads(6)
        opts["torch_dtype"] = torch.bfloat16
    else:
        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
            raise ValueError("QLoRA requires BF16 CUDA. Use --cpu for BF16 LoRA.")
        opts.update(
            device_map={"": 0},
            torch_dtype=torch.bfloat16,
            quantization_config=BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
            ),
        )
    tok = AutoTokenizer.from_pretrained(base, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(base, **opts)
    if model.config.model_type != "qwen2" or tok.eos_token != "<|im_end|>":
        raise ValueError("Requires Qwen2 ChatML")
    return model, tok


def encode(tok, row):
    prefix = tok.encode(row["prompt"], add_special_tokens=False)
    answer = tok.encode(row["answer"], add_special_tokens=False) + [tok.eos_token_id]
    if not prefix or len(prefix) + len(answer) > 2048:
        raise ValueError("Outside token budget")
    return prefix + answer[:-1], answer


def loss(model, encoded):
    import torch

    ids, answer = encoded
    x = torch.tensor([ids], device=model.device)
    y = torch.tensor(answer, device=model.device)
    logits = model(input_ids=x, logits_to_keep=len(answer), use_cache=False).logits[0]
    return torch.nn.functional.cross_entropy(logits.float(), y)


def classify(model, tok, prompt, task):
    from .constraints import restrict
    import torch

    ids = tok.encode(prompt, add_special_tokens=False)
    if len(ids) > 2028:
        return "invalid"
    x = torch.tensor([ids], device=model.device)
    with torch.inference_mode():
        out = model.generate(
            x,
            attention_mask=torch.ones_like(x),
            max_new_tokens=20,
            prefix_allowed_tokens_fn=restrict(tok, task, len(ids)),
            do_sample=False,
            pad_token_id=tok.eos_token_id,
            temperature=None,
            top_k=None,
            top_p=None,
        )
    label = tok.decode(out[0, len(ids) :], skip_special_tokens=True).strip()
    return label if allowed(task, label) else "invalid"


def run(a, train, val, size, basehash):
    import peft
    import torch
    import transformers
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

    out = a.out / str(size)
    out.mkdir()
    model, tok = setup(a.base, a.cpu, a.seed)
    if not a.cpu:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(
        model,
        LoraConfig(
            task_type="CAUSAL_LM",
            r=8,
            lora_alpha=16,
            lora_dropout=0.05,
            target_modules="all-linear",
        ),
    )
    optim = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad), lr=0.0001
    )
    inputs = [encode(tok, r) for r in train[:size]]
    valid = [encode(tok, r) for r in val]
    history = []
    rng = random.Random(a.seed)
    for epoch in range(a.epochs + 1):
        values = []
        if epoch:
            model.train()
            rng.shuffle(inputs)
            for x in inputs:
                optim.zero_grad(set_to_none=True)
                err = loss(model, x)
                if not torch.isfinite(err):
                    raise ValueError("Nonfinite loss")
                err.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optim.step()
                values.append(err.item())
        model.eval()
        with torch.no_grad():
            vl = sum(loss(model, x).item() for x in valid) / len(valid)
        history.append(
            {
                "samples": size,
                "epoch": epoch,
                "train_loss": sum(values) / size if values else None,
                "validation_loss": vl,
            }
        )
        print(history[-1], flush=True)
        write_csv(out / "epochs.csv", history)
    model.save_pretrained(out, save_embedding_layers=False)
    config = {
        "base": basehash,
        "adapter": identity(out),
        "train_sha256": digest(train[:size]),
        "validation_sha256": digest(val),
        "holdout_sha256": digest(suite("holdout")),
        "seed": a.seed,
        "epochs": a.epochs,
        "samples": size,
        "lr": 0.0001,
        "mode": "cpu-lora" if a.cpu else "nf4-qlora",
        "versions": {
            "torch": torch.__version__,
            "peft": peft.__version__,
            "transformers": transformers.__version__,
        },
    }
    save(out / "run.json", dict(config, run_id=digest(config)))
    return history[-1]


def sweep(a):
    rows = load(a.dataset)
    train = [r for r in rows if r["split"] == "train"]
    val = [r for r in rows if r["split"] == "validation"]
    random.Random(a.seed).shuffle(train)
    sizes = a.sizes or [len(train)]
    if (
        not 0 < min(sizes) <= max(sizes) <= len(train)
        or len(set(sizes)) != len(sizes)
        or a.epochs < 1
    ):
        raise ValueError("Invalid sweep")
    a.out.mkdir(parents=True)
    basehash = identity(a.base)
    curve = []
    for size in sorted(sizes):
        curve.append(run(a, train, val, size, basehash))
        write_csv(a.out / "curve.csv", curve)
        gc.collect()


def restore(base, adapter, cpu):
    from peft import PeftModel

    basehash = identity(base)
    model, tok = setup(base, cpu, 42)
    version = digest(basehash)
    if adapter:
        meta = json.loads((adapter / "run.json").read_text())
        version = meta.pop("run_id")
        if (
            digest(meta) != version
            or basehash != meta["base"]
            or any(filehash(adapter / k) != v for k, v in meta["adapter"].items())
        ):
            raise ValueError("Adapter or base mismatch")
        model = PeftModel.from_pretrained(model, adapter, is_trainable=False)
    return model.eval(), tok, version


def evaluate(a):
    import torch

    from crateprep.relations import classify as flow
    from crateprep.relations import parse, relation_prompt

    from .holdout import evaluate as measure
    from .learn import WORDS

    model, tok, version = restore(a.base, a.adapter, a.cpu)
    if a.cpu:
        torch.set_num_threads(3)
    labels = []

    def predict(packet):
        label = classify(model, tok, semantic_prompt(packet), "semantic")
        labels.append(label)
        print(len(labels), label, flush=True)
        return label.split("|") if label != "invalid" else ["unknown", "unknown"]

    rows = measure(a.cache, True, predict)
    for row, label in zip(rows, labels):
        row["raw_model"] = label
    challenge = []

    def flow_model(target, snippets):
        word = classify(model, tok, relation_prompt(target, snippets), "flow")
        answers.append(word)
        return {v: k for k, v in WORDS.items()}.get(word, "N")

    for name, src, content, target, gold in suite("challenge"):
        answers = []
        pred = flow(src, target, parse(src, content.encode()), flow_model, compare=True)
        challenge.append(
            {
                "id": name,
                "gold": gold,
                "rules": pred["rules"],
                "model": answers[0] if answers else "invalid",
                "hybrid": pred["hybrid"],
            }
        )
    a.out.mkdir(parents=True)
    write_csv(a.out / "challenge.csv", challenge)
    write_csv(a.out / "holdout-results.csv", rows)
    result = {
        "model": version,
        "suite": digest([suite("holdout"), suite("orcids"), suite("challenge")]),
        "inference": "bf16-cpu" if a.cpu else "nf4-cuda",
        "challenge": challenge,
        "scores": scores(rows),
        "invalid": labels.count("invalid"),
        "rows": rows,
    }
    for key in ("model", "hybrid", "rules"):
        result["scores"]["flow_" + key] = {
            "hits": sum(
                r[key] == (WORDS[r["gold"]] if key == "model" else r["gold"])
                for r in challenge
            ),
            "scored": len(challenge),
        }
    result["flow_invalid"] = sum(r["model"] == "invalid" for r in challenge)
    save(a.out / "evaluation.json", result)
    print(result["scores"])


def compare(before, after):
    a, b = [json.loads(path.read_text()) for path in (before, after)]
    if a["suite"] != b["suite"] or [r["id"] for r in a["rows"]] != [
        r["id"] for r in b["rows"]
    ]:
        raise ValueError("Different evaluation inputs")
    if a.get("inference") != b.get("inference") or {
        k: v.get("scored") for k, v in a["scores"].items()
    } != {k: v.get("scored") for k, v in b["scores"].items()}:
        raise ValueError("Incompatible scores or precision")
    changes = {k: b["scores"][k]["hits"] - v["hits"] for k, v in a["scores"].items()}
    print(
        json.dumps(
            {"hit_deltas": changes, "invalid_delta": b["invalid"] - a["invalid"]}
        )
    )
    return int(
        min(changes.values()) < 0
        or b["invalid"] > a["invalid"]
        or b.get("flow_invalid", 0) > a.get("flow_invalid", 0)
    )


class AdapterModel:
    """Optional Hugging Face backend with the same label contract as GGUF."""

    def __init__(self, base, adapter, cpu, policy_path=None):
        self.model, self.tok, self.digest = restore(base, adapter, cpu)

        from .selective import check, Decoder

        self.decisions = []
        self.policy = None
        if (
            policy_path is None
            and adapter is not None
            and (adapter / "policy.json").is_file()
        ):
            policy_path = adapter / "policy.json"
        if policy_path is not None:
            self.policy = json.loads(policy_path.read_text())
            check(self.policy, self.digest)
            self.decoder = Decoder(self.model, self.tok)

    def select(self, prompt, task, target=None):
        from .selective import decide

        result = []
        if len(self.tok.encode(prompt, add_special_tokens=False)) > 2028:
            self.decisions.append(dict(target=target, reason="outside context budget"))
            return ["unknown", "unknown"] if task == "semantic" else ["none"]
        for field, values in self.decoder.batch([prompt], task).items():
            value, score = values[0]
            accepted = decide(field, value, score, self.policy)
            self.decisions.append(
                dict(
                    target=target,
                    field=field,
                    raw=value,
                    confidence=score,
                    threshold=self.policy["thresholds"][field],
                    selected=accepted,
                )
            )
            result.append(accepted)
        return result

    def predict_tags(self, packet):
        if self.policy is not None:
            return self.select(semantic_prompt(packet), "semantic")
        answer = classify(self.model, self.tok, semantic_prompt(packet), "semantic")
        return answer.split("|") if answer != "invalid" else ["unknown", "unknown"]

    def __call__(self, target, snippets):
        from crateprep.relations import relation_prompt

        from .learn import WORDS

        prompt = relation_prompt(target, snippets)
        answer = (
            self.select(prompt, "flow", target)[0]
            if self.policy is not None
            else classify(self.model, self.tok, prompt, "flow")
        )
        return {v: k for k, v in WORDS.items()}.get(answer, "N")
