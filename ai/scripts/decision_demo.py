"""Live demo of a disagreement at the final decision (real LLM + CV database), through the HTTP endpoints.

    python -m scripts.decision_demo

HR Direction votes no (spoken English, Docker, "je le sens pas"), the manager votes yes (best React/Node profile).
Shows the disagreement map, the evidence board, the options, then both pick the targeted interview.
"""
import json
import os
from datetime import date

from fastapi.testclient import TestClient

from app.main import app

JOB, CV = "JOB-DEV-01", "CV-0322"
HR = {"X-User-Id": "drh", "X-User-Role": "hr"}
MG = {"X-User-Id": "manager", "X-User-Role": "manager"}
if os.getenv("AI_SERVICE_KEY"):
    HR["X-AI-Key"] = MG["X-AI-Key"] = os.environ["AI_SERVICE_KEY"]


def show(title, data):
    print(f"\n===== {title} =====")
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def main() -> None:
    c = TestClient(app)
    ref = {"job_id": JOB, "cv_id": CV}
    c.post("/v1/decision/vote", headers=HR, json={**ref, "decision": "no_hire",
           "ratings": {"q1": 4, "q2": 3, "q3": 2, "q4": 1},
           "argument": "Techniquement bon, mais son anglais oral est trop faible pour la documentation et il n'a "
                       "jamais utilisé Docker. Et puis honnêtement je le sens pas pour l'équipe."})
    r = c.post("/v1/decision/vote", headers=MG, json={**ref, "decision": "hire",
               "ratings": {"q1": 4, "q2": 3, "q3": 3, "q4": 3},
               "argument": "C'est le meilleur profil React/Node que nous ayons vu. Docker s'apprend en deux "
                           "semaines chez nous, et l'anglais n'est qu'un plus pour la documentation."}).json()
    show("CASE AFTER BLIND VOTES", {k: r[k] for k in ("status", "ratings", "available_options", "next_step")})

    b = c.post("/v1/decision/board", headers=HR, json=ref)
    show("EVIDENCE BOARD", b.json())
    o = c.post("/v1/decision/options", headers=HR, json=ref)
    show("OPTIONS", o.json())

    body = {**ref, "option": "targeted_test", "today": str(date.today())}
    c.post("/v1/decision/choose", headers=HR, json=body)
    r = c.post("/v1/decision/choose", headers=MG, json=body).json()
    show("BOTH CHOSE THE TARGETED INTERVIEW", {k: r.get(k) for k in ("status", "next_step", "pending_action")})
    print(f"\ntokens: board {b.json().get('tokens')}, options {o.json().get('tokens')}")


if __name__ == "__main__":
    main()
