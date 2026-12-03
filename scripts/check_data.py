"""Audit chronological disjointness and the historical availability of terminal labels."""
import csv
import json
from model import ROOT, DAY, samples
from prepare import sha


def main():
    manifest=json.loads((ROOT/"data/derived/manifest.json").read_text(encoding="utf8"))
    all_ids=set()
    cutoffs={}
    split_counts={}
    for split,meta in manifest["splits"].items():
        path=ROOT/"data/derived"/(split+".csv.gz")
        assert sha(path)==meta["sha256"]
        lo,hi=[d*DAY for d in meta["days"]]
        count=0
        for jid,_,width,arrival,start,end,_ in samples(split):
            assert jid not in all_ids and lo<=arrival<hi and arrival<=start<end and 1<=width<=8
            all_ids.add(jid)
            if split in ("fit","margin") and end<=hi:
                cutoffs[jid]=hi
            count+=1
        assert count==meta["jobs"]
        split_counts[split]=count
    checked=0
    jobtable=ROOT/"data/raw/pai_job_table.csv"
    assert sha(jobtable)==manifest["raw_csv_sha256"]["job"]
    with jobtable.open(encoding="utf8",newline="") as f:
        for jid,_,_,status,_,end in csv.reader(f):
            if jid in cutoffs:
                assert status=="Terminated" and int(float(end))<=cutoffs[jid]
                checked+=1
    assert checked==len(cutoffs)
    stats=dict(split_counts=split_counts,disjoint_ids=len(all_ids),training_and_margin_labels_checked=checked,
               job_terminal_after_fit_cutoff=0)
    (ROOT/"results/data-audit.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print(json.dumps(stats))


if __name__=="__main__":
    main()
