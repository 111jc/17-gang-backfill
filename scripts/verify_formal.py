"""Build pinned Lean, check its axiom report, compare the actual Python ledger and gate."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from model import ROOT, Request
from scheduler import Planner, fits_gate


def main():
    f=ROOT/"formal"
    lake=shutil.which("lake")
    if not lake:
        raise SystemExit("Install the toolchain named in formal/lean-toolchain and place lake on PATH.")
    env=os.environ.copy()
    env["PATH"]=str(Path(lake).parent)+os.pathsep+env["PATH"]
    def run(*args):
        p=subprocess.run([lake,*args],cwd=f,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        text=p.stdout.decode("utf8",errors="replace")
        if p.returncode:
            raise RuntimeError(text)
        return text
    version=run("env","lean","--version")
    assert "4.19.0" in version,version
    for path in f.glob("*.lean"):
        assert not re.search(r"\b(sorry|admit|axiom)\b",path.read_text(encoding="utf8"))
    build=run("build")
    (ROOT/"logs/lean-build.log").write_text(version+build,encoding="utf8")
    axioms=run("env","lean","Gang.lean")
    (ROOT/"logs/lean-axioms.log").write_text(axioms,encoding="utf8")
    found=re.findall(r"'Gang\.(\w+)' (?:depends on axioms: \[([^\]]*)\]|does not depend on any axioms)",axioms)
    assert len(found)==11 and all(set(a.split(", "))<={"","propext","Quot.sound","Classical.choice"} for _,a in found)
    lines=run("exe","differential").splitlines()
    n_ledger=n_gate=0
    for line in lines:
        if not line.startswith(("ledger,","gate,")):
            continue
        kind,*fields=line.split(",")
        *args,expected=map(int,fields)
        if kind=="ledger":
            occ,pick,d,w=args
            ids=tuple(i for i in range(4) if pick>>i & 1)
            p=Planner("EASY",2,2,3,30,1800)
            j=Request("new","tenant",w,0,0,10,20)
            p.owner=["old" if occ>>i & 1 else None for i in range(4)]
            before=p.owner.copy()
            p.waiting=[j]
            p.start_action=lambda r:None
            try:
                if any(i//2!=d for i in ids):
                    raise AssertionError("not in proposed domain")
                p.launch(0,j,ids)
                ok=True
            except AssertionError:
                ok=False
            assert p.owner==[("new" if ok and i in ids else v) for i,v in enumerate(before)]
            n_ledger+=1
        else:
            t,p,rd,wr,deadline,old=args
            ok=fits_gate(t,p,rd,wr,deadline,bool(old))
            n_gate+=1
        assert ok==bool(expected),(line,ok)
    assert (n_ledger,n_gate)==(1536,2592)
    report=dict(lean_version=version.strip(),theorems=len(found),ledger_cases=n_ledger,
                gate_cases=n_gate,table_sha256=hashlib.sha256(("\n".join(lines)+"\n").encode()).hexdigest())
    (ROOT/"results/formal.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report))


if __name__=="__main__":
    main()
