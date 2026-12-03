"""Historical estimates and the public policy-facing job record."""
from collections import defaultdict
from dataclasses import dataclass
import csv
import gzip
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAY = 86400


def samples(split):
    with gzip.open(ROOT / "data/derived" / (split + ".csv.gz"), "rt", encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            yield (r["id"], r["tenant"], int(r["width"]), int(r["submit"]),
                   int(r["trace_start"]), int(r["trace_end"]), int(r["class"]))


def quantile(xs, q):
    return sorted(xs)[max(0, math.ceil(q * len(xs)) - 1)]


def bucket(width):
    return "1" if width == 1 else "2-3" if width < 4 else "4-8"


def estimate(points, tenant, width):
    b = bucket(width)
    for k in (tenant + "/" + b, "width/" + b, "global"):
        if k in points:
            return points[k]
    raise ValueError("empty training set")


def fit():
    groups = defaultdict(list)
    used = [0, 0]
    for _, tenant, width, _, start, end, _ in samples("fit"):
        if end > 14 * DAY:
            continue
        used[0] += 1
        for k in (tenant + "/" + bucket(width), "width/" + bucket(width), "global"):
            groups[k].append(end - start)
    points = {k: quantile(v, .5) for k, v in groups.items() if len(v) >= 5}
    ratios = defaultdict(list)
    for _, tenant, width, _, start, end, _ in samples("margin"):
        if end > 21 * DAY:
            continue
        used[1] += 1
        ratio = (end - start) / estimate(points, tenant, width)
        ratios[bucket(width)].append(ratio)
        ratios["global"].append(ratio)
    margins = {k: max(1., quantile(v, .80)) for k, v in ratios.items() if len(v) >= 20}
    model = dict(point=points, margin=margins, completed=used)
    (ROOT / "config/predictor.json").write_text(json.dumps(model, sort_keys=True, indent=2), encoding="utf8")
    return model


@dataclass(frozen=True, slots=True)
class Request:
    jid: str
    tenant: str
    width: int
    arrival: int
    kind: int
    point: int
    upper: int


def blocks(split, model, estimate_scale=1.0):
    public, hidden = defaultdict(list), defaultdict(dict)
    for jid, tenant, width, arrival, start, end, kind in samples(split):
        day, t = divmod(arrival, DAY)
        point = max(1, math.ceil(estimate(model["point"], tenant, width) * estimate_scale))
        ratio = model["margin"].get(bucket(width), model["margin"]["global"])
        public[day].append(Request(jid, tenant, width, t, kind, point, math.ceil(point * ratio)))
        hidden[day][jid] = end - start
    return {d: (jobs, hidden[d]) for d, jobs in public.items()}
