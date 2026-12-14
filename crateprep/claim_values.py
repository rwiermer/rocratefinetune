"""Small, exact numerical checks. Paths always come from the inventory."""

import csv, io, re, hashlib
from decimal import Decimal
from fractions import Fraction
from pathlib import PurePosixPath as P
from .evidence_checks import NUM, UNITS

MAX_BYTES = 1024 * 1024
NUMBER = rf"({NUM})\s*({UNITS})?"
PAIR = re.compile(
    rf"(?:we (?:found|observed) that )?station ([\w-]+) had a (higher|lower) (?:annual )?mean than station ([\w-]+)\s*\({NUMBER}\s+(?:versus|vs\.?)\s+{NUMBER}",
    re.I,
)
SINGLE = re.compile(
    rf"(?:(?:we (?:found|observed|report(?:ed)?) (?:that )?)?(?:(?:the|a|an) )?)([A-Za-z][\w-]*)(?: for ([\w-]+) ([\w-]+))?\s*(?:was|is|of|=)\s*{NUMBER}",
    re.I,
)
METRICS = {
    "mean",
    "total",
    "count",
    "temperature",
    "mass",
    "distance",
    "speed",
    "duration",
    "value",
    "score",
    "pressure",
    "length",
    "height",
    "volume",
    "rate",
    "accuracy",
    "precision",
    "recall",
    "auc",
    "f1",
    "rmse",
    "mae",
    "median",
    "sum",
    "yield",
}


def decimal(s):
    s = s.strip().replace("−", "-")
    if len(s) > 64 or not re.fullmatch(NUM, s):
        raise ValueError("Expected a single decimal value.")
    n = Decimal(s)
    if abs(n.as_tuple().exponent) > 100:
        raise ValueError("Number outside supported range.")
    return n


def bindings(text, path=None):
    # Only the whole supported sentence can bind a value. Never search for the closest number.
    text = text.strip().rstrip(".").strip()
    if path:
        text = re.sub(
            r"(?:,\s*|\s+(?:in|from|see)\s+|\s*\(\s*)" + re.escape(path) + r"\s*\)?$",
            "",
            text,
            flags=re.I,
        ).strip()
    text = text.rstrip(")").strip()
    if m := PAIR.fullmatch(text):
        if m[1] == m[3] or m[5] != m[7]:
            return [], None
        a, b = decimal(m[4]), decimal(m[6])
        order = a > b if m[2].lower() == "higher" else a < b
        return [
            ("mean", "station", m[1], a, m[5]),
            ("mean", "station", m[3], b, m[7]),
        ], order
    if (m := SINGLE.fullmatch(text)) and m[1].lower() in METRICS:
        return [(m[1].lower(), m[2], m[3], decimal(m[4]), m[5])], None
    return [], None


def read(folder, path):
    p = folder / path
    if (
        not p.is_file()
        or p.is_symlink()
        or not p.resolve().is_relative_to(folder.resolve())
    ):
        raise ValueError("File unavailable.")
    with p.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or b"\x00" in raw:
        raise ValueError("File exceeds 1 MiB or is binary.")
    return raw.decode("utf-8-sig"), hashlib.sha256(raw).hexdigest()


def table(text, path):
    it = csv.reader(
        io.StringIO(text, newline=""),
        delimiter="\t" if path.lower().endswith(".tsv") else ",",
        strict=True,
    )
    header = [k.strip() for k in next(it, [])]
    if (
        not header
        or len(header) > 100
        or not all(header)
        or len({k.casefold() for k in header}) != len(header)
    ):
        raise ValueError("Missing or ambiguous column headers.")
    rows = []
    for record in it:
        if len(rows) >= 10000 or len(record) != len(header):
            raise ValueError("Table is too large or has irregular rows.")
        rows.append([x.strip() for x in record])
    return header, rows


def column(header, name):
    matches = []
    for i, h in enumerate(header):
        m = re.fullmatch(r"([^\[\]]+?)\s*(?:\[([^\]]+)\])?", h)
        if m and m[1].casefold() == name.casefold():
            matches.append((i, m[2]))
    if len(matches) != 1:
        raise ValueError("Expected one column named " + name + ".")
    return matches[0]


def locate(t, path, metric, key, label):
    if P(path).suffix.lower() == ".txt" and not key:
        m = re.fullmatch(NUMBER, t.strip())
        if not m:
            raise ValueError("Expected a scalar text file.")
        return decimal(m[1]), m[2], 1, None
    if P(path).suffix.lower() not in (".csv", ".tsv"):
        raise ValueError("Only scalar TXT, CSV and TSV outputs are supported.")
    header, rows = table(t, path)
    i, unit = column(header, metric)
    if key:
        j, _ = column(header, key)
        if i == j:
            raise ValueError("The group and metric must differ.")
    selected = [(n, r) for n, r in enumerate(rows, 2) if not key or r[j] == label]
    if len(selected) != 1:
        raise ValueError("Expected exactly one matching row.")
    n, row = selected[0]
    return decimal(row[i]), unit, n, header[i]


def mean_check(folder, source, key, label, unit, observed):
    # Independent arithmetic candidate only. No inference about filters or weights.
    text, digest = read(folder, source)
    header, rows = table(text, source)
    j, _ = column(header, key)
    if len(header) != 2:
        raise ValueError("Cannot identify a single measurement column.")
    field = header[1 - j]
    if not (
        field.casefold() == "celsius"
        and unit == "°C"
        or unit
        and field.endswith("[" + unit + "]")
    ):
        raise ValueError("No matching measurement unit on the input.")
    values = [Fraction(decimal(r[1 - j])) for r in rows if r[j] == label]
    if not values:
        raise ValueError("No matching input rows.")
    value = sum(values) / len(values)
    return dict(
        source=source,
        sha256=digest,
        column=field,
        count=len(values),
        mean=str(value),
        status="match" if value == Fraction(observed) else "different",
    )


ERRORS = (ValueError, ArithmeticError, csv.Error, OSError)


def compare(folder, path, claim, source=None):
    result = dict(status="unchecked", cells=[])
    try:
        ref = next(
            (
                x.get("requested")
                for x in claim["links"]
                if x.get("path") == path and x.get("requested")
            ),
            path,
        )
        specs, order = bindings(claim["quote"], ref)
        if not specs:
            raise ValueError("No unambiguous exact metric and row in this passage.")
        if order is False:
            result["order_conflict"] = True
        text, result["sha256"] = read(folder, path)
        for metric, key, label, claimed, unit in specs:
            actual, actual_unit, row, field = locate(text, path, metric, key, label)
            if unit and actual_unit and unit != actual_unit:
                raise ValueError("The claim and result use different units.")
            cell = dict(
                metric=metric,
                key=key,
                group=label,
                row=row,
                column=field,
                claimed=str(claimed),
                observed=str(actual),
                claim_unit=unit,
                output_unit=actual_unit,
                unit_confirmed=bool(unit and unit == actual_unit),
                status="match" if claimed == actual else "different",
            )
            if source and key and metric == "mean" and unit:
                try:
                    cell["recalculation"] = mean_check(
                        folder, source, key, label, unit, actual
                    )
                except ERRORS as exc:
                    cell["recalculation"] = dict(
                        status="unchecked",
                        reason=str(exc)
                        if isinstance(exc, ValueError)
                        else "Input unavailable.",
                    )
            result["cells"].append(cell)
        diff = any(c["status"] == "different" for c in result["cells"])
        if order is False:
            result["status"] = "contradiction"
            result["reason"] = "The reported ordering contradicts the stated values."
        elif any(c["claim_unit"] != c["output_unit"] for c in result["cells"]):
            result["status"] = "numeric_difference" if diff else "numeric_match"
            result["reason"] = (
                "The unit is absent on one side. Compare units before interpreting the numbers."
            )
        else:
            result["status"] = "contradiction" if diff else "match"
    except ERRORS as exc:
        result["reason"] = (
            str(exc)
            if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError)
            else "File unreadable or malformed."
        )
    return result
