import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
from model import Request
from scheduler import Planner, POLICIES, fits_gate, reserve_window, best_subset
from replay import replay, clairvoyant_bound


def job(jid,width,at,point=10,upper=None,kind=0):
    return Request(jid,jid,width,at,kind,point,upper if upper is not None else point)


class AllocationTests(unittest.TestCase):
    def test_window_vs_exhaustive_real_subsets(self):
        for releases in itertools.product(range(3), repeat=6):
            pools = [(0,1,2),(3,4,5)]
            for width in (1,2,3):
                t,s = reserve_window(pools,releases,width)
                expected = min(max(releases[i] for i in ids) for p in pools
                               for ids in itertools.combinations(p,width))
                self.assertEqual(t,expected)
                self.assertEqual(len(s),width)
                self.assertTrue(any(s <= set(p) for p in pools))

    def test_gate_exhaustive(self):
        for now,p,restore,c,d,old in itertools.product(range(3),range(1,5),range(3),range(3),range(12),[False,True]):
            self.assertEqual(fits_gate(now,p,restore,c,d,old),
                             d-now-c >= (2 if old else 1)*(p+restore))

    def test_ledger_refuses_partial_or_invalid_allocations(self):
        j=job("a",2,0)
        p=Planner("EASY",2,2,3,0,10)
        p.waiting=[j]
        p.start_action=lambda r: None
        for ids in [(0,), (0,0), (1,2), (-1,0), (0,4)]:
            with self.assertRaises(AssertionError):
                p.launch(0,j,ids)
            self.assertEqual(p.owner,[None]*4)
        p.launch(0,j,(0,1))
        b=job("b",2,0)
        p.waiting=[b]
        with self.assertRaises(AssertionError):
            p.launch(0,b,(0,1))
        self.assertEqual(p.owner,["a","a",None,None])

    def test_clipped_checkpoint_and_overshoot(self):
        jobs = [job("a",1,0,20),job("b",2,1,5),job("c",1,2,5)]
        truth={"a":20,"b":5,"c":100}
        m,rows,segs = replay(jobs,truth,"Guard",1,2,4,2,1000,50)
        idx={r["jid"]:r for r in rows}
        self.assertEqual(idx["b"]["first_s"],20)
        self.assertEqual(idx["c"]["preemptions"],1)
        self.assertEqual(idx["c"]["overhead_gpu_s_H"],4)
        self.assertEqual(idx["c"]["finish_s"],111)
        self.assertEqual(m["unfinished"],1)
        e,rows,_ = replay(jobs,truth,"EASY",1,2,4,2,1000,50)
        self.assertEqual(next(r for r in rows if r["jid"]=="b")["first_s"],102)

    def test_overrun_of_original_incumbent_moves_window(self):
        jobs=[job("a",1,0,10),job("b",2,1),job("c",1,2,3)]
        m,rs,_=replay(jobs,{"a":100,"b":5,"c":5},"Guard",1,2,4,1,10,50)
        self.assertEqual(next(r for r in rs if r["jid"]=="b")["first_s"],100)
        self.assertGreater(m["windows"],1)

    def test_age_prefers_already_waiting_wide(self):
        p=Planner("Guard",1,8,3,0,15)
        p.waiting=[job("a",1,0),job("b",4,2)]
        self.assertEqual(p.choose_head(16).jid,"a")
        self.assertEqual(p.choose_head(17).jid,"b")

    def test_infeasible_and_fragmented_pooled_reservation(self):
        with self.assertRaises(ValueError):
            replay([job("x",9,0)],{"x":3},"Guard",2,8)
        releases=[0,10,0,10]
        self.assertEqual(reserve_window([(0,1),(2,3)],releases,2)[0],10)
        self.assertEqual(reserve_window([(0,1),(2,3)],releases,2,True)[0],0)

    def test_all_policies_tiny_ground_truth_and_past_visibility(self):
        jobs=[job("a",2,0,10),job("b",1,3,2)]
        for name in POLICIES:
            m,r,s=replay(jobs,{"a":8,"b":2},name,1,2,4,1,100,9)
            self.assertEqual([i["first_s"] for i in r],[0,8])
            self.assertEqual(m["done"],1)
            self.assertEqual(m["busy_gpu_s"],17)
        self.assertFalse(hasattr(jobs[0],"duration"))
        with self.assertRaises(ValueError):
            Planner("Guard",1,2,3,1,100,lambda _: 100)
        different = [job("a",1,0,20),job("b",2,1,5),job("c",1,2,5)]
        for name in POLICIES[:-1]:
            histories=[]
            for c in [50,100]:
                _,_,ss = replay(different,{"a":20,"b":5,"c":c},name,1,2,4,2,1000,25)
                histories.append([(j,t,slots) for j,t,_,_,_,_,_,_,slots in ss if t<10])
            self.assertEqual(*histories)

    def test_quota_bound_and_batch_by_enumeration(self):
        js=[job("a",1,0),job("b",1,0),job("c",2,0)]
        for cap in [1,2,3,4]:
            for ds in itertools.product(range(1,5),repeat=3):
                truth=dict(zip("abc",ds))
                bound=clairvoyant_bound(js,truth,cap,3)
                best=max(len(s) for k in range(4) for s in itertools.combinations(js,k)
                         if all(truth[j.jid]<=3 for j in s)
                         and sum(truth[j.jid]*j.width for j in s)<=cap*3)
                self.assertEqual(bound,best)
                subset=best_subset(js,cap,lambda j:truth[j.jid])
                self.assertEqual(sum(truth[j.jid] for j in subset),
                                 max(sum(truth[j.jid] for j in s) for k in range(4)
                                     for s in itertools.combinations(js,k) if sum(j.width for j in s)<=cap))


if __name__ == "__main__":
    unittest.main()
