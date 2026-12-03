"""Verify the release inventory in a checkout or a downloaded archive."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import zipfile

MANIFEST = "SHA256SUMS"


def safe(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or ":" in name or "\\" in name or ".." in p.parts or p.as_posix()!=name:
        raise ValueError("Invalid archive path: "+name)
    return name


def entries(data):
    result = {}
    for row in data.decode("utf8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)",row)
        if match is None:
            raise ValueError("Malformed SHA256SUMS")
        sha, name = match.groups()
        safe(name)
        if name in result or name == MANIFEST:
            raise ValueError("Duplicate or recursive manifest entry")
        result[name] = sha
    if not result:
        raise ValueError("Empty manifest")
    return result


def check_archive(path):
    with zipfile.ZipFile(path) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        names = [safe(i.filename) for i in files]
        if len(names)!=len(set(names)) or any((i.external_attr>>16)&0o170000==0o120000 for i in files):
            raise ValueError("Duplicate file or symlink in archive")
        m, = [n for n in names if PurePosixPath(n).name==MANIFEST]
        pre = m[:-len(MANIFEST)]
        if not all(n.startswith(pre) for n in names):
            raise ValueError("Unexpected archive prefix")
        result = entries(z.read(m))
        actual = {n[len(pre):] for n in names}
        if set(result)|{MANIFEST} != actual:
            raise ValueError("Extra or missing archive files")
        for name, wanted in result.items():
            if hashlib.sha256(z.read(pre+name)).hexdigest()!=wanted:
                raise ValueError("Hash mismatch: "+name)
        return len(result)


def check_tree(folder,strict):
    expected = entries((folder/MANIFEST).read_bytes())
    for n, want in expected.items():
        path = folder/n
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=want:
            raise ValueError("Hash mismatch: "+n)
    if strict:
        actual={p.relative_to(folder).as_posix() for p in folder.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(folder).parts}
        if set(expected)|{MANIFEST}!=actual:
            raise ValueError("Extra or missing checkout files")
    return len(expected)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("path",type=Path,nargs="?",default=Path(__file__).resolve().parents[1])
    ap.add_argument("--strict",action="store_true",help="reject extra files in a clean checkout")
    args=ap.parse_args()
    count=check_tree(args.path,args.strict) if args.path.is_dir() else check_archive(args.path)
    print(f"Verified {count} payload SHA-256 values and the manifest inventory.")
