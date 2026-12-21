"""Sample data shared by tests and demo scripts: Nassim's request (annex, interview 1) once HR approved it."""
from app.posting.schema import Terms
from app.request_assistant.schema import JobRequest


def nassim_request() -> JobRequest:
    return JobRequest.model_validate({
        "title": "Chargé de clientèle (Account Manager)",
        "reason": "Deux nouveaux contrats remportés dans l'ouest du pays",
        "deadline": "Avant le début du prochain trimestre",
        "positions": [{"city": "Oran", "count": 2}, {"city": "Tlemcen", "count": 1}],
        "responsibilities": [
            {"id": "r1", "text": "Gérer les comptes clients des deux nouveaux contrats de l'ouest"},
            {"id": "r2", "text": "Développer le chiffre d'affaires de ces comptes"},
        ],
        "requirements": [
            {"id": "q1", "label": "Français et anglais courants", "category": "language", "level": "MUST_HAVE",
             "reason": "Les clients de l'ouest échangent dans les deux langues", "learn_time": None},
            {"id": "q2", "label": "Outils CRM", "category": "tool", "level": "TEACHABLE",
             "reason": "Notre CRM s'apprend rapidement sur le poste", "learn_time": "quelques semaines"},
            {"id": "q3", "label": "3 ans d'expérience en gestion de comptes", "category": "experience",
             "level": "NICE_TO_HAVE", "reason": "Le meilleur commercial de l'équipe avait 1 an d'expérience",
             "learn_time": None},
        ],
        "learnable_discussed": True,
    })


def nassim_terms() -> Terms:
    """Salary deliberately left empty: shows the placeholder + the 'missing' list."""
    return Terms(contract_type="CDI", work_mode="Sur site")


def dev_request() -> JobRequest:
    """A developer job: most sample CVs are developers, so screening has real competition."""
    return JobRequest.model_validate({
        "title": "Développeur web full-stack",
        "reason": "Refonte du portail client et nouvelle application interne",
        "deadline": "Dans deux mois",
        "positions": [{"city": "Alger", "count": 2}],
        "responsibilities": [
            {"id": "r1", "text": "Développer les écrans et les API du nouveau portail client"},
            {"id": "r2", "text": "Maintenir l'application interne existante"},
        ],
        "requirements": [
            {"id": "q1", "label": "Développement web avec React et Node.js", "category": "skill", "level": "MUST_HAVE",
             "reason": "Le portail est écrit en React avec une API Node.js", "learn_time": None},
            {"id": "q2", "label": "Bases de données SQL", "category": "skill", "level": "MUST_HAVE",
             "reason": "Toutes nos données clients sont dans PostgreSQL", "learn_time": None},
            {"id": "q3", "label": "Docker", "category": "tool", "level": "TEACHABLE",
             "reason": "Notre déploiement est simple et documenté", "learn_time": "deux semaines"},
            {"id": "q4", "label": "Anglais professionnel", "category": "language", "level": "NICE_TO_HAVE",
             "reason": "Une partie de la documentation technique est en anglais", "learn_time": None},
        ],
        "learnable_discussed": True,
    })
