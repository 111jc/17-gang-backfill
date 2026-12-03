"""Independent checks of the report's estimands using the primary job ledgers."""
from collections import Counter, defaultdict
import csv
import gzip
import json
import math
from pathlib import Path
import random
import statistics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
HORIZON = 86400
GPU_HOURS = 32 * 24
REPLICATES = 5000


def read_csv(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def close(a, b):
    assert math.isclose(a, float(b), rel_tol=1e-10, abs_tol=1e-9), (a, b)


def evaluate_day(rows):
    offered = Counter(r["tenant"] for r in rows)
    on_time = [r for r in rows if int(r["finish_s"]) <= HORIZON]
    served = Counter(r["tenant"] for r in on_time)
    fractions = [served[k] / n for k, n in offered.items()]
    waits = sorted(int(r["first_s"]) - int(r["arrival_s"]) for r in rows if int(r["width"]) >= 4)
    fairness = sum(fractions)**2 / (len(fractions)*sum(f*f for f in fractions)) if on_time else 0
    return {"done": len(on_time), "throughput": len(on_time)/GPU_HOURS,
            "wide_p95_s": waits[(95*len(waits)+99)//100-1], "jain": fairness,
            "unfinished": len(rows)-len(on_time), "wide": len(waits),
            "queue_s": statistics.mean(int(r["queued_s"]) for r in rows),
            "jct_s": statistics.mean(int(r["finish_s"])-int(r["arrival_s"]) for r in rows)}


def check_intervals(days, group, length, stored):
    rng = random.Random(17017)
    n = len(days)
    series = defaultdict(list)
    for d in days:
        g, e = group[d, "Guard"], group[d, "EASY"]
        for key in ("throughput","wide_p95_s","jain"):
            series[key].append(g[key]-e[key])
        series["wait_guard_s"].append(g["wide_p95_s"]-1.10*e["wide_p95_s"]-60.)
        series["fair_guard"].append(g["jain"]-e["jain"]+.02)
    distributions = defaultdict(list)
    for _ in range(REPLICATES):
        starts = [rng.randrange(n) for _ in range((n+length-1)//length)]
        ix = [(s+i)%n for s in starts for i in range(length)][:n]
        for key, values in series.items():
            distributions[key].append(sum(values[i] for i in ix)/n)
    facts = {}
    for key, v in series.items():
        draws = sorted(distributions[key])
        value = (statistics.mean(v), draws[124], draws[4874])
        ref = stored[length, key]
        for x, label in zip(value, ("delta","lo95","hi95")):
            close(x, ref[label])
        facts[key] = [round(x, 10) for x in value]
    return facts


def main():
    groups = defaultdict(list)
    with gzip.open(OUT/"jobs/test-main-jobs.csv.gz","rt",encoding="utf8",newline="") as f:
        for r in csv.DictReader(f):
            groups[int(r["day"]),r["policy"]].append(r)
    daily = {key:evaluate_day(rows) for key,rows in groups.items()}
    for r in read_csv(OUT/"test-main-days.csv"):
        for k,v in daily[int(r["day"]),r["policy"]].items():
            close(v,r[k])
    days = sorted({d for d,_ in groups})
    assert days == list(range(28, 56))
    raw = [r for d in days for r in groups[d,"Guard"]]
    all_policies = sorted({p for _,p in groups})
    for d in days:
        offered = {(r["jid"],r["arrival_s"],r["reference_s"],r["point_s"],r["upper_s"]) for r in groups[d,"Guard"]}
        for p in all_policies:
            assert offered == {(r["jid"],r["arrival_s"],r["reference_s"],r["point_s"],r["upper_s"]) for r in groups[d,p]}
    totals = {p:sum(daily[d,p]["done"] for d in days) for p in all_policies}
    stored = {(int(r["block_days"]),r["metric"]):r for r in read_csv(OUT/"paired-intervals.csv")
              if (r["scenario"],r["method"],r["peer"])==("main","Guard","EASY")}
    intervals = {str(k):check_intervals(days,daily,k,stored) for k in (1,3)}
    published = json.loads((OUT/"decision.json").read_text(encoding="utf8"))
    paired = intervals["1"]
    flags = {"meaningful_gain_pass":paired["throughput"][1] >= .005,"wait_pass":paired["wait_guard_s"][2] <= 0,
             "fair_pass":paired["fair_guard"][1] >= 0}
    assert all(published[k]==v for k,v in flags.items())
    pct = 100*(totals["Guard"]-totals["EASY"])/totals["EASY"]
    close(pct,published["rate_relative_pct"])
    facts = dict(days=len(days), policies=len(all_policies), physical_gpus_modeled=32,
                 simulated_gpu_hours_per_policy=GPU_HOURS*len(days), offered=len(raw),
                 wide=sum(daily[d,"Guard"]["wide"] for d in days), tenants=len({r["tenant"] for r in raw}),
                 verified_policy_days=len(groups), unchanged_public_forecasts_and_outcomes=True,
                 by_cutoff=totals,relative_to_easy_percent=round(pct,8),paired_intervals=intervals,
                 criteria=flags)
    (OUT/"claim-check.json").write_text(json.dumps(facts,indent=2)+"\n",encoding="utf8")
    print("Matched job-level estimands and both block bootstrap intervals for",len(groups),"policy-days.")


if __name__ == "__main__":
    main()
