"""Pre-screening demo on the CVs in the database (load them first: python -m scripts.load_profiles).

    python -m scripts.screening_demo              developer request, LLM judges the top 8
    python -m scripts.screening_demo nassim 5     account-manager request, top 5
    python -m scripts.screening_demo dev 0        ranking only (free)
"""
import sys
import time

from app.cv.store import load_pool, profiles_info
from app.db import session
from app.screening.service import screen
from scripts.samples import dev_request, nassim_request

ICON = {"met": "✔", "partial": "~", "not_met": "✘", "unclear": "?"}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    top_n = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    req = dev_request() if which == "dev" else nassim_request()
    with session() as s:
        pool = load_pool(s)
        info = profiles_info(s, sorted({c.cv_id for c in pool}))
    print(f"request: {req.title}")
    for q in req.requirements:
        print(f"  {q.id} {q.level.value:12} {q.label}")
    t0 = time.time()
    result = screen(req, pool, top_n=top_n)
    print(f"\npool {result.pool_size} CVs, judged {result.judged}, {result.tokens} tokens, {time.time() - t0:.0f}s\n")

    for c in result.candidates[:max(top_n, 10)]:
        who = info.get(c.cv_id, {})
        marks = " ".join(f"{v.requirement_id}{ICON[v.verdict]}" for v in c.verdicts) if c.judged else "(not judged)"
        print(f"#{c.rank:<3} {c.cv_id} {c.score:.3f}  {(c.suggestion or ''):10} {marks:22} {who.get('city', '')}")
        if not c.judged and c.warnings:
            print(f"      {c.warnings[-1][:150]}")
    for c in [c for c in result.candidates if c.judged][:3]:
        print(f"\n--- {c.cv_id}: {c.suggestion} ---\n{c.summary}\nreason: {c.reason}")
        for v in c.verdicts:
            for e in v.evidence[:2]:
                print(f"   {v.requirement_id} {ICON[v.verdict]} [{e['item_id']}] \"{e['quote'][:90]}\"")
        for w in c.warnings:
            print(f"   warning: {w}")


if __name__ == "__main__":
    main()
