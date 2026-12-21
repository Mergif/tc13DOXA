"""Talk to the scheduling agent in the terminal, through the real HTTP endpoints (in-process).

    python -m scripts.assistant_cli                 # as an HR user
    python -m scripts.assistant_cli --role manager  # read-only role: cannot propose or confirm

Commands: /confirm   /cancel   /interviews   /reset   /quit
Try: "Planifie les entretiens des candidats présélectionnés pour le poste de développeur"
     then /confirm, then "Amina est malade demain, réorganise ses entretiens"
"""
import argparse
import json
import os

from fastapi.testclient import TestClient

from app.main import app


def show_action(a: dict) -> None:
    print(f"\n  [PROPOSITION {a['id']} - {a['summary']} - expire {a['expires_at'][11:16]}]")
    for line in a["plan"]:
        note = f"   ({line['note']})" if line.get("note") else ""
        print(f"   - {line['candidate']:<22} {line['interview']:<24} {line['start']:<24} {' + '.join(line['evaluators'])}{note}")
    print("  -> /confirm or /cancel")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", default="hr", choices=["hr", "evaluator_internal", "manager"])
    ap.add_argument("--user", default="demo-user")
    args = ap.parse_args()
    client = TestClient(app)
    headers = {"X-User-Id": args.user, "X-User-Role": args.role}
    if os.getenv("AI_SERVICE_KEY"):
        headers["X-AI-Key"] = os.environ["AI_SERVICE_KEY"]
    messages, pending, total = [], None, 0
    print(f"Assistant de planification ({args.role}). /confirm /cancel /interviews /reset /quit\n")
    while True:
        try:
            text = input("vous> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text == "/quit":
            break
        if text == "/reset":
            messages, pending = [], None
            continue
        if text == "/interviews":
            for iv in client.get("/v1/assistant/interviews", headers=headers).json():
                print(f"   {iv['when']:<24} {iv['candidate']:<22} {iv['interview']:<24} {' + '.join(iv['evaluators'])}")
            continue
        if text in ("/confirm", "/cancel"):
            if not pending:
                print("  (aucune proposition en attente)")
                continue
            r = client.post(f"/v1/assistant{text}/{pending}", headers=headers)
            data = r.json()
            if r.status_code != 200:
                print(f"  ERREUR {r.status_code}: {data.get('detail')}")
                continue
            if text == "/confirm" and data["kind"] == "reschedule":
                print(f"  {len(data['interviews'])} entretien(s) déplacés.")
            elif text == "/confirm":
                print(f"  {len(data['interviews'])} entretien(s) enregistrés. Questions générées ({data['tokens']} tokens):")
                for qs in data["questions"]:
                    print(f"\n  == {qs['type_name']} ==")
                    for q in qs["questions"]:
                        print(f"   [{q['requirement_id']}] {q['question']}\n        attendu : {q['look_for']}")
                    for cv, fus in qs["followups"].items():
                        for f in fus:
                            print(f"   {cv} ({f['item_id']}) {f['question']}")
                for w in data["warnings"]:
                    print(f"  ! {w}")
            else:
                print("  proposition annulée")
            done = (f"Proposition confirmée : {len(data['interviews'])} entretien(s) enregistrés." if text == "/confirm"
                    else "Proposition annulée.")
            messages.append({"role": "assistant", "content": done})
            pending = None
            continue

        messages.append({"role": "user", "content": text})
        r = client.post("/v1/assistant/chat", headers=headers, json={"messages": messages})
        if r.status_code != 200:
            print(f"  ERREUR {r.status_code}: {r.json().get('detail')}")
            messages.pop()
            continue
        data = r.json()
        total += data["tokens"]
        for step in data["trace"]:
            mark = "ok" if step["ok"] else f"ERREUR {step['result'].get('error')}"
            print(f"  . {step['tool']}({json.dumps(step['args'], ensure_ascii=False)}) {mark}")
        print(f"\nassistant> {data['reply']}")
        messages.append({"role": "assistant", "content": data["reply"]})
        if data["pending_action"]:
            pending = data["pending_action"]["id"]
            show_action(data["pending_action"])
        for w in data["warnings"]:
            print(f"  ! {w}")
        print(f"  ({data['tokens']} tokens, total {total})\n")


if __name__ == "__main__":
    main()
