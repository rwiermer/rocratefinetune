"""Local evidence adapter based on frozen contextual Qwen representations."""

from pathlib import Path

DEPTH = 8
ROLES = ("background", "finding", "hypothesis", "method")


def vectors(model, tok, texts, progress=False):
    import torch
    import time

    start = time.monotonic()
    backbone = model.get_base_model() if hasattr(model, "get_base_model") else model
    inner = backbone.model
    if backbone.config.model_type != "qwen2" or backbone.config.hidden_size != 1536:
        raise ValueError("Evidence adapter needs Qwen2.5 1.5B")
    ids = [
        tok.encode(t.replace("<|", "< |"), add_special_tokens=False)[:96] for t in texts
    ]
    ordered = sorted(range(len(ids)), key=lambda i: len(ids[i]))
    features = torch.empty(len(ids), 3072)
    # A shallow wrapper shares weights but never changes the loaded model.
    import copy

    sub = copy.copy(inner)
    sub._modules = inner._modules.copy()
    sub.config = copy.copy(inner.config)
    sub.layers = inner.layers[:DEPTH]
    sub.config.num_hidden_layers = DEPTH
    sub.norm = torch.nn.Identity()
    with torch.inference_mode():
        for j in range(0, len(ids), 16):
            ix = ordered[j : j + 16]
            width = max(len(ids[k]) for k in ix)
            tokens = torch.tensor(
                [ids[k] + [tok.pad_token_id] * (width - len(ids[k])) for k in ix],
                device=backbone.device,
            )
            lengths = torch.tensor([len(ids[k]) for k in ix], device=backbone.device)
            mask = torch.arange(width, device=tokens.device)[None, :] < lengths[:, None]
            h = sub(
                input_ids=tokens, attention_mask=mask.long(), use_cache=False
            ).last_hidden_state.float()
            unit = torch.nn.functional.normalize(h, dim=-1)
            mean = (unit * mask[:, :, None]).sum(1) / lengths[:, None]
            final = unit[torch.arange(len(ix), device=tokens.device), lengths - 1]
            features[ix] = torch.cat([mean, final], dim=1).cpu()
            if progress and j % 160 == 0:
                print(j, len(ids), round(time.monotonic() - start, 1), flush=True)
    return features


def head():
    from torch import nn

    return nn.Sequential(
        nn.Dropout(0.25),
        nn.Linear(3072, 64),
        nn.GELU(),
        nn.Dropout(0.2),
        nn.Linear(64, len(ROLES)),
    )


def predict(engine, texts):
    from safetensors.torch import load_file
    import torch

    params = load_file(str(Path(__file__).with_name("roles.safetensors")))
    x = (vectors(engine.model, engine.tok, texts) - params.pop("center")) / params.pop(
        "scale"
    )
    network = head()
    network.load_state_dict(params)
    with torch.inference_mode():
        return [
            dict(zip(ROLES, map(lambda v: round(v, 5), r)))
            for r in network.eval()(x).softmax(1).tolist()
        ]


SUPPORTED = (
    "9fefc50983db24a88c330d545b7393696577e3c2c21b8f828e9bbb5435794524",
    "88fe301d9238bf08ea4b179e8d65ec1ee69e3410d2141f8a03767b2f61a6e2e9",
)
