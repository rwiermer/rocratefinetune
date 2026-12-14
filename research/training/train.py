"""Fit rank-16 final MLP LoRA adapters on constrained label choices."""

import json
import random
import sys
from pathlib import Path

import peft
import torch
import transformers
from peft import LoraConfig, get_peft_model

from cratebench.learn import digest, load, save
from cratebench.selective import FIELDS, Decoder
from cratebench.training import identity, setup
from research.corpus.assemble import extra
from research.corpus.records import rows
from research.paths import DATA, MODELS


def train(arm):
    seed = 42
    root = MODELS / arm
    base = Path("big")
    hashes = identity(base)
    assert hashes == json.loads((MODELS / "bases.json").read_text())["large"]
    original = load(DATA / "previous")
    data = original if arm == "control" else rows()
    cache = {}
    for part in (
        ["previous"] if arm == "control" else ["previous", "metadata", "compendia"]
    ):
        f = torch.load(part + "-branch.pt", weights_only=True)
        assert f["base"] == hashes and f["records"] == digest(
            original if part == "previous" else extra(part)
        )
        cache.update(f["features"])
    assert len(cache) == len(data)
    m, tok = setup(base, True, seed)
    torch.set_num_threads(4)
    cfg = LoraConfig(
        task_type="CAUSAL_LM",
        target_modules=["down_proj"],
        layers_to_transform=[27],
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
    )
    model = get_peft_model(m, cfg)
    dec = Decoder(model, tok)
    head = {k: m.lm_head.weight[ids].detach().float() for k, ids in dec.starts.items()}
    layer = m.model.layers[-1].mlp.down_proj
    params = [p for p in model.parameters() if p.requires_grad]
    assert len(params) == 2
    lr = 0.0005
    optimizer = torch.optim.AdamW(params, lr=lr)
    trainrows = [r for r in data if r["split"] == "train"]
    valid = [r for r in data if r["split"] == "validation"]
    balanced = arm == "balanced"
    if balanced:
        from research.corpus.sampling import Stop, partition, stratify

        pool, valid = partition(data)
        stop = Stop()
        print(
            "train/dev",
            len(pool),
            len(valid),
            set(x["task"] for x in valid),
            flush=True,
        )
    rng = random.Random(seed)

    def loss(batch):
        grouped = {k: [] for k in FIELDS}
        for row in batch:
            z, h = cache[row["id"]]
            fields = ["domain", "method"] if row["task"] == "semantic" else ["access"]
            for i, (name, answer) in enumerate(
                zip(fields, row["answer"].split("|"), strict=True)
            ):
                grouped[name].append((z[i], h[i], FIELDS[name].index(answer)))
        errors = []
        for name, group in grouped.items():
            if not group:
                continue
            z, h, y = zip(*group)
            delta = (
                layer.lora_B["default"](
                    layer.lora_A["default"](
                        layer.lora_dropout["default"](torch.stack(z).float())
                    )
                )
                * layer.scaling["default"]
            )
            adapted = m.model.norm((torch.stack(h).float() + delta).bfloat16()).float()
            logits = adapted @ head[name].T
            errors.append(
                torch.nn.functional.cross_entropy(
                    logits, torch.tensor(y), reduction="none"
                )
            )
        return torch.cat(errors)

    order = []
    history = []
    for epoch in range(7 if balanced else 4):
        trainloss = []
        if epoch:
            model.train()
            if balanced:
                trainrows = stratify(pool, {r["id"] for r in original}, rng)
            else:
                rng.shuffle(trainrows)
            order.append([x["id"] for x in trainrows])
            for i in range(0, len(trainrows), 32):
                optimizer.zero_grad(set_to_none=True)
                err = loss(trainrows[i : i + 32])
                if not torch.isfinite(err).all():
                    raise ValueError("Nonfinite loss")
                trainloss.extend(err.detach().tolist())
                err.mean().backward()
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                optimizer.step()
        model.eval()
        with torch.no_grad():
            val = loss(valid).mean().item()
        history.append(
            dict(
                epoch=epoch,
                train_loss=sum(trainloss) / len(trainloss) if trainloss else None,
                validation_loss=val,
            )
        )
        print(arm, history[-1], flush=True)
        if balanced and stop.update(epoch, val, params):
            break
    if balanced:
        stop.restore(params)
    root.mkdir()
    model.save_pretrained(root, save_embedding_layers=False)
    save(root / "loss.json", history)
    save(root / "order.json", order)
    meta = dict(
        base=hashes,
        adapter={k: v for k, v in identity(root).items() if k.startswith("adapter")},
        train_sha256=digest([r for r in data if r["split"] == "train"]),
        validation_sha256=digest(valid),
        seed=seed,
        epochs=3,
        batch_size=32,
        lr=lr,
        mode="cpu-lora-bf16-branch-loss",
        parameters=sum(p.numel() for p in params),
        samples=len(trainrows),
        versions=dict(
            torch=torch.__version__,
            peft=peft.__version__,
            transformers=transformers.__version__,
        ),
    )
    if balanced:
        save(root / "development.json", [r["id"] for r in valid])
        meta.update(
            train_sha256=digest(pool),
            samples=len(pool),
            epochs=epoch,
            selected_epoch=stop.epoch,
            draws_per_epoch=len(trainrows),
            quota=[6, 7, 19],
            development_sha256=meta.pop("validation_sha256"),
        )
    save(root / "run.json", dict(meta, run_id=digest(meta)))


if __name__ == "__main__":
    if sys.argv[1] not in ("control", "expanded", "balanced"):
        raise ValueError("Unknown arm")
    train(sys.argv[1])
