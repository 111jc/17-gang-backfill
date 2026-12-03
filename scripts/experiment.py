"""Development, freeze, then test. Raw job outcomes, allocations and paired daily metrics."""
from collections import defaultdict
import argparse
import csv
import gzip
import hashlib
import io
import json
import platform
import random
import statistics
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from model import ROOT, fit, blocks
from scheduler import POLICIES
from replay import replay


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def inputs():
    paths = [ROOT / "scripts" / f for f in ("model.py","scheduler.py","replay.py","experiment.py","prepare.py")]
    paths += [ROOT / "config" / f for f in ("design.json","predictor.json")]
    paths += [ROOT / "data/derived" / (s+".csv.gz") for s in ("fit","margin","dev","test")]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in paths}


def gz_writer(stack,path,fields):
    file = stack.enter_context(path.open("wb"))
    gz = stack.enter_context(gzip.GzipFile(filename="",fileobj=file,mode="wb",mtime=0))
    txt = stack.enter_context(io.TextIOWrapper(gz,encoding="utf8",newline=""))
    writer=csv.writer(txt,lineterminator="\n")
    writer.writerow(fields)
    return writer


def run_part(split, name, cfg, model, policies):
    begun = time.perf_counter()
    cohort = blocks(split,model,cfg["estimate_scale"])
    core = {k:v for k,v in cfg.items() if k != "estimate_scale"}
    out = ROOT / "results"
    jobsdir=out / "jobs"
    jobsdir.mkdir(parents=True,exist_ok=True)
    rows=[]
    fields=("jid","tenant","width","arrival_s","reference_s","point_s","upper_s","first_s","finish_s",
            "queued_s","preemptions","overhead_gpu_s_H")
    prefix=split+"-"+name
    with ExitStack() as stack:
        raw=gz_writer(stack,jobsdir/(prefix+"-jobs.csv.gz"),["day","policy",*fields])
        seg=(gz_writer(stack,jobsdir/(prefix+"-segments.csv.gz"),["day","policy","jid","begin","work_from",
             "end","speed","saved_ticks","cut","lease","slots"]) if name=="main" else None)
        for day in sorted(cohort):
            order=list(policies)
            random.Random(17_000+day).shuffle(order)
            for policy in order:
                r,jobs,segments=replay(*cohort[day],policy,**core)
                rows.append(dict(day=day,policy=policy,**r))
                raw.writerows([day,policy,*[rec[k] for k in fields]] for rec in jobs)
                if seg:
                    seg.writerows([day,policy,*record] for record in segments)
    with (out/(prefix+"-days.csv")).open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(prefix,len(rows),"policy-days",round(time.perf_counter()-begun,3),"wall s",flush=True)
    return rows


def select(rows,cfg):
    by=defaultdict(list)
    for r in rows:
        by[r["policy"]].append(r)
    def avg(p,k):
        return statistics.mean(float(r[k]) for r in by[p] if r[k] not in ("",None))
    ref=avg("EASY","wide_p95_s"),avg("EASY","jain")
    entries=[]
    for p in cfg["primary_peers"]:
        t,w,f=[avg(p,k) for k in ("throughput","wide_p95_s","jain")]
        ok=w<=(1+cfg["wait_rel"])*ref[0]+cfg["wait_slack_s"] and f>=ref[1]-cfg["jain_slack"]
        entries.append(dict(policy=p,throughput=t,wide_p95_s=w,jain=f,eligible=ok))
    return max((r for r in entries if r["eligible"]),key=lambda r:r["throughput"])["policy"],entries


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=["dev","freeze","test"])
    args=parser.parse_args()
    cfg=json.loads((ROOT/"config/design.json").read_text(encoding="utf8"))
    freeze=ROOT/"config/freeze.json"
    if args.phase=="dev":
        model=fit()
        for name,override in [("main",{}),("small",{"domains":2}),("large",{"domains":8})]:
            run_part("dev",name,cfg["primary"]|override,model,POLICIES)
        return
    if args.phase=="freeze":
        with (ROOT/"results/dev-main-days.csv").open(encoding="utf8") as f:
            peer,dev=select(list(csv.DictReader(f)),cfg)
        snapshot=dict(utc=datetime.now(timezone.utc).isoformat(),selected=peer,development=dev,
                      dev_sha=digest(ROOT/"results/dev-main-days.csv"),input_sha=inputs())
        if freeze.exists():
            old=json.loads(freeze.read_text(encoding="utf8"))
            if (old["input_sha"],old["selected"]) != (snapshot["input_sha"],peer):
                raise SystemExit("Frozen scientific inputs differ; use a fresh run directory.")
            print("Verified existing freeze; development comparator",peer)
        else:
            freeze.write_text(json.dumps(snapshot,indent=2),encoding="utf8")
            print("Frozen before test. Development comparator",peer)
        return
    frozen=json.loads(freeze.read_text(encoding="utf8"))
    if frozen["input_sha"]!=inputs():
        raise SystemExit("Frozen inputs changed")
    model=json.loads((ROOT/"config/predictor.json").read_text(encoding="utf8"))
    run_part("test","main",cfg["primary"],model,POLICIES)
    for name,override in cfg["sensitivities"].items():
        policies=list(dict.fromkeys(frozen["selected"] if p=="selected" else p for p in cfg["sensitivity_policies"]))
        run_part("test",name,cfg["primary"]|override,model,policies)


if __name__ == "__main__":
    main()
