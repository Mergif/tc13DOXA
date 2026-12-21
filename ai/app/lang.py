"""French or English? Decided by code (common words), so the model does not have to guess. Pure code."""
import re
from typing import Optional

FR = set("""
je tu il elle nous vous ils elles on le la les un une des du de au aux et ou mais donc car ni que qui quoi dont où
est sont suis sommes êtes ai avons avez ont fait faire être avoir pour avec sans dans sur sous chez par pas plus
très bien oui non merci bonjour ce cette ces mon ma mes notre nos votre vos leur leurs juste aussi encore déjà
c'est j'ai il faut besoin quelqu'un personne poste postes mois ans semaines
""".split())
EN = set("""
i you he she we they it the a an and or but so because that which who what where when is are am was were be been
have has had do does did for with without in on at by from not no yes very well thanks hello this these those my
our your their just also still already need someone people position positions months years weeks
it's that's i'm we're don't can't
""".split())


def detect(text: str) -> Optional[str]:
    """'fr', 'en', or None when the text is too short or mixed to tell."""
    words = re.findall(r"[a-zà-ÿ']+", text.lower().replace("’", "'"))
    fr = sum(w in FR for w in words)
    en = sum(w in EN for w in words)
    if fr == en:
        return None
    return "fr" if fr > en else "en"


def conversation_language(latest: str, earlier: list) -> str:
    """The language of the latest message; if it is too short to tell ("Oui", "Alger"), the last one that was clear."""
    for text in [latest, *reversed(earlier)]:
        lang = detect(text)
        if lang:
            return lang
    return "fr"
