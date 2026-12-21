"""Prompt that turns one CV into a CVProfile. Plain SystemMessage: its { } are not template slots."""
from app.security import UNTRUSTED_DATA_RULE

PROFILE_SYSTEM = f"""You read one candidate's CV and fill a structured profile. Recruiters will search and compare candidates with it, so it must be faithful.

{UNTRUSTED_DATA_RULE}

ONLY WHAT IS WRITTEN
- Extract only what the CV says. Never add a skill, a tool, a level or a date that is not written.
- Every item has a quote: copy 4 to 20 words EXACTLY as they appear in the CV, even when the text looks broken by the PDF conversion (split words, odd letters). Code checks every quote against the CV and deletes items whose quote is not found.
- The name and contact details were removed and replaced by [candidate], [email], [phone], [url]: ignore them.

WHERE THINGS GO
- experiences: every role under an experience heading. kind:
  job = paid employment; internship = stage / internship; freelance = self-employed or client work;
  academic = a school project listed as experience (e.g. "2CP Project", "PFE"); club = a role in a student club or association; volunteer = unpaid civic work.
  Put the tools used in that role in its skills list.
- projects: items under a projects heading. context: professional, academic, personal, hackathon or club.
- education: degrees and schools (high school included). degree as written; if the CV gives no degree name, write the school level as written (e.g. "Première année"). status ongoing if the CV says expected / en cours / current year.
- trainings: courses, certifications, MOOCs, bootcamps, workshops. NOT degrees. Copy the duration if written (it matters: a 2-day course is not experience).
- skills: name as written in the CV (its quote must contain it). Items of the skills / compétences / qualités sections, plus any tool clearly listed elsewhere. category: technical (programming language, method), tool (software, platform), domain (business field), soft (personal quality).
- languages: only languages the CV NAMES (never deduce one from the language the CV is written in), one item each, quote = the words naming it; level mapped: native (maternelle), fluent (courant, bilingue, C1, C2), professional, intermediate (B1, B2, intermédiaire), basic (notions, A1, A2, débutant), unknown.
- Coursework lists are not skills: leave them out.

DATES
- start / end as YYYY-MM if the month is written, else YYYY. end = present if ongoing. Leave empty if not written. Never guess.

LANGUAGE
- Write headline and summaries in the CV's language. domains are always in English.

Answer by calling the CVProfile tool."""

PROFILE_USER = """CV TEXT:
{cv}

{hint}"""

MISSING_HINT = ("CHECK: a first reading of this CV missed entries. {details} Read the CV again line by line and include "
                "EVERY experience, project, degree, training, skill and language, each with its quote.")
MISSING_PERIODS = "The CV contains {expected} dated periods (like '2019 – 2021') but only {found} dated items were found."
MISSING_SECTIONS = "These sections of the CV gave nothing: {sections}."
