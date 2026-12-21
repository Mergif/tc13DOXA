"""Steps 3 and 4 on Nassim's approved request, with the real LLM.   Run from ai/:  python -m scripts.posting_demo

1. first draft of the posting (salary left empty on purpose -> placeholder + 'missing')
2. the recruiter refuses and asks "plus court" -> revised draft
3. channels: ranking of every catalog channel + captions for the recommended ones
"""
from app.posting.service import draft_posting, plan_channels
from scripts.samples import nassim_request, nassim_terms

LINE = "=" * 70


def show_draft(label, r):
    print(f"\n{LINE}\n{label}\n{LINE}\n{r.posting.full_text}\n")
    print(f"missing : {r.missing or 'nothing -> ready for HR'}")
    if r.dropped_ids or r.restored_ids:
        print(f"guard   : dropped invented {r.dropped_ids}, restored must-haves {r.restored_ids}")
    print(f"tokens  : {r.tokens}")


def main() -> None:
    request, terms = nassim_request(), nassim_terms()

    first = draft_posting(request, terms)
    show_draft("1. FIRST DRAFT", first)

    second = draft_posting(request, terms, previous=first.posting, instruction="plus court, ton plus direct")
    show_draft("2. REGENERATED WITH: 'plus court, ton plus direct'", second)

    plan = plan_channels(second.posting, request)
    print(f"\n{LINE}\n3. CHANNELS\n{LINE}")
    for c in plan.channels:
        mark = "★" if c.recommended else " "
        print(f"{mark} {c.fit:<6} {c.name:<40} {c.reason}")
    for c in plan.channels:
        if c.caption:
            print(f"\n--- caption: {c.name} ({len(c.caption)} chars) ---\n{c.caption}")
    print(f"\nnote for HR : {plan.strategy_note}")
    print(f"warnings    : {plan.warnings or 'none'}")
    print(f"tokens      : {plan.tokens}")
    print(f"\nTOTAL tokens: {first.tokens + second.tokens + plan.tokens}")


if __name__ == "__main__":
    main()
