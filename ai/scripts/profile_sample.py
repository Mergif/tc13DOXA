"""Build profiles for a varied sample of CVs, to check their quality before ingesting all 400.

    python -m scripts.profile_sample                      # 20 varied CVs from the default folder
    python -m scripts.profile_sample CV-0003 CV-0209      # specific CVs
    python -m scripts.profile_sample --all                # every CV not done yet (resumable: re-run after a stop)
    set CV_DIR=D:\\path\\to\\cvs                            # other folder

Writes one JSON per CV to data/profiles/ (gitignored: CVs are personal data) and prints a summary.
"""
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from app.cv.service import build_record
from app.cv.schema import latest_date_in
from app.cv.text import is_heading, pdf_to_text

CV_DIR = Path(os.getenv("CV_DIR", r"D:\Dev_Projects\TC\CV-ATS-400-DZ"))
OUT = Path(__file__).resolve().parent.parent / "data" / "profiles"
PARALLEL = int(os.getenv("PROFILE_PARALLEL", "6"))


def varied_sample(n: int = 20) -> list:
    """Shortest, longest, fewest recognised headings, and a random rest (English and French mixed)."""
    files = sorted(CV_DIR.glob("*.pdf"))
    stats = []
    for f in files:
        text = pdf_to_text(f.read_bytes())
        stats.append((f.stem, len(text), sum(is_heading(l) for l in text.splitlines())))
    pick = [s[0] for s in sorted(stats, key=lambda s: s[1])[:4]]
    pick += [s[0] for s in sorted(stats, key=lambda s: -s[1])[:3]]
    pick += [s[0] for s in sorted(stats, key=lambda s: s[2]) if s[0] not in pick][:3]
    rest = [s[0] for s in stats if s[0] not in pick]
    random.Random(7).shuffle(rest)
    return sorted(pick + rest[: n - len(pick)])


def run_one(cv_id: str):
    t0 = time.time()
    try:
        data = (CV_DIR / f"{cv_id}.pdf").read_bytes()
        # sample CVs have no upload date: "present" = the latest year the CV mentions
        rec = build_record(cv_id, data, as_of=latest_date_in(pdf_to_text(data)))
    except Exception as e:  # keep going: one bad CV must not stop the batch
        return cv_id, None, f"{type(e).__name__}: {e}", time.time() - t0
    (OUT / f"{cv_id}.json").write_text(rec.model_dump_json(indent=2), encoding="utf-8")
    return cv_id, rec, None, time.time() - t0


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]
    if args == ["--all"]:
        ids = [f.stem for f in sorted(CV_DIR.glob("*.pdf")) if not (OUT / f"{f.stem}.json").exists()]
    else:
        ids = args or varied_sample()
    print(f"{len(ids)} CVs -> {OUT}  ({PARALLEL} in parallel)\n", flush=True)
    results, t0 = [], time.time()
    with ThreadPoolExecutor(PARALLEL) as pool:
        for i, fut in enumerate(as_completed([pool.submit(run_one, cv) for cv in ids]), 1):
            cv_id, rec, err, sec = fut.result()
            results.append((cv_id, rec, err, sec))
            if len(ids) > 25:  # long run: one progress line per CV
                status = f"FAILED {err[:80]}" if err else f"ok {rec.tokens} tok"
                print(f"[{i}/{len(ids)} {time.time() - t0:.0f}s] {cv_id} {status}", flush=True)
    results.sort(key=lambda r: r[0])

    print(f"{'cv':9} {'lg':2} {'exp':>3} {'prj':>3} {'edu':>3} {'trn':>3} {'skl':>3} {'lng':>3} {'drop':>4} {'tok':>6} {'sec':>4}  domains / exp months")
    total, fails = 0, 0
    for cv_id, rec, err, sec in results:
        if err:
            fails += 1
            print(f"{cv_id:9} FAILED  {err[:100]}")
            continue
        p = rec.profile
        total += rec.tokens
        print(f"{cv_id:9} {rec.language:2} {len(p.experiences):3} {len(p.projects):3} {len(p.education):3} {len(p.trainings):3} "
              f"{len(p.skills):3} {len(p.languages):3} {len(rec.dropped):4} {rec.tokens:6} {sec:4.0f}  "
              f"{rec.as_of[:4]} {', '.join(p.domains)} / {json.dumps(rec.experience_months)}")
    print(f"\n{len(ids) - fails} ok, {fails} failed, {total} tokens ({total // max(1, len(ids) - fails)} per CV)")
    dropped = [(cv, d) for cv, rec, _, _ in results if rec for d in rec.dropped]
    if dropped:
        print("\ndropped items (not found in the CV):")
        for cv, d in dropped:
            print(f"  {cv}: {d}")


if __name__ == "__main__":
    main()
