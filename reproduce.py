"""Reproduce in a fresh project-local directory. The deposited run remains unchanged."""
import argparse
import csv
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parent


def fingerprint(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def compare_days(reference,actual):
    def read(path):
        with path.open(encoding="utf8",newline="") as f:
            return [{k:v for k,v in row.items() if k!="decision_ns"} for row in csv.DictReader(f)]
    before,after=read(reference),read(actual)
    if before!=after:
        raise ValueError("Scientific daily metrics changed in "+reference.name)
    return len(after)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--all",action="store_true",help="also rerun physical profiling, external sweep, Lean and bilingual PDF checks")
    ap.add_argument("--input-cache",type=Path,help="optional prior project root with source archives, upstream tables and IEEE class/style files")
    args=ap.parse_args()
    cache_root=args.input_cache.resolve() if args.input_cache else ROOT
    (ROOT/"tmp").mkdir(exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix="verify-",dir=ROOT/"tmp"))
    print("Reproducing under",out,flush=True)
    for name in ("scripts","tests","config"):
        shutil.copytree(ROOT/name,out/name,ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("data/raw","data/derived","paper","logs","results","tmp"):
        (out/name).mkdir(parents=True,exist_ok=True)
    for pattern in ("*.tex","*.bib"):
        for p in (ROOT/"paper").glob(pattern):
            shutil.copy2(p,out/"paper"/p.name)
    for name in ("pai_job_table.tar.gz","pai_task_table.tar.gz"):
        p=cache_root/"data/raw"/name
        if p.is_file():
            shutil.copy2(p,out/"data/raw"/name)
    shutil.copy2(ROOT/"results/gpu-profile.csv",out/"results/gpu-profile.csv")
    costs={}
    def run(label,arguments):
        env=os.environ.copy()
        env.update(PYTHONIOENCODING="utf-8",PYTHONUTF8="1",PYTHONHASHSEED="0")
        env.pop("PYTHONPATH",None)
        env["PYTHONNOUSERSITE"]="1"
        log=out/"logs"/(label+".log")
        begin=time.perf_counter()
        with log.open("wb") as f:
            p=subprocess.run([sys.executable,"-u",*arguments],cwd=out,env=env,stdout=f,stderr=subprocess.STDOUT)
        if p.returncode:
            print(log.read_text(encoding="utf8",errors="replace")[-2500:])
            raise SystemExit("Failed "+label+"; see "+str(log))
        costs[label]=time.perf_counter()-begin
        print(label,round(costs[label],2),"s",flush=True)
    run("prepare",["scripts/prepare.py"])
    run("data-audit",["scripts/check_data.py"])
    run("tests",["-m","unittest","discover","-s","tests","-v"])
    run("dev",["scripts/experiment.py","dev"])
    # The original frozen predictor file used Windows newlines. Accept only an
    # exact match to that historical digest, including on another platform.
    predictor=out/"config/predictor.json"
    frozen=json.loads((out/"config/freeze.json").read_text(encoding="utf8"))
    expected=frozen["input_sha"]["config/predictor.json"]
    if fingerprint(predictor)!=expected:
        canonical=predictor.read_bytes().replace(b"\r\n",b"\n").replace(b"\n",b"\r\n")
        if hashlib.sha256(canonical).hexdigest()!=expected:
            raise ValueError("Regenerated predictor differs from the historical freeze")
        predictor.write_bytes(canonical)
    run("freeze",["scripts/experiment.py","freeze"])
    run("test-replay",["scripts/experiment.py","test"])
    run("audit",["scripts/audit.py"])
    run("environment-cost",["scripts/environment.py"])
    if args.all:
        shutil.copytree(ROOT/"formal",out/"formal",ignore=shutil.ignore_patterns(".lake"))
        run("formal-check",["scripts/verify_formal.py"])
        run("gpu-profile",["scripts/profile_gpu.py"])
        if (cache_root/"tmp/prior.zip").is_file():
            shutil.copy2(cache_root/"tmp/prior.zip",out/"tmp/prior.zip")
        cache=cache_root/"data/raw/lingjun2023"
        if cache.is_dir():
            shutil.copytree(cache,out/"data/raw/lingjun2023")
        run("prior-sweep",["scripts/reproduce_prior.py"])
        prior=json.loads((out/"results/prior-reproduction.json").read_text(encoding="utf8"))
        assert prior["cases"]==114 and prior["max_abs_jct_difference_min"]<1e-8
    run("analysis",["scripts/analyze.py"])
    run("claim-check",["scripts/review_claims.py"])
    compared=sum(compare_days(p,out/"results"/p.name) for p in sorted((ROOT/"results").glob("*-days.csv")))
    assert compared==1848
    for name in ("prediction.csv","paired-intervals.csv","sensitivity.csv","test-eligibility.csv"):
        assert fingerprint(ROOT/"results"/name)==fingerprint(out/"results"/name),name
    for name in ("audit.json","data-audit.json","decision.json","claim-check.json"):
        assert json.loads((ROOT/"results"/name).read_text(encoding="utf8"))==json.loads((out/"results"/name).read_text(encoding="utf8")),name
    for name in ("policy-rows.tex","sensitivity-figure.tex"):
        assert (ROOT/"paper"/name).read_text(encoding="utf8")==(out/"paper"/name).read_text(encoding="utf8"),name
    def scientific_macros(folder):
        src=(folder/"paper/numbers.tex").read_text(encoding="utf8")
        measurements={"PrimaryWall","SmallSpeed","SmallMin","SmallMax","LargeSpeed","LargeMin","LargeMax"}
        return {k:v for k,v in re.findall(r"\\newcommand\{\\([A-Za-z]+)\}\{([^}]*)\}",src)
                if k not in measurements and not k.endswith("Dispatch")}
    assert scientific_macros(ROOT)==scientific_macros(out)
    ledgers=json.loads((ROOT/"results/ledger-sha256.json").read_text(encoding="utf8"))
    assert set(ledgers)=={p.name for p in (out/"results/jobs").glob("*.csv.gz")}
    for name,expected in ledgers.items():
        assert expected==fingerprint(out/"results/jobs"/name),name
    if args.all:
        texcache=out/"tmp/tex"
        texcache.mkdir(exist_ok=True)
        for name in ("IEEEtran.cls","IEEEtran.bst"):
            p=cache_root/"tmp/tex"/name
            if p.is_file():
                shutil.copy2(p,texcache/name)
        run("paper-build",["scripts/build_paper.py"])
        run("paper-check",["scripts/check_papers.py","--render"])
    result=dict(full=args.all,daily_rows_identical=compared,available_raw_ledgers_identical=len(ledgers),
                scientific_summaries_identical=True,wall_seconds=costs)
    (out/"reproduction.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    print(json.dumps(result),flush=True)


if __name__=="__main__":
    main()
