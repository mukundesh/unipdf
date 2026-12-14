"""What changes between two versions of unipdf, over any number of PDFs.

    uv run python tools/compare_versions.py --old v0.2.3 --out DIR PDF|FOLDER|LIST.txt ...

Reads every PDF with both versions and writes to DIR:

    report.tsv    a line per PDF: verdict, words, changed words, known words and signs before and after
    changes.tsv   every change of a word, old -> new, how often, and one place to look
    summary.txt   the counts, also printed at the end

Run it before every release: the tests hold a few dozen PDFs, this holds as
many as there are. It changes nothing but DIR. Run it again after a stop, or
with more PDFs: what DIR has read is not read again (delete DIR to start over).

A version is a git tag or commit, or `.` for this working tree (the default
of --new; with changes not committed, it is read again each time). A LIST.txt names a PDF a line. Verdicts:

    same      the same words in the same order
    better    more of its words are known ones, and no more signs of broken text
    level     it changed and neither count says which is right
    CHECK     fewer known words, more signs, less text, or an error only the
              new version gives: look at it before releasing
    unread    neither version opens it (no such file, not a PDF); it is tried
              again the next time

Known words and signs: tests/textsigns.py. A verdict is a count, not a
reading: look at changes.tsv too.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tests"))


# ------------------------------------------------- reading, in a process of one version

def read_one(path: str, pages: int) -> dict:
    """{"path", "pages": [[word, [x0, y0, x1, y1]], ...] per page} or {"path", "error"}"""
    import logging

    logging.disable(logging.CRITICAL)
    import unipdf

    try:
        with open(path, "rb") as f:
            data = f.read()
        doc = unipdf.open(data, pages=list(range(pages)) if pages else None)
        return {"path": path, "pages": [
            [[w.text, [round(x, 1) for x in w.bbox or ()]] for w in page.words] for page in doc.pages]}
    except Exception as e:  # noqa: BLE001 - an error is a result here
        return {"path": path, "error": f"{type(e).__name__}: {e}"[:300]}


def read_all(args) -> None:
    todo = [p for p in args.list.read_text(encoding="utf-8").splitlines() if p not in done_paths(args.reads)]
    t0, n = time.time(), 0
    with open(args.reads, "a", encoding="utf-8") as out:
        def keep(record):
            nonlocal n
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            n += 1
            if n % 100 == 0 or n == len(todo):
                out.flush()
                left = (time.time() - t0) / n * (len(todo) - n) / 60
                print(f"  {args.label}: {n} of {len(todo)} PDFs, about {left:.0f} min left", flush=True)

        queue, again = list(reversed(todo)), []
        while queue:
            pool, running = ProcessPoolExecutor(args.workers), {}
            try:
                while queue or running:
                    while queue and len(running) < args.workers * 2:
                        running[pool.submit(read_one, queue[-1], args.pages)] = queue[-1]
                        queue.pop()
                    for f in wait(running, return_when=FIRST_COMPLETED).done:
                        keep(f.result())
                        del running[f]
            except BrokenProcessPool:  # one of these stopped its process: each again, alone
                again += running.values()
            finally:
                pool.shutdown(cancel_futures=True)
        for path in again:
            try:
                with ProcessPoolExecutor(1) as pool:
                    keep(pool.submit(read_one, path, args.pages).result())
            except BrokenProcessPool:
                keep({"path": path, "error": "the process stopped (out of memory, or a crash in MuPDF)"})


def records(reads: Path):
    """(offset, record); a last line cut off by a stop is passed over"""
    if not reads.exists():
        return
    with open(reads, "rb") as f:
        while True:
            at, line = f.tell(), f.readline()
            if not line:
                return
            try:
                yield at, json.loads(line)
            except ValueError:
                continue


def done_paths(reads: Path) -> set[str]:
    if reads.exists() and reads.stat().st_size:  # end a line cut off by a stop
        with open(reads, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
    return {r["path"] for _, r in records(reads) if "error" not in r}  # an error is tried again


# ------------------------------------------------- comparing

def numbers(words) -> Counter:
    """the numbers on a page, whatever script their digits are in and however they are cut into words"""
    digits = "".join(str(unicodedata.digit(c)) if c.isdigit() else " " for w in words for c in w + " ")
    return Counter(digits.split())


def compare(old: dict, new: dict, changes: dict) -> dict:
    """a line of report.tsv; the changed words are counted in `changes`"""
    from textsigns import DEVA, is_known, known_share, signs

    row = {"verdict": "same", "why": "", "pages": "", "words": "", "words_new": "", "changed": 0, "known_old": "",
           "known_new": "", "signs_old": "", "signs_new": "", "known_lost": 0, "number_pages": ""}
    if "error" in old or "error" in new:
        row["verdict"] = "CHECK" if "error" in new and "error" not in old else \
            "better" if "error" in old and "error" not in new else "unread"
        row["why"] = " | ".join(f"{v}: {d['error']}" for v, d in (("old", old), ("new", new)) if "error" in d)
        return row
    a = [w for page in old["pages"] for w, _ in page]
    b = [w for page in new["pages"] for w, _ in page]
    row.update(pages=len(new["pages"]), words=len(a), words_new=len(b))
    if len(old["pages"]) != len(new["pages"]):
        row.update(verdict="CHECK", why="another number of pages")
        return row
    if [[w for w, _ in p] for p in old["pages"]] == [[w for w, _ in p] for p in new["pages"]]:
        return row

    other_numbers = []
    for number, (p, q) in enumerate(zip(old["pages"], new["pages"]), 1):
        if numbers([w for w, _ in p]) != numbers([w for w, _ in q]):
            other_numbers.append(number)
        at = defaultdict(list)
        for w, box in q:
            at[tuple(box)].append(w)
        for w, box in p:
            here = at[tuple(box)]
            v = here.pop(0) if here else None
            if v == w:
                continue
            row["changed"] += 1
            if v is None:
                continue  # its words are cut otherwise there: the counts below see it
            kind = ("known -> unknown" if is_known(w) and not is_known(v) and DEVA.search(w) else
                    "unknown -> known" if is_known(v) and not is_known(w) else "other")
            row["known_lost"] += kind == "known -> unknown"
            seen = changes.setdefault((kind, w, v), [0, f"{new['path']}#page={number}"])
            seen[0] += 1
    (ka, da), (kb, db), sa, sb = known_share(a), known_share(b), signs(a), signs(b)
    row.update(known_old=f"{ka / max(da, 1):.3f}", known_new=f"{kb / max(db, 1):.3f}",
               signs_old=sum(sa.values()), signs_new=sum(sb.values()),
               number_pages=",".join(map(str, other_numbers[:20])))
    why = []
    if ka / max(da, 1) > kb / max(db, 1) + 0.001:
        why.append("fewer known words")
    for k in sorted(sb):
        if sb[k] > sa[k]:
            why.append(f"{k} {sa[k]} -> {sb[k]}")
    if sum(map(len, b)) < 0.95 * sum(map(len, a)) and kb <= ka:
        why.append("less text")
    row["verdict"] = "CHECK" if why else "better" if kb > ka or sum(sb.values()) < sum(sa.values()) else "level"
    row["why"] = "; ".join(why)
    return row


def report(out: Path, paths: list[str]) -> str:
    # where each PDF's last reading stands; the files are too big to hold
    at = [{r["path"]: at for at, r in records(out / f"{side}.jsonl")} for side in ("old", "new")]
    changes, rows = {}, []
    with open(out / "old.jsonl", "rb") as f, open(out / "new.jsonl", "rb") as g:
        for path in paths:
            f.seek(at[0][path])
            g.seek(at[1][path])
            rows.append({"pdf": path, **compare(json.loads(f.readline()), json.loads(g.readline()), changes)})
    order = {"CHECK": 0, "unread": 1, "level": 2, "better": 3, "same": 4}
    rows.sort(key=lambda r: (order[r["verdict"]], r["pdf"]))
    with open(out / "report.tsv", "w", encoding="utf-8") as f:
        keys = ["verdict", "why", "pages", "words", "words_new", "changed", "known_old", "known_new", "signs_old",
                "signs_new", "known_lost", "number_pages", "pdf"]
        f.write("\t".join(keys) + "\n")
        f.writelines("\t".join(" ".join(str(r[k]).split()) for k in keys) + "\n" for r in rows)
    with open(out / "changes.tsv", "w", encoding="utf-8") as f:
        f.write("kind\told\tnew\ttimes\tplace\n")
        kinds = {"known -> unknown": 0, "other": 1, "unknown -> known": 2}
        f.writelines(f"{kind}\t{' '.join(w.split())}\t{' '.join(v.split())}\t{n}\t{place}\n" for (kind, w, v), (n, place) in sorted(changes.items(), key=lambda c: (kinds[c[0][0]], -c[1][0])))

    count = Counter(r["verdict"] for r in rows)
    lines = [f"{len(rows)} PDFs compared, {sum(r['words'] or 0 for r in rows):,} words"]
    lines += [f"  {count[v]:6}  {v}" for v in ("same", "better", "level", "CHECK", "unread")]
    changed = [r for r in rows if r["verdict"] != "same" and r["known_old"]]
    if changed:
        total = sum(r["words"] for r in changed)
        lines.append("known words in those that changed: " + " -> ".join(
            f"{sum(float(r[k]) * r['words'] for r in changed) / max(total, 1):.1%}" for k in ("known_old", "known_new"))
            + "; signs of broken text: " + " -> ".join(
            str(sum(r[k] for r in changed)) for k in ("signs_old", "signs_new")))
    for r in rows[:15]:
        if r["verdict"] == "CHECK":
            lines.append(f"CHECK {r['pdf']}: {r['why']}")
    text = "\n".join(lines)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    return text


# ------------------------------------------------- the command

CHANGED = " with changes not committed"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", HERE, *args], capture_output=True, text=True, check=True).stdout


def source(version: str, folder: Path) -> tuple[Path, str]:
    """(the folder to import unipdf from, what it is)"""
    if version == ".":
        version = git("rev-parse", "--short", "HEAD").strip()
        if git("status", "--porcelain", "src").strip():
            return HERE / "src", version + CHANGED
    try:
        commit = git("rev-parse", "--short", f"{version}^{{commit}}").strip()
    except subprocess.CalledProcessError:
        sys.exit(f"no version {version}: a tag or commit of {HERE}, or .")
    dest = folder / commit
    dest.mkdir()
    tar = subprocess.run(["git", "-C", HERE, "archive", commit, "src"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=tar, check=True)
    return dest / "src", commit


def find(names: list[str]) -> list[str]:
    out = []
    for name in names:
        p = Path(name).expanduser()
        if p.is_dir():  # with the folders that are links
            out += sorted(os.path.join(d, f) for d, _, files in os.walk(p, followlinks=True)
                          for f in files if f.lower().endswith(".pdf"))
        elif p.suffix.lower() == ".pdf":
            out.append(str(p))
        elif p.is_file():
            out += [line.strip() for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        else:
            sys.exit(f"{name}: no such file or folder")
    return list(dict.fromkeys(out))


def main() -> None:
    if sys.argv[1:2] == ["--read"]:  # this script again, with one version on its path
        ap = argparse.ArgumentParser()
        for a, t in (("--list", Path), ("--reads", Path), ("--label", str), ("--pages", int), ("--workers", int)):
            ap.add_argument(a, type=t)
        return read_all(ap.parse_args(sys.argv[2:]))

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdfs", nargs="+", help="PDFs, folders of them, or text files with a PDF a line")
    ap.add_argument("--old", required=True, help="a tag or commit, such as v0.2.3")
    ap.add_argument("--new", default=".", help="a tag or commit; default this working tree")
    ap.add_argument("--out", required=True, type=Path, help="the folder to write to")
    ap.add_argument("--pages", type=int, default=12, help="read the first N pages of each; 0 for all (default 12)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) // 2))
    args = ap.parse_args()

    paths = find(args.pdfs)
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sources = {"old": source(args.old, Path(tmp))}
        if sources["old"][1] == git("rev-parse", "--short", "HEAD" if args.new == "." else args.new).strip() and \
                not (args.new == "." and git("status", "--porcelain", "src").strip()):
            sys.exit("--old and --new are the same version")
        sources["new"] = source(args.new, Path(tmp))
        made = {"old": sources["old"][1], "new": sources["new"][1], "pages": args.pages}
        info = args.out / "versions.json"
        if info.exists() and (was := json.loads(info.read_text())) != made:
            sys.exit(f"{args.out} holds a comparison of {was}, not {made}: name another --out, or delete it")
        info.write_text(json.dumps(made) + "\n")
        if made["new"].endswith(CHANGED):  # the changes may be others than last time
            (args.out / "new.jsonl").unlink(missing_ok=True)
        print(f"unipdf {made['old']} -> {made['new']}, {len(paths)} PDFs, "
              f"{f'the first {args.pages} pages of each' if args.pages else 'every page'}", flush=True)
        lst = Path(tmp) / "pdfs.txt"
        lst.write_text("\n".join(paths) + "\n", encoding="utf-8")
        for side, (src, what) in sources.items():
            subprocess.run([sys.executable, __file__, "--read", "--list", lst, "--reads", args.out / f"{side}.jsonl",
                            "--label", f"{side} ({what})", "--pages", str(args.pages), "--workers", str(args.workers)],
                           env={**os.environ, "PYTHONPATH": str(src)}, check=True)
    print(report(args.out, paths))
    print(f"\nread {args.out}/report.tsv (CHECK first) and {args.out}/changes.tsv")


if __name__ == "__main__":
    main()
