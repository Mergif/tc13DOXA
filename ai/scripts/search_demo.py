"""Free CV search demo (load the CVs first: python -m scripts.load_profiles).

    python -m scripts.search_demo "Qui a déjà travaillé avec React et Node.js en entreprise ?"
"""
import sys
import time

from app.cv.schema import detect_language
from app.cv.store import search_chunks
from app.db import session
from app.search.service import CHUNKS, answer_question

ICON = {"yes": "✔", "partial": "~", "no": "✘"}


def main():
    question = " ".join(sys.argv[1:]) or "Qui a de l'expérience en analyse de données dans le secteur bancaire ?"
    t0 = time.time()
    with session() as s:
        chunks = search_chunks(s, question, k=CHUNKS)
    r = answer_question(question, chunks, detect_language(question))
    print(f"question: {question}\n\n{r.answer}\n({r.tokens} tokens, {time.time() - t0:.0f}s)\n")
    for h in r.hits:
        print(f"{ICON[h.match]} {h.cv_id}  {h.why}")
        for e in h.evidence[:2]:
            print(f"     [{e['item_id']}] \"{e['quote'][:100]}\"")
    for w in r.warnings:
        print(f"warning: {w}")


if __name__ == "__main__":
    main()
