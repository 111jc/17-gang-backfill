"""Independent reconstruction from the job and segment ledgers of every primary run."""
from collections import Counter, defaultdict
import csv
import gzip
import itertools
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
H = 86400
CAP = 32
SIZE = 8
COST = 30


def groups(path):
    with gzip.open(path,"rt",encoding="utf8",newline="") as f:
        for key,g in itertools.groupby(csv.DictReader(f),key=lambda r:(int(r["day"]),r["policy"])):
            yield key,list(g)


def require_close(value,recorded):
    assert math.isclose(value,float(recorded),rel_tol=1e-10,abs_tol=1e-9),(value,recorded)


def verify(jobs,segments,row):
    records={r["jid"]:r for r in jobs}
    grouped=defaultdict(list)
    byslot=defaultdict(list)
    # Ends precede arrivals/starts at a timestamp. State between changes is constant.
    events=defaultdict(lambda:[[],[],[]])
    for r in jobs:
        events[int(r["arrival_s"])][1].append(r["jid"])
    occ=overhead=cuts=0
    for s in segments:
        jid=s["jid"]
        w=int(records[jid]["width"])
        ids=tuple(map(int,s["slots"].split(",")))
        b,work,e,v,cut=[int(s[k]) for k in ("begin","work_from","end","speed","cut")]
        assert len(set(ids))==len(ids)==w and min(ids)>=0 and max(ids)<CAP
        assert min(ids)//SIZE==max(ids)//SIZE and b<=work<e
        grouped[jid].append(s)
        for i in ids:
            byslot[i].append((b,e,jid))
        events[e][0].append((jid,ids,cut))
        events[b][2].append((jid,ids))
        occ+=w*max(0,min(e,H)-b)
        overhead+=w*max(0,min(work,H)-b)
        if cut:
            assert int(s["lease"])==e
            cuts+=1
            overhead+=w*max(0,min(e,H)-(e-COST))
    for intervals in byslot.values():
        ordered=sorted(intervals)
        assert all(l[1]<=r[0] for l,r in zip(ordered,ordered[1:]))
    for jid,r in records.items():
        seg=sorted(grouped[jid],key=lambda s:int(s["begin"]))
        assert seg and int(seg[0]["begin"])==int(r["first_s"])
        assert int(seg[-1]["end"])==int(r["finish_s"]) and int(seg[-1]["cut"])==0
        required=4*int(r["reference_s"])
        saved=total_time=0
        for n,s in enumerate(seg):
            b,w,e,v,cut=[int(s[k]) for k in ("begin","work_from","end","speed","cut")]
            assert int(s["saved_ticks"])==saved and w-b==(COST if n else 0)
            assert n==0 or int(seg[n-1]["end"])<=b and int(seg[n-1]["cut"])==1
            total_time+=e-b
            if cut:
                saved+=(e-COST-w)*v
                assert 0<saved<required
            else:
                assert e-w==(required-saved+v-1)//v
        assert int(r["queued_s"])==int(r["finish_s"])-int(r["arrival_s"])-total_time
        assert int(r["preemptions"])==len(seg)-1
    waiting=set()
    occupied=set()
    last=frag=0
    for t,(ends,arrivals,starts) in sorted(events.items()):
        elapsed=max(0,min(t,H)-last)
        if elapsed and waiting:
            oldest=min((jid for jid in waiting if int(records[jid]["width"])>=4),
                       key=lambda jid:(int(records[jid]["arrival_s"]),jid),default=None)
            if oldest:
                demand=int(records[oldest]["width"])
                free=[sum(i not in occupied for i in range(d,d+SIZE)) for d in range(0,CAP,SIZE)]
                if max(free)<demand<=sum(free):
                    frag+=sum(free)*elapsed
        last=t
        for jid,ids,cut in ends:
            assert set(ids)<=occupied
            occupied.difference_update(ids)
            if cut:
                waiting.add(jid)
        waiting.update(arrivals)
        for jid,ids in starts:
            assert jid in waiting and not occupied.intersection(ids)
            waiting.remove(jid)
            occupied.update(ids)
    assert not waiting and not occupied
    assert (occ,frag,overhead,cuts)==tuple(int(row[k]) for k in ("busy_gpu_s","fragment_gpu_s","overhead_gpu_s","preemptions"))
    done=[r for r in jobs if int(r["finish_s"])<=H]
    assert len(done)==int(row["done"]) and len(jobs)-len(done)==int(row["unfinished"])
    shares=Counter(r["tenant"] for r in done)
    offered=Counter(r["tenant"] for r in jobs)
    fractions=[shares[t]/n for t,n in offered.items()]
    require_close(sum(fractions)**2/(len(fractions)*sum(x*x for x in fractions)),row["jain"])
    wide=sorted(int(r["first_s"])-int(r["arrival_s"]) for r in jobs if int(r["width"])>=4)
    assert wide[math.ceil(.95*len(wide))-1]==int(row["wide_p95_s"])
    require_close(statistics.mean(int(r["queued_s"]) for r in jobs),row["queue_s"])
    require_close(statistics.mean(int(r["finish_s"])-int(r["arrival_s"]) for r in jobs),row["jct_s"])
    # Check the printed relaxed upper bound by the price certificate proved in Lean.
    allcost=sorted(int(r["width"])*int(r["reference_s"]) for r in jobs
                   if int(r["arrival_s"])+int(r["reference_s"])<=H)
    chosen=sorted(int(r["width"])*int(r["reference_s"]) for r in done)
    assert not (Counter(chosen)-Counter(allcost)) and sum(chosen)<=CAP*H
    k=int(row["bound_jobs"])
    if k<len(allcost):
        q=allcost[k]
        assert CAP*H+sum(max(0,q-c) for c in allcost)<(k+1)*q
    else:
        assert k==len(allcost)
    assert len(done)<=k


def main():
    with (ROOT/"results/test-main-days.csv").open(encoding="utf8") as f:
        daily={(int(r["day"]),r["policy"]):r for r in csv.DictReader(f)}
    files=ROOT/"results/jobs"
    cnt=segs=jobs_checked=0
    for (k,jobs),(l,segments) in zip(groups(files/"test-main-jobs.csv.gz"),
                                      groups(files/"test-main-segments.csv.gz"),strict=True):
        assert k==l
        verify(jobs,segments,daily.pop(k))
        cnt+=1;segs+=len(segments);jobs_checked+=len(jobs)
    assert not daily
    result=dict(primary_policy_days=cnt,job_outcomes=jobs_checked,allocation_segments=segs,
                per_slot_collisions=0,atomicity_failures=0,invalid_upper_bound_certificates=0)
    print(json.dumps(result))
    (ROOT/"results/audit.json").write_text(json.dumps(result,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
