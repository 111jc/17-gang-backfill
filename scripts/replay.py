"""Integer-time replay; hidden outcomes are owned by the environment."""
from collections import Counter, defaultdict
import heapq
import math
import statistics
import time

from model import DAY, quantile
from scheduler import Planner, SCALE, WIDE, div_up


def clairvoyant_bound(requests, truth, capacity, horizon=DAY):
    # At its fastest speed each job needs at least width * trace_duration GPU-seconds.
    demands = sorted(j.width*truth[j.jid] for j in requests if j.arrival + truth[j.jid] <= horizon)
    used = count = 0
    for demand in demands:
        if used + demand > capacity*horizon:
            break
        used += demand
        count += 1
    return count


def overlap(l, r, horizon):
    return max(0,min(r,horizon)-max(l,0))


def replay(requests, truth, name, domains=4, size=8, slow=3, cost=30, age=1800, horizon=DAY):
    if not requests or any(not 1 <= j.width <= size for j in requests):
        raise ValueError("empty block or statically infeasible job")
    p = Planner(name,domains,size,slow,cost,age,truth.__getitem__ if name=="OracleEASY" else None)
    pending = sorted(requests,key=lambda j:(j.arrival,j.jid))
    first, completion, stall = {}, {}, Counter()
    interruptions, checkpoint_s = Counter(), Counter()
    segments, events = [], []
    boundary = pos = now = busy = frag = decision_ns = decisions = 0
    serial = 0

    def start(run):
        nonlocal serial
        j = run.job
        first.setdefault(j.jid,run.begin)
        natural = run.work_from + div_up(truth[j.jid]*SCALE-run.saved,run.speed)
        cut = run.deadline is not None and natural > run.deadline - run.cost
        end = run.deadline if cut else natural
        assert end > run.begin
        heapq.heappush(events,(end,serial,j.jid,cut))
        serial += 1
        if cut:
            checkpoint_s[j.jid] += run.job.width * overlap(end-run.cost,end,horizon)
        checkpoint_s[j.jid] += run.job.width * overlap(run.begin,run.work_from,horizon)
        segments.append((j.jid,run.begin,run.work_from,end,run.speed,run.saved,
                         int(cut),run.deadline,",".join(map(str,run.slots))))

    p.start_action = start
    while events or pos < len(pending) or p.waiting:
        while events and events[0][0] == now:
            _, _, jid, cut = heapq.heappop(events)
            r = p.active[jid]
            saved = r.attained(now) if cut else truth[jid]*SCALE
            if cut:
                assert r.saved < saved < truth[jid]*SCALE
                interruptions[jid] += 1
            else:
                completion[jid] = now
            p.close(r,now,saved,cut)
            stall[jid] += now-r.begin
        while pos < len(pending) and pending[pos].arrival <= now:
            p.waiting.append(pending[pos])
            pos += 1
        tick = time.perf_counter_ns()
        p.dispatch(now)
        decision_ns += time.perf_counter_ns()-tick
        decisions += 1
        free = p.free()
        occupied = sum(j.job.width for j in p.active.values())
        assert occupied == len(p.owner)-sum(map(len,free))
        assert len(p.active)+len(p.waiting)+len(completion) == pos
        times = []
        if events:
            times.append(events[0][0])
        if pos < len(pending):
            times.append(pending[pos].arrival)
        if p.window and p.window.time > now:
            times.append(p.window.time)
        if not times:
            if len(completion) != len(requests):
                raise AssertionError("deadlock")
            break
        later = min(times)
        assert later > now
        span = overlap(now,later,horizon)
        busy += occupied*span
        if span and p.waiting:
            oldest = min((j for j in p.waiting if j.width >= WIDE),
                         key=lambda j:(j.arrival,j.jid),default=None)
            avail = len(p.owner)-occupied
            if oldest and avail >= oldest.width > max(map(len,free)):
                frag += avail*span
        now = later
    records = []
    for j in pending:
        end = completion[j.jid]
        records.append(dict(jid=j.jid,tenant=j.tenant,width=j.width,arrival_s=j.arrival,reference_s=truth[j.jid],
                            point_s=j.point,upper_s=j.upper,first_s=first[j.jid],finish_s=end,
                            queued_s=end-j.arrival-stall[j.jid],preemptions=interruptions[j.jid],
                            overhead_gpu_s_H=checkpoint_s[j.jid]))
    metrics = summarize(records,len(p.owner),horizon)
    bound = clairvoyant_bound(requests,truth,len(p.owner),horizon)
    assert metrics["done"] <= bound
    metrics.update(bound_jobs=bound,busy_gpu_s=busy,fragment_gpu_s=frag,capacity_gpu_s=len(p.owner)*horizon,
                   occupancy=busy/(len(p.owner)*horizon),fragment=frag/(len(p.owner)*horizon),
                   windows=p.reservations,in_window=p.admissions,decision_ns=decision_ns,decisions=decisions)
    return metrics,records,segments


def summarize(records,capacity,horizon=DAY):
    offered, done_t = Counter(), Counter()
    wide_wait, waits, jct, queued = [], [], [], []
    done = 0
    for r in records:
        tenant = r["tenant"]
        offered[tenant] += 1
        if r["finish_s"] <= horizon:
            done_t[tenant] += 1
            done += 1
        wait = r["first_s"] - r["arrival_s"]
        waits.append(wait)
        queued.append(r["queued_s"])
        jct.append(r["finish_s"]-r["arrival_s"])
        if r["width"] >= WIDE:
            wide_wait.append(wait)
    shares = [done_t[k]/n for k,n in offered.items()]
    square = sum(x*x for x in shares)
    jain = sum(shares)**2/(len(shares)*square) if square else 0
    return dict(offered=len(records),wide=len(wide_wait),tenants=len(offered),done=done,unfinished=len(records)-done,
                throughput=done/(capacity*horizon/3600),wide_p95_s=quantile(wide_wait,.95) if wide_wait else None,
                jain=jain,first_wait_s=statistics.mean(waits),queue_s=statistics.mean(queued),
                jct_s=statistics.mean(jct),wide_max_s=max(wide_wait,default=None),
                preemptions=sum(r["preemptions"] for r in records),overhead_gpu_s=sum(r["overhead_gpu_s_H"] for r in records))
