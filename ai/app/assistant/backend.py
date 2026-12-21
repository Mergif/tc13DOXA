"""Where the agent reads and writes recruiting data.

BackendPort is the contract; MockBackend keeps everything in memory, seeded with real CV ids from our pool
and fictional evaluators (one on leave, one already busy: the demo conflicts). When the backend team's API
exists, an HttpBackend implementing the same methods replaces it, without touching the agent.
"""
import threading
import uuid
from dataclasses import replace
from datetime import date, datetime, time
from typing import Optional, Protocol

from .models import Evaluation, Evaluator, Interview, Job, PlannedInterview
from .scheduler import next_working_day, working_days


class BackendPort(Protocol):
    def list_jobs(self) -> list[Job]: ...
    def get_job(self, job_id: str) -> Optional[Job]: ...
    def list_evaluators(self) -> list[Evaluator]: ...
    def list_interviews(self, job_id: Optional[str] = None) -> list[Interview]: ...
    def create_interviews(self, planned: list[PlannedInterview]) -> list[Interview]: ...
    def move_interviews(self, planned: list[PlannedInterview]) -> list[Interview]: ...
    def add_unavailability(self, evaluator_id: str, start: datetime, end: datetime, reason: str) -> None: ...
    def candidate_names(self, cv_ids: list[str]) -> dict[str, str]: ...
    def resume_summary(self, cv_id: str) -> Optional[dict]: ...
    def cv_items(self, cv_ids: list[str]) -> dict[str, list[dict]]: ...
    def list_evaluations(self, job_id: str, cv_id: Optional[str] = None) -> list[Evaluation]: ...
    def add_evaluations(self, evaluations: list[Evaluation]) -> None: ...


class MockBackend:
    def __init__(self, jobs: list[Job], evaluators: list[Evaluator], interviews: Optional[list[Interview]] = None,
                 names: Optional[dict] = None, profiles: Optional[dict] = None, items: Optional[dict] = None,
                 use_db: bool = False):
        self.jobs = {j.id: j for j in jobs}
        self.evaluators = {e.id: e for e in evaluators}
        self.interviews = {iv.id: iv for iv in interviews or []}
        self.names = dict(names or {})
        self.profiles = dict(profiles or {})
        self.items = dict(items or {})   # cv_id -> [{item_id, text, quote}] (tests); else read from the DB
        self.use_db = use_db              # read candidate names / CV summaries from our `ai` schema
        self.evaluations: list[Evaluation] = []
        self._lock = threading.Lock()

    # ---- reads ----
    def list_jobs(self):
        return list(self.jobs.values())

    def get_job(self, job_id):
        return self.jobs.get(job_id)

    def list_evaluators(self):
        return list(self.evaluators.values())

    def list_interviews(self, job_id=None):
        return sorted((iv for iv in self.interviews.values() if job_id is None or iv.job_id == job_id),
                      key=lambda iv: (iv.start, iv.cv_id))

    def candidate_names(self, cv_ids):
        missing = [c for c in cv_ids if c not in self.names]
        if missing and self.use_db:
            try:
                from app.cv.store import profiles_info
                from app.db import session
                with session() as s:
                    for cv_id, info in profiles_info(s, missing).items():
                        self.names[cv_id] = info.get("name") or cv_id
            except Exception:  # no DB: ids are enough
                pass
        return {c: self.names.get(c, c) for c in cv_ids}

    def resume_summary(self, cv_id):
        if cv_id in self.profiles:
            return self.profiles[cv_id]
        if not self.use_db:
            return None
        try:
            from app.db import CVProfileRow, session
            with session() as s:
                row = s.get(CVProfileRow, cv_id)
                if row is None:
                    return None
                p = row.profile or {}
                return {
                    "headline": p.get("headline", ""),
                    "domains": p.get("domains", [])[:3],
                    "skills": [sk.get("name", "") for sk in p.get("skills", [])][:15],
                    "languages": [f"{l.get('language', '')} {l.get('level', '')}".strip() for l in p.get("languages", [])],
                    "last_roles": [f"{x.get('title', '')} - {x.get('organization', '')}".strip(" -")
                                   for x in p.get("experiences", [])][:3],
                    "experience_months": row.experience_months or {},
                }
        except Exception:
            return None

    def cv_items(self, cv_ids):
        """The CV items (one per experience, skill, degree...) the questions can refer to."""
        out = {c: self.items[c] for c in cv_ids if c in self.items}
        missing = [c for c in cv_ids if c not in out]
        if missing and self.use_db:
            try:
                from sqlalchemy import select

                from app.db import CVChunk, session
                with session() as s:
                    rows = s.execute(select(CVChunk.cv_id, CVChunk.item_id, CVChunk.text, CVChunk.quote)
                                     .where(CVChunk.cv_id.in_(missing)).order_by(CVChunk.cv_id, CVChunk.id))
                    for r in rows:
                        out.setdefault(r.cv_id, []).append({"item_id": r.item_id, "text": r.text, "quote": r.quote})
            except Exception:
                pass
        return out

    def list_evaluations(self, job_id, cv_id=None):
        return [e for e in self.evaluations if e.job_id == job_id and (cv_id is None or e.cv_id == cv_id)]

    def add_evaluations(self, evaluations):
        with self._lock:
            self.evaluations.extend(evaluations)

    # ---- writes (only reached after a human confirmed) ----
    def create_interviews(self, planned):
        out = []
        with self._lock:
            for p in planned:
                if p.start is None:
                    continue
                iv = Interview(f"IV-{uuid.uuid4().hex[:8]}", p.job_id, p.cv_id, p.type_id, p.type_name,
                               p.start, p.end, list(p.evaluator_ids), list(p.requirement_ids))
                self.interviews[iv.id] = iv
                out.append(iv)
        return out

    def move_interviews(self, planned):
        out = []
        with self._lock:
            for p in planned:
                old = self.interviews.get(p.replaces or "")
                if old is None or p.start is None:
                    continue
                new = replace(old, start=p.start, end=p.end, evaluator_ids=list(p.evaluator_ids))
                self.interviews[old.id] = new
                out.append(new)
        return out

    def add_unavailability(self, evaluator_id, start, end, reason):
        with self._lock:
            ev = self.evaluators.get(evaluator_id)
            if ev:
                ev.unavailable.append((start, end, reason))


# ---------------- demo seed ----------------

def _at(day: date, hour: int, minutes: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minutes))


def seed(today: Optional[date] = None, use_db: bool = True) -> MockBackend:
    """Two jobs (real CV ids from the pool), five fictional evaluators, two planned conflicts:
    Karim (the only one covering React+SQL+Docker) is on leave on the first working day,
    Amina is in a meeting that morning."""
    from scripts.samples import dev_request, nassim_request

    d1, d2 = working_days(next_working_day(today or date.today()), 2)
    evaluators = [
        Evaluator("EV-1", "Karim Haddad", ["React", "Node.js", "JavaScript", "SQL", "Docker"],
                  [(_at(d1, 0), _at(d1, 23, 59), "en congé")]),
        Evaluator("EV-2", "Amina Belkacem", ["React", "Node.js", "SQL", "PostgreSQL"],
                  [(_at(d1, 9), _at(d1, 11), "réunion comité projet")]),
        Evaluator("EV-3", "Sofiane Meziane", ["Docker", "Kubernetes", "DevOps", "SQL"]),
        Evaluator("EV-4", "Lina Rahmani", ["Anglais", "Français", "Communication"]),
        Evaluator("EV-5", "Nadia Cherif", ["Anglais", "Français", "CRM", "Gestion de comptes"]),
    ]
    jobs = [
        Job("JOB-DEV-01", dev_request(), ["CV-0322", "CV-0143", "CV-0274", "CV-0179"]),
        Job("JOB-AM-01", nassim_request(), ["CV-0198", "CV-0394", "CV-0017"]),
    ]
    backend = MockBackend(jobs, evaluators, use_db=use_db)
    backend.add_evaluations(_seed_evaluations())
    return backend


# Interview results of the dev job, written so that the top candidate splits the deciders:
# excellent on the must-haves, weak on Docker (teachable) and spoken English (nice to have).
_EVALS = {
    "CV-0322": {"q1": (4, "EV-2", "A expliqué en détail l'architecture React/Node de son projet, très solide"),
                "q2": (3, "EV-3", "Requêtes avec jointures correctes, index compris"),
                "q3": (2, "EV-3", "N'a jamais déployé avec Docker, mais a vite compris image vs conteneur"),
                "q4": (2, "EV-4", "Lit la documentation sans problème, oral hésitant")},
    "CV-0143": {"q1": (3, "EV-2", "Bonne maîtrise de React, Node.js plus superficiel"),
                "q2": (3, "EV-3", "Modélisation correcte"),
                "q3": (3, "EV-3", "A utilisé docker-compose en stage"),
                "q4": (3, "EV-4", "À l'aise à l'oral comme à l'écrit")},
    "CV-0274": {"q1": (3, "EV-2", "Projet Next.js/Node complet"),
                "q2": (2, "EV-3", "Difficultés sur les jointures"),
                "q3": (1, "EV-3", "Ne connaît pas Docker"),
                "q4": (3, "EV-4", "Bon niveau d'anglais")},
}


def _seed_evaluations() -> list[Evaluation]:
    return [Evaluation(f"EVAL-{cv[-4:]}-{q}", "JOB-DEV-01", cv, ev, q, score, comment)
            for cv, scores in _EVALS.items() for q, (score, ev, comment) in scores.items()]


_backend: Optional[MockBackend] = None


def get_backend() -> BackendPort:
    """The service's backend (one seeded MockBackend per process for now)."""
    global _backend
    if _backend is None:
        _backend = seed()
    return _backend


def reset_backend(backend: Optional[MockBackend] = None) -> None:
    global _backend
    _backend = backend

