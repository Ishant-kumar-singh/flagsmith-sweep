"""Core data model for Sweep."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Verdict(str, Enum):
    ON_EVERYWHERE = "ON_EVERYWHERE"
    OFF_EVERYWHERE = "OFF_EVERYWHERE"
    EXPERIMENT_WINNER = "EXPERIMENT_WINNER"
    UNSURE = "UNSURE"
    SKIPPED = "SKIPPED"


@dataclass
class Tag:
    id: int | None
    label: str
    is_permanent: bool = False
    color: str = ""


@dataclass
class MultivariateOption:
    key: str | None
    value: Any = None
    percentage: float = 0.0


@dataclass
class FeatureState:
    """One flag's state in one environment (the default / non-override state)."""

    feature_id: int
    feature_name: str
    environment_key: str
    enabled: bool
    value: Any = None
    type: str = "STANDARD"  # STANDARD | MULTIVARIATE
    has_multivariate: bool = False
    on_segment: bool = False  # this state is a segment override
    experiment: Any = None  # experiment ref if attached


@dataclass
class Flag:
    """A feature flag plus everything Sweep knows about it."""

    id: int
    name: str
    type: str = "STANDARD"
    created_date: str | None = None
    tags: list[Tag] = field(default_factory=list)
    multivariate_options: list[MultivariateOption] = field(default_factory=list)
    num_segment_overrides: int = 0
    num_identity_overrides: int = 0
    states: list[FeatureState] = field(default_factory=list)
    experiments: list[Any] = field(default_factory=list)

    # classification output
    verdict: Verdict = Verdict.UNSURE
    evidence: list[str] = field(default_factory=list)
    winner: Any = None

    @property
    def has_permanent_tag(self) -> bool:
        return any(t.is_permanent for t in self.tags)

    @property
    def is_multivariate(self) -> bool:
        return self.type == "MULTIVARIATE" or bool(self.multivariate_options)

    @property
    def everywhere_enabled(self) -> bool:
        return bool(self.states) and all(s.enabled for s in self.states)

    @property
    def everywhere_disabled(self) -> bool:
        return bool(self.states) and all(not s.enabled for s in self.states)


@dataclass
class Usage:
    """A single location where a flag is used in the repo."""

    path: str
    start_line: int
    end_line: int
    kind: str  # if_else | ternary | early_return | other
    flag_name: str
    language: str
    handled: bool = False
    note: str = ""
