"""Finite answer language for local classification."""

from crateprep.semantic import DOMAINS, METHODS
from .learn import WORDS


def labels(task):
    if task == "flow":
        return tuple(WORDS.values())
    if task != "semantic":
        raise ValueError(task)
    return tuple(
        f"{d}|{m}" for d in (*DOMAINS, "unknown") for m in (*METHODS, "unknown")
    )


def restrict(tok, task, width, budget=20):
    """Match only generated tokens, excluding the entire padded prompt."""
    tree = {}
    eos = tok.eos_token_id
    if eos is None:
        raise ValueError("An EOS token is required")
    for label in labels(task):
        ids = tok.encode(label, add_special_tokens=False)
        if (
            len(ids) >= budget
            or eos in ids
            or tok.decode(ids, skip_special_tokens=True) != label
        ):
            raise ValueError(f"Unrepresentable answer {label}")
        prefix = ()
        for token in [*ids, eos]:
            tree.setdefault(prefix, set()).add(token)
            prefix += (token,)

    def options(batch_id, row):
        prefix = tuple(row[width:].tolist())
        if eos in prefix:
            return [eos]
        return sorted(tree[prefix])

    return options
