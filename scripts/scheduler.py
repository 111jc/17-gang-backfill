"""Online decisions. Actual service requirements enter only through the explicit oracle callback."""
from collections import defaultdict
from dataclasses import dataclass
from math import ceil

from model import Request

WIDE = 4
SCALE = 4
POLICIES = ("FCFS", "FirstFit", "PredSJF", "EASY", "LeaseEASY", "Gavel-R", "Sia-R",
            "Guard", "NoMargin", "NoTopology", "NoAge", "OracleEASY")
BASELINES = POLICIES[:7]
GUARD = ("Guard", "NoMargin", "NoTopology", "NoAge")
RESERVE = ("EASY", "LeaseEASY", "OracleEASY", *GUARD)


def div_up(n, d):
    return (n + d - 1) // d


@dataclass
class Active:
    job: Request
    slots: tuple
    speed: int
    begin: int
    work_from: int
    saved: int
    deadline: int | None
    cost: int

    def attained(self, now):
        stop = now if self.deadline is None else min(now, self.deadline - self.cost)
        return self.saved + max(0, stop - self.work_from) * self.speed


@dataclass
class Window:
    head: Request
    slots: frozenset
    time: int


def reserve_window(pools, releases, width, pooled=False):
    """Use the earliest width-th release in one domain; stable slot-index ties."""
    groups = [sum((list(p) for p in pools), [])] if pooled else pools
    choices = []
    for p in groups:
        if len(p) >= width:
            ids = sorted(p, key=lambda i: (releases[i], i))[:width]
            choices.append((max(releases[i] for i in ids), tuple(ids)))
    when, ids = min(choices)
    return when, frozenset(ids)


def fits_gate(now, predicted, restore, cost, deadline, old):
    # Multiplication keeps the aged half-window test exact at equality.
    factor = 2 if old else 1
    return now + factor * (restore + predicted) + cost <= deadline


def best_subset(jobs, space, score):
    """Exact 0/1 knapsack for one domain. Ties keep the earlier queue solution."""
    dp = [(0, ()) for _ in range(space + 1)]
    for j in jobs:
        w = j.width
        if w > space:
            continue
        benefit = score(j)
        for cap in range(space, w-1, -1):
            earlier, ids = dp[cap-w]
            if earlier + benefit > dp[cap][0]:
                dp[cap] = (earlier + benefit, ids + (j,))
    return dp[-1][1]


class Planner:
    def __init__(self, name, domains, size, slow, cost, age, oracle=None):
        if name not in POLICIES or domains < 1 or size < 1 or not 0 < slow <= SCALE:
            raise ValueError("bad policy or cluster")
        if (name == "OracleEASY") != (oracle is not None):
            raise ValueError("oracle access does not match policy")
        self.name, self.size, self.slow = name, size, slow
        self.cost, self.age, self.oracle = cost, age, oracle
        self.pools = [tuple(range(d*size, (d+1)*size)) for d in range(domains)]
        # owner is the entire allocation ledger. Slots are acquired only in launch().
        self.owner = [None] * (size*domains)
        self.active, self.waiting = {}, []
        self.saved = defaultdict(int)
        self.preempted = set()
        self.tenant_service = defaultdict(int)
        self.window = None
        self.reservations = self.admissions = 0
        self.start_action = None

    def speed(self, j, dom):
        return SCALE if dom % 2 == j.kind else self.slow

    def forecast_ticks(self, j, attained, upper=False):
        if self.oracle:
            return max(1, self.oracle(j.jid)*SCALE - attained)
        total = (j.upper if upper else j.point)*SCALE
        # If a job outlives its estimate, only its elapsed service is known.
        while total <= attained:
            total *= 2
        return total - attained

    def predicted_release(self, run, t):
        at = run.attained(t)
        p = self.forecast_ticks(run.job, at)
        end = max(t, run.work_from) + div_up(p, run.speed)
        if run.deadline is not None and end > run.deadline - run.cost:
            return run.deadline
        return end

    def free(self):
        return [tuple(i for i in p if self.owner[i] is None) for p in self.pools]

    def groups(self, job, free):
        return sorted((d for d, p in enumerate(free) if len(p) >= job.width),
                      key=lambda d: (-self.speed(job,d),len(free[d]),d))

    def launch(self, t, j, ids, lease=None):
        ids = tuple(ids)
        if (len(ids) != j.width or len(set(ids)) != j.width or not ids
            or min(ids) < 0 or max(ids) >= len(self.owner)
            or ids[0]//self.size != max(ids)//self.size
            or min(ids)//self.size != max(ids)//self.size
            or any(self.owner[i] is not None for i in ids)):
            raise AssertionError("illegal gang")
        restore = self.cost if j.jid in self.preempted else 0
        if lease is not None and lease - self.cost <= t + restore:
            raise AssertionError("lease cannot make progress")
        r = Active(j,ids,self.speed(j,ids[0]//self.size),t,t+restore,
                   self.saved[j.jid],lease,self.cost)
        for i in ids:
            self.owner[i] = j.jid
        self.active[j.jid] = r
        self.waiting.remove(j)
        self.start_action(r)

    def close(self, r, t, saved, interrupted):
        for i in r.slots:
            if self.owner[i] != r.job.jid:
                raise AssertionError("wrong owner at release")
            self.owner[i] = None
        del self.active[r.job.jid]
        self.tenant_service[r.job.tenant] += (saved-r.saved)*r.job.width
        if interrupted:
            self.saved[r.job.jid] = saved
            self.preempted.add(r.job.jid)
            self.waiting.append(r.job)

    def choose_head(self,t):
        if self.name in GUARD and self.name != "NoAge":
            old = [j for j in self.waiting if j.width >= WIDE and t-j.arrival >= self.age]
            if old:
                return old[0]
        return self.waiting[0]

    def new_window(self, head, t):
        releases = [t]*len(self.owner)
        for run in self.active.values():
            end = self.predicted_release(run,t)
            for i in run.slots:
                releases[i] = end
        when, ids = reserve_window(self.pools,releases,head.width,self.name == "NoTopology")
        self.reservations += 1
        return Window(head,ids,when)

    def reserved(self,t):
        free = self.free()
        while self.waiting:
            if self.window and self.window.time <= t:
                # Keep the protected owner even when an incumbent overruns its estimate.
                head = self.window.head
                self.window = None
            else:
                head = self.window.head if self.window else self.choose_head(t)
            domains = self.groups(head,free)
            if domains:
                d = domains[0]
                self.launch(t,head,free[d][:head.width])
                self.window = None
                free = self.free()
                continue
            if not self.window:
                self.window = self.new_window(head,t)
            break
        if not self.waiting:
            self.window = None
            return
        w = self.window
        old = (self.name in GUARD and self.name != "NoAge" and w.head.width >= WIDE
               and t - w.head.arrival >= self.age)
        leases = self.name == "LeaseEASY" or self.name in GUARD
        cost = self.cost if leases else 0
        for job in self.waiting.copy():
            if job == w.head:
                continue
            candidates = self.groups(job,free)
            chosen = None
            for d in candidates:
                outside = tuple(i for i in free[d] if i not in w.slots)
                if len(outside) >= job.width:
                    chosen = (outside[:job.width], None)
                    break
            if chosen is None:
                for d in candidates:
                    upper = self.name in GUARD and self.name != "NoMargin"
                    pred = div_up(self.forecast_ticks(job,self.saved[job.jid],upper),self.speed(job,d))
                    restore = self.cost if job.jid in self.preempted else 0
                    if fits_gate(t,pred,restore,cost,w.time,old):
                        ids = sorted(free[d], key=lambda i: i in w.slots)[:job.width]
                        chosen = (ids, w.time if leases else None)
                        self.admissions += 1
                        break
            if chosen:
                self.launch(t,job,*chosen)
                free = self.free()

    def dispatch(self,t):
        self.waiting.sort(key=lambda j:(j.arrival,j.jid))
        if not self.waiting:
            self.window = None
            return
        if self.name in RESERVE:
            self.reserved(t)
            return
        free = self.free()
        if self.name == "Sia-R":
            # Rigid per-domain specialization of a normalized-goodput assignment objective.
            # Give each waiting job a small positive unallocated rate (1/4 of fast).
            # Delta of -1/r: 4 - 4/speed. Integer scale 12 handles speeds 2,3,4.
            for d, slots in enumerate(free):
                chosen = best_subset(self.waiting,len(slots),
                                     lambda j: 48 - 48//self.speed(j,d))
                pos = 0
                for job in chosen:
                    self.launch(t,job,slots[pos:pos+job.width])
                    pos += job.width
            return
        if self.name == "Gavel-R":
            # Round effective service into rigid gangs, prioritizing the least served tenant.
            service = self.tenant_service.copy()
            for run in self.active.values():
                service[run.job.tenant] += (run.attained(t)-run.saved)*run.job.width
            while self.waiting:
                pairs = [(j,d) for j in self.waiting for d in self.groups(j,free)]
                if not pairs:
                    break
                job,d = min(pairs,key=lambda x:(service[x[0].tenant], -self.speed(*x),
                                                 x[0].arrival,x[0].jid,len(free[x[1]]),x[1]))
                self.launch(t,job,free[d][:job.width])
                # One nominal 60-s round of entitlement avoids tie monopolies in this batch.
                service[job.tenant] += 60*job.width*self.speed(job,d)
                free = self.free()
            return
        queue = (sorted(self.waiting,key=lambda j:(j.point,j.arrival,j.jid))
                 if self.name == "PredSJF" else self.waiting.copy())
        for job in queue:
            choices = self.groups(job,free)
            if choices:
                d = choices[0]
                self.launch(t,job,free[d][:job.width])
                free = self.free()
            elif self.name == "FCFS":
                break
