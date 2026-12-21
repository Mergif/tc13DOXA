"""Talk to the assistant in the terminal.   Run from the ai/ folder:  python -m scripts.chat_cli"""
from app.request_assistant.schema import JobRequest
from app.request_assistant.service import turn


def main() -> None:
    draft, history, total = JobRequest(), [], 0
    print("Describe the person you want to hire.   /draft = show the draft   /quit = exit\n")
    while True:
        try:
            msg = input("Manager > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not msg:
            continue
        if msg == "/quit":
            break
        if msg == "/draft":
            print(draft.model_dump_json(indent=2))
            continue

        r = turn(draft, history, msg)
        draft, history, total = r.draft, r.history, total + r.tokens

        print(f"\nBot     > {r.message}")
        if r.quick_replies:
            print("          [" + " | ".join(r.quick_replies) + "]")
        print(f"\n          missing: {r.missing if r.missing else 'nothing -> READY FOR REVIEW'}")
        if r.restored_ids:
            print(f"          guard restored dropped items: {r.restored_ids}")
        print(f"          tokens this turn: {r.tokens} (session: {total})\n")

    print("\nFinal draft:")
    print(draft.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
