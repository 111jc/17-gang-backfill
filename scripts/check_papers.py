"""Check final labels, citations, numeric agreement, page text and rendered PDF pages."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
from pypdf import PdfReader


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--render",action="store_true")
    render=p.parse_args().render
    compare=[]
    reports={}
    labels={"eq:window":"1","eq:gate":"2","eq:metrics":"3","tab:policy":"I","tab:paired":"II","fig:sweep":"1"}
    for lang in ("en","zh"):
        base="gang-backfill-"+lang
        tex=(ROOT/"paper"/(base+".tex")).read_text(encoding="utf8")
        assert tex.startswith(r"\documentclass[conference]{IEEEtran}") and r"\bibliographystyle{IEEEtran}" in tex
        aux=(ROOT/"tmp/latex"/lang/(base+".aux")).read_text(encoding="utf8")
        actual=dict(re.findall(r"\\newlabel\{((?:eq|tab|fig):[^}]+)\}\{\{([^}]+)\}",aux))
        assert labels==actual,(lang,actual)
        citations=dict(re.findall(r"\\bibcite\{([^}]+)\}\{(\d+)\}",aux))
        assert len(citations)==12
        log=(ROOT/("logs/typeset-"+lang+".log")).read_text(encoding="utf8")
        assert not re.search(r"Overfull \\[hv]box|Missing character:|There were undefined references|Citation .+ undefined",log)
        shared=Counter(re.findall(r"\\([A-Za-z]+)\b",tex))
        md=(ROOT/"paper/numbers.tex").read_text(encoding="utf8")
        macros=dict(re.findall(r"\\newcommand\{\\([A-Za-z]+)\}\{([^}]+)\}",md))
        numeric_macros={k:shared[k] for k in macros if k in shared}
        path=ROOT/"paper"/(base+".pdf")
        doc=PdfReader(path)
        content=[(page.extract_text() or "") for page in doc.pages]
        assert all(len(t.strip())>500 for t in content)
        joined=re.sub(r"\s","", "".join(content)).replace(",","").replace("−","-").replace("–","-")
        assert "??" not in joined
        assert "JiacongLiang" in joined and "Codex" in joined
        assert ("研究报告" if lang=="zh" else "Researchreport") in joined
        for k in ("Jobs","Wide","GuardDone","EasyDone","GRate","ERate","GWait","EWait","RateLow","RateHigh",
                  "WaitLow","WaitHigh","FairSlackLow","WaitSlackHigh","Coverage","WideCoverage","Bound",
                  "SmallSpeed","LargeSpeed","PrimaryWall"):
            assert macros[k] in joined,(lang,k,macros[k])
        for word in (("Limitations","Conclusion","References") if lang=="en" else ("局限","结论","参考文献")):
            assert word.casefold() in joined.casefold(),(lang,word)
        if render:
            dest=ROOT/"tmp/pdfs"
            dest.mkdir(parents=True,exist_ok=True)
            subprocess.run(["pdftoppm","-r","115","-png",str(path),str(dest/lang)],check=True)
            assert all((dest/(lang+"-"+str(i)+".png")).is_file() for i in range(1,len(doc.pages)+1))
        compare.append((citations,numeric_macros))
        reports[lang]=dict(pages=len(doc.pages),letter_points=[float(v) for v in doc.pages[0].mediabox[2:]],
                           numbered_objects=actual,citations=len(citations),shared_numeric_macros=sorted(numeric_macros),
                           rendered_now=render,pdf_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    assert compare[0]==compare[1],compare
    (ROOT/"results/paper-check.json").write_text(json.dumps(reports,indent=2),encoding="utf8")
    print("Matched equations, tables, figure, 12 references and",len(compare[0][1]),"numeric macros;",[r["pages"] for r in reports.values()],"pages")


if __name__=="__main__":
    main()
