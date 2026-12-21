"""Fixed data the AI may use but never invent: the posting channels and the company paragraph.

To add a channel: append a Channel here. The LLM can only rank and caption channels from this list.
"""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    type: str           # one of the spec's 4 kinds: internal | job_board | professional_network | recruitment_firm
    best_for: str       # when this channel fits (read by the LLM to rank)
    caption_style: str  # how to write for it (read by the LLM to caption)
    max_chars: int      # caption length limit, checked by code

    def to_dict(self) -> dict:
        return asdict(self)


CHANNELS: list[Channel] = [
    Channel(
        id="internal",
        name="Doxa internal posting (intranet)",
        type="internal",
        best_for="Profiles that may already exist inside Doxa; internal mobility; teachable skills; fast and free.",
        caption_style="Short intranet note to employees: the opportunity, the team, the location, how to apply internally. Warm, no hype.",
        max_chars=600,
    ),
    Channel(
        id="emploitic",
        name="Emploitic (job board)",
        type="job_board",
        best_for="Most qualified roles in Algeria; reaches active job seekers; good volume for several positions.",
        caption_style="Formal, structured job-board text: title, location, 3-4 key missions, key requirements, terms. No emojis.",
        max_chars=1200,
    ),
    Channel(
        id="ouedkniss",
        name="Ouedkniss Emploi (classifieds)",
        type="job_board",
        best_for="Junior or mid-level roles, local hiring in a specific city, high volume, quick reach.",
        caption_style="Very short and practical: title, city, 2-3 requirements, how to apply. Plain words.",
        max_chars=500,
    ),
    Channel(
        id="linkedin",
        name="LinkedIn (professional network)",
        type="professional_network",
        best_for="Experienced, white-collar or tech profiles; passive candidates; employer branding.",
        caption_style="Engaging post: a one-line hook, why the role matters, 3 bullet highlights, the 'we will train you' angle if any, call to action, 3-5 hashtags.",
        max_chars=1300,
    ),
    Channel(
        id="recruitment_firm",
        name="Specialized recruitment firm",
        type="recruitment_firm",
        best_for="Rare, senior or hard-to-find profiles; urgent critical roles; when other channels are unlikely to work. Costs money.",
        caption_style="A brief for the firm, not a public ad: context of the hire, must-have vs trainable criteria, number of positions, deadline, what a good shortlist looks like.",
        max_chars=1500,
    ),
]

CHANNELS_BY_ID = {c.id: c for c in CHANNELS}

# The AI copies this as-is: we know nothing else about Doxa, so nothing else may be claimed.
COMPANY_BLURB = {
    "fr": "Doxa est une entreprise algérienne en croissance. Nous recrutons pour renforcer nos équipes.",
    "en": "Doxa is a growing Algerian company. We are hiring to strengthen our teams.",
}
