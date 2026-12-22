"""One-line reasons, written by code from the numbers (no LLM: free, instant, always true)."""
from .ranking import COVERED, Criterion, Panel


def _pct(c: Criterion, criteria: list[Criterion]) -> str:
    total = sum(x.weight for x in criteria) or 1.0
    return f"{round(100 * c.weight / total)} %"


def covered(panel: Panel, criteria: list[Criterion]) -> list[Criterion]:
    return [c for c, m in zip(criteria, panel.matches) if m >= COVERED]


def uncovered(panel: Panel, criteria: list[Criterion]) -> list[Criterion]:
    return [c for c, m in zip(criteria, panel.matches) if m < COVERED]


def reason(panel: Panel, criteria: list[Criterion], language: str = "fr", max_items: int = 4) -> str:
    fr = language == "fr"
    parts = []
    cov = sorted(covered(panel, criteria), key=lambda c: -c.weight)
    if cov:
        items = ", ".join(f"{c.name} ({_pct(c, criteria)})" for c in cov[:max_items])
        more = len(cov) - max_items
        if more > 0:
            items += f" +{more}"
        parts.append(("Couvre " if fr else "Covers ") + items)
    else:
        parts.append("Aucun critère clairement couvert" if fr else "No criterion clearly covered")
    similar = sum(m.similar_evaluations for m in panel.members)
    if similar:
        parts.append(f"{similar} évaluation{'s' if similar > 1 else ''} similaire{'s' if similar > 1 else ''}" if fr
                     else f"{similar} similar evaluation{'s' if similar > 1 else ''}")
    elif not any(m.has_history for m in panel.members):
        parts.append("pas encore d'historique" if fr else "no history yet")
    n = sum(m.upcoming for m in panel.members)
    if n == 0:
        parts.append("aucun entretien prévu cette semaine" if fr else "no interview planned this week")
    else:
        parts.append(f"{n} entretien{'s' if n > 1 else ''} cette semaine" if fr
                     else f"{n} interview{'s' if n > 1 else ''} this week")
    missing = uncovered(panel, criteria)
    if missing:
        names = ", ".join(f"{c.name} ({_pct(c, criteria)})" for c in sorted(missing, key=lambda c: -c.weight)[:3])
        parts.append(("Non couvert : " if fr else "Not covered: ") + names)
    return " · ".join(parts)
