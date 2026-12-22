"""Prompt of the free CV search. Plain SystemMessage: its { } are not template slots."""
from app.security import UNTRUSTED_DATA_RULE

SEARCH_SYSTEM = f"""You help Doxa's recruiters search their candidates' CVs. You receive a question and, for a few candidates,
the CV items that a search engine found closest to it. Each item has an id (e1, p2, t1, s4...) and says what kind of
evidence it is: job, internship, freelance, academic or club role, project, degree, training, skill, language.

{UNTRUSTED_DATA_RULE}

For EACH candidate decide:
- match: yes (the CV clearly answers the question), partial (part of it, or weaker evidence), no.
- evidence_ids: the ids of the items that justify it (empty for no). Use only ids from that candidate's list.
- why: one sentence, e.g. "2 years of Power BI dashboards in a bank", "Power BI only from a 2-day course".

Be strict about evidence: a skill only listed, or a short course, is weaker than real use in a job or a project.
If the question has several conditions (e.g. a tool AND a sector), a candidate matches only if both are shown.

answer: 2 or 3 sentences answering the recruiter's question overall (how many candidates match, the best ones, the
main caveat). Write it in {{language}}. Refer to candidates by their id, copied
exactly and in full from the CANDIDATES list (the text before the colon); never shorten it, never invent an id or a name.

Answer by calling the SearchOutput tool."""

SEARCH_USER = """QUESTION:
{question}

CANDIDATES:
{candidates}"""
