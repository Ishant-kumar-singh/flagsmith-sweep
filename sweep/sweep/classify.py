"""Flag classification.

Pure functions so they are unit-testable without a live instance. The rule
order is deliberate (see DECISIONS.md §2): safety first — anything we cannot
prove safe is UNSURE and never modified.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from .models import Flag, Tag, Verdict


@dataclass
class ClassifyConfig:
    min_age_days: int = 30
    archived: bool = False
    # Explicit winner overrides: flag name -> winning multivariate option key.
    explicit_winners: dict[str, str] = field(default_factory=dict)


def _iso_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def classify_flag(flag: Flag, cfg: ClassifyConfig) -> Flag:
    flag.evidence = []

    if flag.has_permanent_tag:
        flag.verdict = Verdict.SKIPPED
        flag.evidence.append("carries a permanent tag -> never touched")
        return flag

    # known experiment winner (explicit config or API-reported)
    winner = cfg.explicit_winners.get(flag.name)
    if winner is None and flag.experiments:
        for exp in flag.experiments:
            w = exp.get("winner") if isinstance(exp, dict) else getattr(exp, "winner", None)
            if w:
                winner = w
                break
    if winner is not None:
        flag.verdict = Verdict.EXPERIMENT_WINNER
        flag.winner = winner
        flag.evidence.append(f"known winner variant = {winner!r}")
        return flag

    # age gate
    created = _iso_date(flag.created_date)
    if created is not None and cfg.min_age_days:
        age = (date.today() - created).days
        if age < cfg.min_age_days:
            flag.verdict = Verdict.UNSURE
            flag.evidence.append(f"flag is {age}d old (< min_age_days={cfg.min_age_days})")
            return flag

    if flag.is_multivariate:
        flag.verdict = Verdict.UNSURE
        flag.evidence.append("multivariate flag without a known winner")
        return flag

    if flag.num_segment_overrides > 0:
        flag.verdict = Verdict.UNSURE
        flag.evidence.append(f"{flag.num_segment_overrides} segment override(s)")
        return flag

    if flag.num_identity_overrides > 0:
        flag.verdict = Verdict.UNSURE
        flag.evidence.append(f"{flag.num_identity_overrides} identity override(s)")
        return flag

    if any(s.on_segment for s in flag.states):
        flag.verdict = Verdict.UNSURE
        flag.evidence.append("a feature state is itself a segment override")
        return flag

    if any(s.has_multivariate for s in flag.states):
        flag.verdict = Verdict.UNSURE
        flag.evidence.append("multivariate values present in feature state")
        return flag

    if not flag.states:
        flag.verdict = Verdict.UNSURE
        flag.evidence.append("no environment state observed")
        return flag

    if flag.everywhere_enabled:
        flag.verdict = Verdict.ON_EVERYWHERE
        flag.evidence.append("enabled in every environment; no overrides/multivariate")
        return flag

    if flag.everywhere_disabled:
        flag.verdict = Verdict.OFF_EVERYWHERE
        flag.evidence.append("disabled in every environment; no overrides/multivariate")
        return flag

    flag.verdict = Verdict.UNSURE
    flag.evidence.append("mixed enabled/disabled across environments")
    return flag
