"""Build both IEEE conference PDFs with XeLaTeX/BibTeX (Tectonic or latexmk)."""
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import urllib.request
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]
PAPER=ROOT/"paper"
IEEE={"IEEEtran.cls":("IEEEtran.cls","da751920a317ed318b7b5cd7fa585a6cc7d28502d457856382e9be24b10a3bd7"),
      "IEEEtran.bst":("bibtex/IEEEtran.bst","314f0ece704568faf827011bac498650691b2b5ee06320720830e782416d5a5f")}


def build():
    tectonic=os.environ.get("TECTONIC") or shutil.which("tectonic")
    latexmk=shutil.which("latexmk")
    if not tectonic and not latexmk:
        raise SystemExit("Provide Tectonic 0.15+ or latexmk with XeLaTeX/BibTeX.")
    env=os.environ.copy()
    (ROOT/"logs").mkdir(exist_ok=True)
    if os.name=="nt" and not env.get("FONTCONFIG_FILE"):
        cfg=ROOT/"tmp/fonts.conf"
        cfg.parent.mkdir(exist_ok=True)
        fontdir=(Path(os.environ["WINDIR"])/"Fonts").as_posix()
        cfg.write_text("<fontconfig><dir>"+escape(fontdir)+"</dir><cachedir>"+
                       escape((ROOT/"tmp/fc-cache").as_posix())+"</cachedir></fontconfig>",encoding="utf8")
        env["FONTCONFIG_FILE"]=str(cfg)
    cache=ROOT/"tmp/tex"
    cache.mkdir(parents=True,exist_ok=True)
    for name,(remote,sha) in IEEE.items():
        path=cache/name
        if not path.exists():
            url="https://mirrors.ctan.org/macros/latex/contrib/IEEEtran/"+remote
            with urllib.request.urlopen(url,timeout=90) as a,path.open("wb") as b:
                shutil.copyfileobj(a,b)
        assert hashlib.sha256(path.read_bytes()).hexdigest()==sha,name
    for lang in ("en","zh"):
        target="gang-backfill-"+lang
        out=ROOT/"tmp/latex"/lang
        out.mkdir(parents=True,exist_ok=True)
        for p in [*PAPER.glob("*.tex"),*PAPER.glob("*.bib"),*(cache/k for k in IEEE)]:
            shutil.copy2(p,out/p.name)
        args=([tectonic,"-r","3","--keep-logs","--keep-intermediates",target+".tex"] if tectonic else
              [latexmk,"-xelatex","-interaction=nonstopmode","-halt-on-error",target+".tex"])
        run=subprocess.run(args,cwd=out,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        console=run.stdout.decode("utf8",errors="replace")
        (ROOT/("logs/compile-"+lang+".log")).write_text(console,encoding="utf8")
        if run.returncode:
            raise RuntimeError(console[-3500:])
        tex=(out/(target+".log")).read_text(encoding="utf8",errors="replace")
        aux=(out/(target+".aux")).read_text(encoding="utf8")
        if "There were undefined references" in tex or "Citation " in tex and "undefined" in tex or "Missing character: " in tex:
            raise RuntimeError("Unresolved text or references in "+str(out))
        assert len(re.findall(r"\\bibcite\{",aux))==12
        shutil.copyfile(out/(target+".pdf"),PAPER/(target+".pdf"))
        shutil.copyfile(out/(target+".log"),ROOT/("logs/typeset-"+lang+".log"))
        print(target, (PAPER/(target+".pdf")).stat().st_size, "bytes",flush=True)


if __name__=="__main__":
    build()
