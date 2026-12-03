"""Regenerate CSVs and typeset data from per-day paired experiments (Python standard library)."""
from collections import defaultdict
import csv
import gzip
import json
import math
import re
from pathlib import Path
import random
import statistics as st

from model import ROOT, quantile
from scheduler import POLICIES
from experiment import select

OUT = ROOT / "results"
PAPER = ROOT / "paper"
CONFIG = json.loads((ROOT/"config/design.json").read_text(encoding="utf8"))
PEER = json.loads((ROOT/"config/freeze.json").read_text(encoding="utf8"))["selected"]
METRICS = ("throughput","wide_p95_s","jain","queue_s","jct_s","unfinished","fragment","occupancy",
           "overhead_gpu_s","preemptions","first_wait_s","bound_jobs","decision_ns","decisions","windows","in_window")


def read(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def write(path,rows):
    with path.open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def resamples(n,block):
    rng=random.Random(CONFIG["bootstrap_seed"])
    for _ in range(CONFIG["bootstrap_reps"]):
        if block==1:
            yield [rng.randrange(n) for _ in range(n)]
        else:
            # Circular moving blocks maintain equal day weights at the endpoints.
            draw=[]
            while len(draw)<n:
                start=rng.randrange(n)
                draw.extend((start+k)%n for k in range(block))
            yield draw[:n]


def interval(v,indices):
    means=sorted(sum(v[i] for i in idx)/len(idx) for idx in indices)
    return st.mean(v), quantile(means,.025), quantile(means,.975)


def by_policy(rows):
    by=defaultdict(list)
    for row in rows:
        by[row["policy"]].append(row)
    for r in by.values():
        r.sort(key=lambda x:int(x["day"]))
    return by


def delta_rows(by,peer,indices,case,block,ref="Guard"):
    left,right,base=by[ref],by[peer],by["EASY"]
    assert [[r["day"] for r in x] for x in (left,right,base)].count([r["day"] for r in base])==3
    vals={m:[float(x[m])-float(y[m]) for x,y in zip(left,right)] for m in METRICS[:8]}
    vals["wait_guard_s"]=[float(x["wide_p95_s"])-(1+CONFIG["wait_rel"])*float(e["wide_p95_s"])
                          -CONFIG["wait_slack_s"] for x,e in zip(left,base)]
    vals["fair_guard"]=[float(x["jain"])-float(e["jain"])+CONFIG["jain_slack"] for x,e in zip(left,base)]
    out=[]
    for key,v in vals.items():
        point,lo,hi=interval(v,indices)
        out.append(dict(scenario=case,method=ref,peer=peer,block_days=block,metric=key,delta=point,lo95=lo,hi95=hi))
    return out


def main():
    rows=read(OUT/"test-main-days.csv")
    primary=by_policy(rows)
    days=len(primary["Guard"])
    iid=list(resamples(days,1))
    moving=list(resamples(days,3))
    summary=[]; deltas=[]; sens=[]
    for case in ["main",*CONFIG["sensitivities"]]:
        by=primary if case=="main" else by_policy(read(OUT/("test-"+case+"-days.csv")))
        for p in POLICIES:
            if p not in by:
                continue
            rs=by[p]
            s={k:st.mean(float(r[k]) for r in rs if r[k]!="") for k in METRICS}
            s["dispatch_us"]=sum(float(r["decision_ns"]) for r in rs)/sum(int(r["decisions"]) for r in rs)/1000
            summary.append(dict(scenario=case,policy=p,days=len(rs),total_done=sum(int(r["done"]) for r in rs),**s))
        ds=delta_rows(by,PEER,iid,case,1)
        deltas.extend(ds)
        index={r["metric"]:r for r in ds}
        t=index["throughput"]
        sens.append(dict(scenario=case,throughput_delta=t["delta"],lo95=t["lo95"],hi95=t["hi95"],
                         wait_delta_h=index["wide_p95_s"]["delta"]/3600,
                         fair_delta=index["jain"]["delta"],wait_guard_upper_h=index["wait_guard_s"]["hi95"]/3600,
                         fair_guard_lower=index["fair_guard"]["lo95"]))
    deltas.extend(delta_rows(primary,PEER,moving,"main",3))
    best, candidates=select(rows,CONFIG)
    for p in sorted(set([best,*CONFIG["primary_peers"],"NoMargin","NoAge","NoTopology","OracleEASY"])-{PEER}):
        deltas.extend(delta_rows(primary,p,iid,"main",1))
    write(OUT/"policy-summary.csv",summary)
    write(OUT/"paired-intervals.csv",deltas)
    write(OUT/"sensitivity.csv",sens)
    write(OUT/"test-eligibility.csv",candidates)
    main_sum={s["policy"]:s for s in summary if s["scenario"]=="main"}
    metrics={r["metric"]:r for r in deltas if r["scenario"]=="main" and r["peer"]==PEER and r["block_days"]==1}
    d3={r["metric"]:r for r in deltas if r["scenario"]=="main" and r["peer"]==PEER and r["block_days"]==3}
    # Each held-out job contributes one forecast, independent of policy.
    with gzip.open(OUT/"jobs/test-main-jobs.csv.gz","rt",encoding="utf8",newline="") as f:
        records=[r for r in csv.DictReader(f) if r["policy"]=="Guard"]
    error=[]
    for key,filt in [("all",lambda r:True),("width1",lambda r:int(r["width"])==1),
                     ("width2-3",lambda r:2<=int(r["width"])<4),("wide",lambda r:int(r["width"])>=4)]:
        sub=[r for r in records if filt(r)]
        e=[int(r["reference_s"])-int(r["point_s"]) for r in sub]
        error.append(dict(group=key,n=len(sub),mean_abs_error_s=st.mean(abs(v) for v in e),
                          median_abs_error_s=st.median(abs(v) for v in e),
                          point_coverage=st.mean(x<=0 for x in e),
                          upper_coverage=st.mean(int(r["reference_s"])<=int(r["upper_s"]) for r in sub)))
    write(OUT/"prediction.csv",error)
    g,e=main_sum["Guard"],main_sum[PEER]
    out=dict(primary_comparator=PEER,posthoc_comparator=best,offered=len(records),wide=error[-1]["n"],
             held_out_days=days,capacity_gpu_hours=32*24*days,unique_tenants=len({r["tenant"] for r in records}),
             wait_pass=metrics["wait_guard_s"]["hi95"]<=0,
             fair_pass=metrics["fair_guard"]["lo95"]>=0,
             meaningful_gain_pass=metrics["throughput"]["lo95"]>=CONFIG["min_throughput_delta"],
             rate_relative_pct=100*(g["throughput"]/e["throughput"]-1),three_day_sensitivity=d3,
             bound_total=sum(int(r["bound_jobs"]) for r in primary["Guard"]))
    (OUT/"decision.json").write_text(json.dumps(out,indent=2),encoding="utf8")
    numbers={}
    def num(k,x,d=0):
        numbers[k]=f"{x:.{d}f}"
    num("Jobs",len(records)); num("Wide",error[-1]["n"]); num("Days",days); num("Tenants",out["unique_tenants"])
    num("DeviceHours",out["capacity_gpu_hours"]); num("GainRel",out["rate_relative_pct"],2)
    num("GuardDone",g["total_done"]); num("EasyDone",e["total_done"]); num("Bound",out["bound_total"])
    num("BoundRate",out["bound_total"]/out["capacity_gpu_hours"],4)
    replay_log=(ROOT/"logs/test-replay.log").read_text(encoding="utf-8-sig")
    primary_wall=re.search(r"test-main\s+\d+\s+policy-days\s+([\d.]+)\s+wall",replay_log)
    if not primary_wall:
        raise ValueError("Missing primary replay timing")
    num("PrimaryWall",float(primary_wall.group(1)),2)
    num("AllMAE",error[0]["mean_abs_error_s"]/60,1); num("AllMedAE",error[0]["median_abs_error_s"]/60,1)
    num("Coverage",100*error[0]["upper_coverage"],1); num("WideCoverage",100*error[-1]["upper_coverage"],1)
    for name,metric,scale,dig in [("Rate","throughput",1,4),("Wait","wide_p95_s",1/3600,2),
                                  ("Jain","jain",1,4),("WaitSlack","wait_guard_s",1/3600,2),("FairSlack","fair_guard",1,4)]:
        for key,label in [("delta","Diff"),("lo95","Low"),("hi95","High")]:
            num(name+label,metrics[metric][key]*scale,dig)
            num("Block"+name+label,d3[metric][key]*scale,dig)
        if metric in g:
            num("G"+name,g[metric]*scale,dig);num("E"+name,e[metric]*scale,dig)
    for p,pr in [("guard","Guard"),("easy",PEER),("lease","LeaseEASY"),("noTopo","NoTopology"),("noAge","NoAge"),("noMargin","NoMargin"),("post",best)]:
        s=main_sum[pr]
        for postfix,k,sc,dg in [("Dispatch","dispatch_us",1,1),("Occ","occupancy",100,2),("Frag","fragment",100,2),
                               ("Reclaims","preemptions",days,0),("Overhead","overhead_gpu_s",days/3600,2),
                               ("Windows","windows",days,0),("Fills","in_window",days,0),("Rate","throughput",1,4),
                               ("Tail","wide_p95_s",1/3600,2),("Fair","jain",1,4)]:
            num(p+postfix,s[k]*sc,dg)
    gpu=defaultdict(list)
    for row in read(OUT/"gpu-profile.csv"):
        gpu[int(row["batch"])].append(float(row["examples_per_s"]))
    for b,n in [(64,"Small"),(128,"Large")]:
        num(n+"Speed",st.median(gpu[b])/1000,1)
        num(n+"Min",min(gpu[b])/1000,1)
        num(n+"Max",max(gpu[b])/1000,1)
    numbers["PostPeer"]=best
    (PAPER/"numbers.tex").write_text("".join("\\newcommand{\\"+k+"}{"+str(v)+"}\n" for k,v in numbers.items()),encoding="utf8")
    lines=[]
    for p in POLICIES:
        s=main_sum[p]
        fields=[p,f'{s["throughput"]:.4f}',f'{s["wide_p95_s"]/3600:.2f}',f'{s["jain"]:.4f}',
                f'{s["queue_s"]/3600:.2f}',f'{s["jct_s"]/3600:.2f}',f'{s["unfinished"]:.1f}',
                f'{s["occupancy"]*100:.2f}',f'{s["fragment"]*100:.2f}']
        if p=="Guard":
            fields=["\\textbf{"+v+"}" for v in fields]
        lines.append(" & ".join(fields)+r" \\")
    (PAPER/"policy-rows.tex").write_text("\\newcommand{\\PolicyRows}{%\n"+"\n".join(lines)+"%\n}\n",encoding="utf8")
    # A vector forest plot in native TeX. Labels are supplied by each language edition.
    central=[(i,r) for i,r in enumerate(sens) if r["scenario"]!="small"]
    low=5*math.floor(min(r["lo95"] for _,r in central)*1000/5)
    high=max(5,5*math.ceil(max(r["hi95"] for _,r in central)*1000/5))
    x=lambda v:103+(v*1000-low)*130/(high-low)
    fig=[r"\setlength{\unitlength}{1pt}",r"\begin{picture}(250,150)"]
    def put(a,b,obj):
        fig.append("\\put("+f"{a:.2f},{b:.2f}"+"){"+obj+"}")
    for v in range(low,high+1,5):
        xp=x(v/1000)
        put(xp,33,r"\color{black!18}\line(0,1){110}")
        put(xp,29,r"\makebox(0,0)[t]{\scriptsize "+str(v)+"}")
    for y in range(33,143,5):
        put(x(.005),y,r"\color{black!55}\line(0,1){2}")
    for k,(i,r) in enumerate(central):
        y=138-k*12.5
        put(2,y,r"\makebox(0,0)[l]{\footnotesize \Case"+chr(65+i)+"}")
        a,b=x(r["lo95"]),x(r["hi95"])
        put(a,y,r"\color{blue!55!black}\rule[-.45pt]{"+f"{b-a:.2f}pt"+"}{.9pt}")
        for mark in (a,b):
            put(mark,y-2,r"\color{blue!55!black}\line(0,1){4}")
        put(x(r["throughput_delta"]),y,r"\color{blue!55!black}\circle*{3.7}")
    heavy=next(r for r in sens if r["scenario"]=="small")
    put(2,7,r"\makebox(0,0)[l]{\footnotesize \CaseB}")
    val=[r*1000 for r in (heavy["throughput_delta"],heavy["lo95"],heavy["hi95"])]
    put(103,7,r"\makebox(0,0)[l]{\footnotesize $%.1f\ [%.1f, %.1f]$}"%tuple(val))
    fig.append(r"\end{picture}")
    (PAPER/"sensitivity-figure.tex").write_text("\n".join(fig)+"\n",encoding="utf8")
    print("Frozen peer",PEER,"test-eligible leader",best,"offered",len(records),"CI",metrics["throughput"])
    print("Confidence gates:",out["wait_pass"],out["fair_pass"],out["meaningful_gain_pass"])


if __name__=="__main__":
    main()
