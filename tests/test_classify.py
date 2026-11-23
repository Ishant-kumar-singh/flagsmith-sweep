import sys

sys.path.insert(0, "sweep")

from datetime import date, timedelta

from sweep.classify import ClassifyConfig, classify_flag
from sweep.models import FeatureState, Flag, Tag, Verdict
from sweep.scan import ScanConfig, load_flags


def make_flag(
    name="f",
    ftype="STANDARD",
    enabled=None,  # None -> no states
    permanent=False,
    seg=0,
    identity=0,
    mv_options=False,
    old=True,
    experiments=None,
):
    states = []
    if enabled is not None:
        states.append(FeatureState(feature_id=1, feature_name=name, environment_key="dev", enabled=enabled))
    created = (date.today() - timedelta(days=120)).isoformat() if old else date.today().isoformat()
    tags = [Tag(id=1, label="permanent", is_permanent=True)] if permanent else []
    return Flag(
        id=1, name=name, type=ftype, created_date=created, tags=tags,
        num_segment_overrides=seg, num_identity_overrides=identity,
        multivariate_options=[{"key": "a"}] if mv_options else [],
        states=states, experiments=experiments or [],
    )


CONF = ClassifyConfig(min_age_days=30)


def test_on_everywhere():
    assert classify_flag(make_flag(enabled=True), CONF).verdict is Verdict.ON_EVERYWHERE


def test_off_everywhere():
    assert classify_flag(make_flag(enabled=False), CONF).verdict is Verdict.OFF_EVERYWHERE


def test_permanent_tag_skipped():
    assert classify_flag(make_flag(enabled=True, permanent=True), CONF).verdict is Verdict.SKIPPED


def test_multivariate_no_winner_unsure():
    assert classify_flag(make_flag(ftype="MULTIVARIATE", enabled=True, mv_options=True), CONF).verdict is Verdict.UNSURE


def test_experiment_winner_explicit():
    assert classify_flag(make_flag(ftype="MULTIVARIATE", enabled=True, mv_options=True), ClassifyConfig(explicit_winners={"f": "new"})).verdict is Verdict.EXPERIMENT_WINNER


def test_segment_override_unsure():
    assert classify_flag(make_flag(enabled=True, seg=2), CONF).verdict is Verdict.UNSURE


def test_identity_override_unsure():
    assert classify_flag(make_flag(enabled=True, identity=1), CONF).verdict is Verdict.UNSURE


def test_mixed_unsure():
    f = make_flag()
    f.states = [FeatureState(1, "f", "dev", True), FeatureState(1, "f", "prod", False)]
    assert classify_flag(f, CONF).verdict is Verdict.UNSURE


def test_age_gate_unsure():
    assert classify_flag(make_flag(enabled=True, old=False), CONF).verdict is Verdict.UNSURE


def test_no_states_unsure():
    assert classify_flag(make_flag(), CONF).verdict is Verdict.UNSURE


# ---- scan wiring with a fake client ----
class FakeClient:
    def __init__(self):
        self.docs = {
            "dev": {"feature_states": [
                {"feature": {"id": 1, "name": "show_new_checkout", "type": "STANDARD"},
                 "enabled": True, "feature_state_value": None,
                 "multivariate_feature_state_values": [], "feature_segment": None, "experiment": None},
            ]},
            "prod": {"feature_states": [
                {"feature": {"id": 1, "name": "show_new_checkout", "type": "STANDARD"},
                 "enabled": True, "feature_state_value": None,
                 "multivariate_feature_state_values": [], "feature_segment": None, "experiment": None},
            ]},
        }

    def list_environments(self, pid):
        return [{"api_key": "dev", "name": "Development"}, {"api_key": "prod", "name": "Production"}]

    def environment_document(self, key):
        return self.docs[key]

    def get_feature(self, pid, fid):
        return {
            "id": fid, "name": "show_new_checkout", "type": "STANDARD",
            "created_date": (date.today() - timedelta(days=200)).isoformat(),
            "tags": [], "num_segment_overrides": 0, "num_identity_overrides": 0,
            "multivariate_options": [],
        }

    def list_experiments(self, key):
        return []

    def list_segments(self, pid):
        return []

    def list_tags(self, pid):
        return []


def test_load_flags_parses_document():
    flags = load_flags(FakeClient(), 1, ScanConfig(project_id=1))
    assert len(flags) == 1
    assert flags[0].name == "show_new_checkout"
    assert flags[0].verdict is Verdict.ON_EVERYWHERE
