"""Load the saved profiles (data/profiles/*.json) into the database: profile + chunks + local embeddings.
No LLM call, no token: re-run it as often as needed (Docker today, Neon tomorrow).

    docker compose up -d                                   (local database)
    python -m scripts.load_profiles                        load every JSON file
    python -m scripts.load_profiles --ask "Power BI dans une banque"   then try a search
"""
import argparse
import time
from pathlib import Path

from app.cv.schema import CVRecord
from app.cv.store import counts, save_record, search_chunks
from app.db import init_db, session

PROFILES = Path(__file__).resolve().parent.parent / "data" / "profiles"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ask", help="a question to try after loading")
    ap.add_argument("--skip-load", action="store_true", help="only run the question")
    args = ap.parse_args()

    init_db()
    if not args.skip_load:
        files = sorted(PROFILES.glob("*.json"))
        print(f"loading {len(files)} profiles from {PROFILES} (first run downloads the embedding model, ~1.1 GB)")
        t0 = time.time()
        total = 0
        with session() as s:
            for i, f in enumerate(files, 1):
                total += save_record(s, CVRecord.model_validate_json(f.read_text(encoding="utf-8")))
                if i % 20 == 0:
                    s.commit()
                    print(f"  {i}/{len(files)}  ({time.time() - t0:.0f}s)")
            s.commit()
        print(f"done: {total} chunks in {time.time() - t0:.0f}s")

    with session() as s:
        cvs, chunks = counts(s)
        print(f"database: {cvs} CVs, {chunks} chunks")
        if args.ask:
            print(f"\nquestion: {args.ask}")
            for r in search_chunks(s, args.ask, k=10):
                kw = ",".join(r["keywords"]) or "-"
                print(f"  {r['score']:.3f} (sim {r['similarity']:.3f}, kw {kw:12}) {r['cv_id']} {r['item_id']:4} {r['text'][:90]}")


if __name__ == "__main__":
    main()
