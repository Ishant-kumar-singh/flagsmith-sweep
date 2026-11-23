"""Scanner: load flags from Flagsmith, classify, and locate usages."""

from __future__ import annotations

from dataclasses import dataclass, field

from .api import FlagsmithAPIError, FlagsmithClient
from .classify import ClassifyConfig, classify_flag
from .models import FeatureState, Flag, Tag, Verdict
from .repo import find_all_usages
from .rewrite import _CALLS


@dataclass
class ScanConfig:
    project_id: int | None = None
    repo_root: str = "."
    min_age_days: int = 30
    bool_calls: dict[str, set[str]] | None = None
    explicit_winners: dict[str, str] = field(default_factory=dict)

    def classify(self) -> ClassifyConfig:
        return ClassifyConfig(min_age_days=self.min_age_days, explicit_winners=self.explicit_winners)


@dataclass
class ScanReport:
    flags: list[Flag] = field(default_factory=list)
    usages: dict[str, list] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def load_flags(client: FlagsmithClient, project_id: int, cfg: ScanConfig) -> list[Flag]:
    flags_by_id: dict[int, Flag] = {}
    envs = client.list_environments(project_id)

    # segment-overridden feature ids (verified via /segments/{id}/associated-features/)
    segment_override_features: set[int] = set()
    for seg in client.list_segments(project_id):
        try:
            assoc = client.get(f"projects/{project_id}/segments/{seg['id']}/associated-features/")
            for item in client._results(assoc):
                fid = item.get("feature")
                if fid is not None:
                    segment_override_features.add(fid)
        except FlagsmithAPIError:
            pass

    # per-environment states (feature_states from the environment document)
    for env in envs:
        env_key = env.get("api_key") or env.get("key")
        if not env_key:
            continue
        try:
            doc = client.environment_document(env_key)
        except FlagsmithAPIError:
            continue
        for state in doc.get("feature_states") or []:
            feat = state.get("feature") or {}
            fid = feat.get("id")
            if fid is None:
                continue
            flag = flags_by_id.get(fid)
            if flag is None:
                flag = Flag(id=fid, name=feat.get("name", ""))
                flags_by_id[fid] = flag
            flag.states.append(
                FeatureState(
                    feature_id=fid,
                    feature_name=feat.get("name", ""),
                    environment_key=env_key,
                    enabled=_as_bool(state.get("enabled")),
                    value=state.get("feature_state_value"),
                    type=feat.get("type", "STANDARD"),
                    has_multivariate=bool(state.get("multivariate_feature_state_values")),
                    on_segment=bool(state.get("feature_segment")),
                    experiment=state.get("experiment"),
                )
            )
        # identity overrides (verified via the environment document)
        for ident in doc.get("identity_overrides") or []:
            for feat_state in ident.get("identity_features") or []:
                fid = (feat_state.get("feature") or {}).get("id")
                if fid is not None:
                    flag = flags_by_id.setdefault(fid, Flag(id=fid, name=""))
                    flag.num_identity_overrides += 1

    # enrich each flag from its detail record (ListFeature)
    tags_by_id = {}
    for t in client.list_tags(project_id):
        tags_by_id[t.get("id")] = Tag(
            id=t.get("id"), label=t.get("label", ""), is_permanent=_as_bool(t.get("is_permanent"))
        )
    for fid, flag in flags_by_id.items():
        try:
            d = client.get_feature(project_id, fid)
        except FlagsmithAPIError:
            continue
        flag.name = d.get("name", flag.name)
        flag.type = d.get("type", flag.type)
        flag.created_date = d.get("created_date") or d.get("created_at")
        flag.tags = [tags_by_id[t] for t in (d.get("tags") or []) if t in tags_by_id]
        if flag.num_identity_overrides == 0:
            flag.num_identity_overrides = int(d.get("num_identity_overrides") or 0)
        if fid in segment_override_features:
            flag.num_segment_overrides = max(flag.num_segment_overrides, 1)
        if flag.num_segment_overrides == 0:
            flag.num_segment_overrides = int(d.get("num_segment_overrides") or 0)
        # experiments referencing this feature
        flag.experiments = list(d.get("experiments") or [])

    # experiments per environment (fallback enrichment)
    for env in envs:
        env_key = env.get("api_key") or env.get("key")
        if not env_key:
            continue
        try:
            exps = client.list_experiments(env_key)
        except FlagsmithAPIError:
            continue
        for exp in exps:
            fid = (exp.get("feature") or {}).get("id")
            if fid in flags_by_id:
                flags_by_id[fid].experiments.append(exp)

    flags = list(flags_by_id.values())
    for flag in flags:
        classify_flag(flag, cfg.classify())
    flags.sort(key=lambda f: f.name)
    return flags


def scan_project(client: FlagsmithClient, project_id: int | None, cfg: ScanConfig) -> ScanReport:
    if project_id is None:
        projects = client.list_projects()
        if not projects:
            return ScanReport(errors=["no projects found"])
        project_id = projects[0]["id"]

    flags = load_flags(client, project_id, cfg)
    bool_calls = cfg.bool_calls or {lang: names["bool"] for lang, names in _CALLS.items()}
    flags_to_find = [f.name for f in flags if f.verdict in (Verdict.ON_EVERYWHERE, Verdict.OFF_EVERYWHERE, Verdict.EXPERIMENT_WINNER)]

    # default call set for the languages in the repo
    default_bool = set()
    for names in bool_calls.values():
        default_bool |= names

    usages = find_all_usages(cfg.repo_root, flags_to_find, default_bool)
    return ScanReport(flags=flags, usages=usages)
