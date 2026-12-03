"""Fetch publisher-checked tables, join rigid jobs, and create chronological inputs."""
import collections
import csv
import gzip
import hashlib
import io
import json
import shutil
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
DERIVED = ROOT / "data/derived"
BASE = "https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2020GPUTraces/"
HASHES = {"job": "379ecb3becaba347f44a53bf7eb53e54b185221b2a0338a3f828828d269ba96c",
          "task": "6954802b457305f8a9e480ef97c40060baee59649fd3adc62c5a1e048aa058de"}
DAY = 86400
SUBSAMPLE = 16


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(key):
    name = "pai_" + key + "_table"
    archive = RAW / (name + ".tar.gz")
    dest = RAW / (name + ".csv")
    if dest.exists() and sha(dest) == HASHES[key]:
        return dest
    for attempt in range(3):
        try:
            if not archive.is_file() or attempt:
                with urllib.request.urlopen(BASE + archive.name, timeout=90) as src, archive.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            with tarfile.open(archive) as tar, dest.open("wb") as dst:
                shutil.copyfileobj(tar.extractfile(name + ".csv"), dst)
            if sha(dest) == HASHES[key]:
                return dest
            raise ValueError("publisher checksum mismatch: " + key)
        except (OSError, tarfile.TarError, ValueError):
            if attempt == 2:
                raise
            time.sleep(1)


def sampled(job_name):
    return int.from_bytes(hashlib.sha256(job_name.encode()).digest()[:4], "big") % SUBSAMPLE == 0


def integer(s):
    x = float(s)
    if not x.is_integer():
        raise ValueError(s)
    return int(x)


def main():
    started = time.perf_counter()
    RAW.mkdir(parents=True, exist_ok=True)
    DERIVED.mkdir(parents=True, exist_ok=True)
    job_path, task_path = (fetch(k) for k in ("job", "task"))
    counts = collections.Counter()
    jobs = {}
    with job_path.open(encoding="utf8", newline="") as f:
        for jid, _, user, status, arrival, end in csv.reader(f):
            counts["all_job_rows"] += 1
            # Fit on the available historical logs; thin later blocks uniformly.
            historical = arrival and 0 <= float(arrival) < 14 * DAY
            if not historical and not sampled(jid) and jid not in jobs:
                continue
            counts["sampled_job_rows"] += 1
            if jid in jobs:
                jobs[jid] = None
                counts["duplicate_job_rows"] += 1
                continue
            jobs[jid] = (user, status, arrival, end)
    tasks = {}
    with task_path.open(encoding="utf8", newline="") as f:
        for row in csv.reader(f):
            counts["all_task_rows"] += 1
            if row[0] in jobs:
                tasks[row[0]] = None if row[0] in tasks else row[1:]
    blocks = collections.defaultdict(list)
    for jid, job in jobs.items():
        task = tasks.get(jid)
        if job is None or task is None:
            counts["exclude_ambiguous_or_missing"] += 1
            continue
        user, status, arrival, end = job
        role, instances, task_status, start, stop, _, _, gpu, _ = task
        if status != "Terminated" or task_status != "Terminated":
            counts["exclude_unsuccessful"] += 1
            continue
        try:
            a, b, e, j_end, n, g = map(integer, (arrival, start, stop, end, instances, gpu))
        except ValueError:
            counts["exclude_invalid_fields"] += 1
            continue
        if not (user and 0 <= a <= b < e <= j_end):
            counts["exclude_chronology_or_user"] += 1
            continue
        w = n * g // 100
        if n < 1 or g < 100 or g % 100 or not 1 <= w <= 8:
            counts["exclude_footprint"] += 1
            continue
        day = a // DAY
        if not 0 <= day < 56:
            counts["exclude_calendar"] += 1
            continue
        # GPU type in the task table is the *assigned* device: never read as a feature.
        group = hashlib.sha256(("class:" + user).encode()).digest()[0] % 2
        blocks[day].append((jid, user, w, a, b, e, group))
    out = {"source_commit": "3858992ca41bf92082e6d6522ddf0bebd14e838b",
           "raw_csv_sha256": HASHES, "modulus_after_day_14": SUBSAMPLE, "counts": dict(counts), "splits": {}}
    for label, lo, hi in (("fit", 0, 14), ("margin", 14, 21), ("dev", 21, 28), ("test", 28, 56)):
        path = DERIVED / (label + ".csv.gz")
        count = wide = 0
        with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as z:
            with io.TextIOWrapper(z, encoding="utf8", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(("id", "tenant", "width", "submit", "trace_start", "trace_end", "class"))
                for d in range(lo, hi):
                    for row in sorted(blocks[d], key=lambda t: (t[3], t[0])):
                        w.writerow(row)
                        count += 1
                        wide += row[2] >= 4
        out["splits"][label] = dict(days=[lo, hi], jobs=count, wide=wide, sha256=sha(path))
        if label != "test":
            print(label, count, wide)
    (DERIVED / "manifest.json").write_text(json.dumps(out, indent=2), encoding="utf8")
    print("Input hashes verified. Wall seconds", round(time.perf_counter() - started, 3))


if __name__ == "__main__":
    main()
