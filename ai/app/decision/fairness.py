"""Off-criteria detector (pure code, FR/EN): arguments that rest on something the approved request does not ask for.

It never blocks a vote: it shows a neutral flag so the discussion comes back to the agreed criteria.
  protected  = characteristics that must not influence hiring (age, sex, family, religion, origin, health, looks)
  subjective = impressions with nothing to check ("feeling", "intuition")
The LLM adds a third kind on the evidence board: criteria absent from the request (e.g. "no MBA").
"""
import re

from app.cv.text import plain

_TERMS = {
    "protected": {
        "age": r"\b(age|jeune|trop jeune|vieux|vieille|trop vieux|too old|too young|retraite|ans? de plus que)\b",
        "sex/gender": r"\b(femme|homme|fille|garcon|woman|man|girl|guy|feminin|masculin|female|male)\b",
        "family": r"\b(enceinte|grossesse|enfants?|bebe|marie|mariee|celibataire|pregnan\w*|kids?|children|married|maternite|maternity)\b",
        "religion": r"\b(religion|religieux|religieuse|voile|voilee|hijab|barbe|priere|ramadan|religious|beard|prayer)\b",
        "origin": r"\b(origine|origin|accent|nationalite|nationality|etranger|etrangere|foreigner|ethni\w*|race)\b",
        "health": r"\b(handicap\w*|sante|malade|maladie|disab\w*|health|illness|sick)\b",
        "appearance": r"\b(physique|apparence|moche|poids|appearance|ugly|pretty|tenue vestimentaire)\b",
    },
    "subjective": {
        "impression": r"\b(feeling|je le sens pas|je la sens pas|je ne le sens pas|intuition|gut|vibe|pas le profil|pas la tete de l'emploi|pas le bon profil|doesn'?t feel right)\b",
    },
}
_COMPILED = {kind: {name: re.compile(p) for name, p in terms.items()} for kind, terms in _TERMS.items()}

# Phrases that contain a listed word but are normal recruiting talk.
_ALLOWED_CONTEXT = re.compile(r"\b(age d'or|sante financiere|condition physique requise)\b")


def flags(text: str) -> list[dict]:
    """[{kind, topic, words}] for the argument `text`."""
    t = _ALLOWED_CONTEXT.sub(" ", plain(text or ""))
    out = []
    for kind, topics in _COMPILED.items():
        for topic, rx in topics.items():
            words = sorted({m.group(0) for m in rx.finditer(t)})
            if words:
                out.append({"kind": kind, "topic": topic, "words": words})
    return out


def message(flag: dict, language: str = "fr") -> str:
    if flag["kind"] == "protected":
        return (f"Cet argument évoque « {', '.join(flag['words'])} » ({flag['topic']}) : ce n'est pas un critère "
                "du poste et cela ne doit pas peser dans la décision." if language == "fr" else
                f"This argument mentions '{', '.join(flag['words'])}' ({flag['topic']}): not a job criterion, "
                "it must not weigh in the decision.")
    return ("Impression personnelle sans élément vérifiable : à rattacher à un critère du poste ou à une preuve."
            if language == "fr" else "Personal impression with nothing to check: tie it to a job criterion or evidence.")
