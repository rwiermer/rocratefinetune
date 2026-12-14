"""Stable project split and stratified replay for next-generation adapters."""

from itertools import cycle

from cratebench.learn import digest


def partition(rows):
    train, dev = [], []
    for row in rows:
        if row["split"] != "train":
            continue
        key = row["project"].casefold().removeprefix("https://github.com/")
        (dev if int(digest(key)[:8], 16) % 10 == 0 else train).append(row)
    return train, dev


def stratify(rows, old_ids, rng):
    groups = [[], [], []]
    for r in rows:
        groups[0 if r["task"] == "flow" else 1 if r["id"] in old_ids else 2].append(r)
    if any(not g for g in groups):
        raise ValueError("Empty sampling group")
    for g in groups:
        rng.shuffle(g)
    streams = list(map(cycle, groups))
    out = []
    for _ in range((len(rows) + 31) // 32):
        batch = [next(s) for s, n in zip(streams, (6, 7, 19)) for _ in range(n)]
        rng.shuffle(batch)
        out.extend(batch)
    return out


class Stop:
    def __init__(self):
        self.best = float("inf")
        self.epoch = None

    def update(self, epoch, loss, params):
        import math

        if not math.isfinite(loss):
            raise ValueError("Nonfinite development loss")
        if loss >= self.best:
            return True
        self.best = loss
        self.epoch = epoch
        self.state = [p.detach().clone() for p in params]
        return False

    def restore(self, params):
        import torch

        with torch.no_grad():
            for p, s in zip(params, self.state, strict=True):
                p.copy_(s)
