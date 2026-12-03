"""Run the published Lingjun simulator and compare its sweep against its bundled results."""
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
AUTHOR="70b28a5dde7c136599d00b1565e5bde72bf5a878"
TRACE="2ad3fd1e2fd16222cc018827fb84f3a3ff220bb9"
HOSTS=(615,500,400,300,250,200,175,150,130,120,110,100,90,85,80,75,70,65,64)
TABLE_SHA={"job":"803191f9d7aab8a03edfe0b58518ae4d6fa1707628cc1dd609ad115e2059ec54",
           "worker":"8e2ebefb1dee7cde01792e0c28c392fe35e340e13c079ce70462e81abc3d8fc0",
           "topo":"95b67f62c4ecb25fd1be816a96c5b10808c4604a83effd4a79d13461a05a3af6"}
ARTIFACT_SHA={"scripts/01_build_dataset.py":"901b15dc7afd8eb9485921622e308171aafd4a24205696191aeb64bc1468d98b",
              "scripts/03_simulate.py":"a551993fb3f9baca3c634845dc5c2cda7572cb26c66ab787ae8c0efbb30fa26f",
              "processed/predictor_test_predictions.parquet":"94762145b5db85132c4adc409b73b34e9d32e75e6d3871c3467a99fc39c4896d",
              "processed/sweep_results.csv":"02c79396759d4fb48aa04eac3c2d04dd2dc4673275945b01adff83e7f28f8a43",
              "processed/host_pool.csv":"8d28b7d59d9ca09ea9c5d593c521c7bf7557f63b20e24a9dccd6b4f3c93b5987"}


def fetch(url,path,expected=None):
    if path.exists() and (expected is None or hashlib.sha256(path.read_bytes()).hexdigest()==expected):
        return
    temporary=path.with_suffix(path.suffix+".partial")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url,timeout=60) as a,temporary.open("wb") as b:
                shutil.copyfileobj(a,b)
            if expected and hashlib.sha256(temporary.read_bytes()).hexdigest()!=expected:
                raise ValueError("Unexpected checksum for "+path.name)
            temporary.replace(path)
            return
        except (OSError,ValueError) as exc:
            print("Download attempt",attempt+1,path.name,str(exc),flush=True)
            if attempt==2:
                raise
            time.sleep(1+attempt)


def main():
    tmp=ROOT/"tmp"
    tmp.mkdir(exist_ok=True)
    archive=tmp/"prior.zip"
    fetch("https://codeload.github.com/Midashie/backfilling-not-prediction/zip/"+AUTHOR,archive)
    work=tmp/"prior"/("backfilling-not-prediction-"+AUTHOR)
    if not work.exists():
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp/"prior")
    for name,sha in ARTIFACT_SHA.items():
        assert hashlib.sha256((work/name).read_bytes()).hexdigest()==sha,name
    import numpy
    import pandas
    import pyarrow
    os.chdir(work)
    hashes={}
    cache=ROOT/"data/raw/lingjun2023"
    cache.mkdir(parents=True,exist_ok=True)
    for name in ("job","worker","topo"):
        path=work/"data"/(name+".csv")
        cached=cache/path.name
        fetch("https://raw.githubusercontent.com/alibaba/alibaba-lingjun-dataset-2023/"+TRACE+"/data/"+path.name,cached,TABLE_SHA[name])
        shutil.copy2(cached,path)
        hashes[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    env=os.environ.copy()
    env["PYTHONIOENCODING"]="utf-8"
    p=subprocess.run([sys.executable,"scripts/01_build_dataset.py"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
    (ROOT/"logs/prior-preprocess.log").write_bytes(p.stdout)
    p.check_returncode()
    spec=importlib.util.spec_from_file_location("published",work/"scripts/03_simulate.py")
    sim=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sim)
    jobs,_=sim.load_jobs()
    with open("processed/sweep_results.csv",encoding="utf8",newline="") as f:
        published={(int(r["n_hosts"]),r["policy"]):r for r in csv.DictReader(f)}
    rows=[]
    for n in HOSTS:
        hosts=sim.load_hosts(n_hosts=n,seed=0)
        for r in sim.run_all_policies(jobs,hosts):
            ref=published[n,r["policy"]]
            rows.append(dict(hosts=n,policy=r["policy"],completed=r["n_jobs_completed"],
                             mean_jct_min=r["avg_jct_min"],published_min=float(ref["avg_jct_min"]),
                             delta_min=r["avg_jct_min"]-float(ref["avg_jct_min"])))
            assert r["n_jobs_completed"]==len(jobs)==656
    with (ROOT/"results/prior-sweep.csv").open("w",encoding="utf8",newline="") as f:
        wr=csv.DictWriter(f,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
    report=dict(author_commit=AUTHOR,trace_commit=TRACE,csv_sha256=hashes,python=sys.version,
                pandas=pandas.__version__,numpy=numpy.__version__,pyarrow=pyarrow.__version__,
                cases=len(rows),jobs=len(jobs),max_abs_jct_difference_min=max(abs(r["delta_min"]) for r in rows))
    (ROOT/"results/prior-reproduction.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
