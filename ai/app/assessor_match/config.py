"""Tunable numbers of the assessor matcher, read from the environment (defaults = what the team agreed)."""
import os
from dataclasses import dataclass, field
from datetime import time


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _i(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _hm(name: str, default: str) -> time:
    raw = os.getenv(name, default)
    try:
        h, m = raw.split(":")
        return time(int(h), int(m))
    except ValueError:
        h, m = default.split(":")
        return time(int(h), int(m))


@dataclass(frozen=True)
class Weights:
    """score = coverage * w_coverage + history * w_history + (1 - load) * w_load.
    An assessor without history gets w_history added to w_coverage."""
    coverage: float = field(default_factory=lambda: _f("MATCH_W_COVERAGE", 0.6))
    history: float = field(default_factory=lambda: _f("MATCH_W_HISTORY", 0.25))
    load: float = field(default_factory=lambda: _f("MATCH_W_LOAD", 0.15))
    # embedding similarity -> match 0..1 (multilingual-e5 puts unrelated texts around 0.75)
    sim_floor: float = field(default_factory=lambda: _f("MATCH_SIM_FLOOR", 0.80))
    sim_full: float = field(default_factory=lambda: _f("MATCH_SIM_FULL", 0.90))
    single_coverage: float = field(default_factory=lambda: _f("MATCH_SINGLE_COVERAGE", 0.8))  # else a pair
    max_panel: int = field(default_factory=lambda: _i("MATCH_MAX_PANEL", 3))
    min_gain: float = field(default_factory=lambda: _f("MATCH_MIN_GAIN", 0.05))  # coverage a panel member must add
    history_half_life_days: float = field(default_factory=lambda: _f("MATCH_HISTORY_HALF_LIFE_DAYS", 180))
    history_saturation: float = field(default_factory=lambda: _f("MATCH_HISTORY_SATURATION", 3.0))
    late_penalty: float = field(default_factory=lambda: _f("MATCH_LATE_PENALTY", 0.3))
    load_full_week: int = field(default_factory=lambda: _i("MATCH_LOAD_FULL_WEEK", 10))  # interviews = load 1.0


@dataclass(frozen=True)
class Rules:
    """Calendar rules for the slots proposed (Algeria)."""
    timezone: str = field(default_factory=lambda: os.getenv("MATCH_TIMEZONE", "Africa/Algiers"))
    day_start: time = field(default_factory=lambda: _hm("MATCH_DAY_START", "09:00"))
    day_end: time = field(default_factory=lambda: _hm("MATCH_DAY_END", "17:00"))
    lunch_start: time = field(default_factory=lambda: _hm("MATCH_LUNCH_START", "12:00"))
    lunch_end: time = field(default_factory=lambda: _hm("MATCH_LUNCH_END", "13:00"))
    step_minutes: int = field(default_factory=lambda: _i("MATCH_STEP_MINUTES", 15))
    buffer_minutes: int = field(default_factory=lambda: _i("MATCH_BUFFER_MINUTES", 15))
    max_per_day: int = field(default_factory=lambda: _i("MATCH_MAX_PER_DAY", 4))
    horizon_days: int = field(default_factory=lambda: _i("MATCH_HORIZON_DAYS", 10))      # working days
    min_notice_hours: int = field(default_factory=lambda: _i("MATCH_MIN_NOTICE_HOURS", 24))


DURATIONS = {"interview": 45, "test": 60, "role_play": 45}   # minutes, by backend interview type
