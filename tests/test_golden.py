"""Golden-file tests for the rewriter.

Each case is a directory under tests/golden/<name>/ holding input.<ext> and
output.<ext>. The CASE table maps the case name to (language, flag, verdict).
For cases marked `unsupported=True`, we assert the source is left untouched.
"""

import sys
from pathlib import Path

sys.path.insert(0, "sweep")

import pytest

from sweep.models import Verdict as V
from sweep.rewrite import apply_edits, rewrite_source

GOLDEN = Path(__file__).parent / "golden"

CASE = {
    "js_ifelse_off_negated": ("javascript", "legacy_banner", V.OFF_EVERYWHERE, False),
    "js_ternary_off": ("javascript", "dark_mode", V.OFF_EVERYWHERE, False),
    "js_early_return_off": ("javascript", "beta_feature", V.OFF_EVERYWHERE, False),
    "ts_ifelse_on": ("typescript", "show_new_checkout", V.ON_EVERYWHERE, False),
    "py_ifelse_on": ("python", "show_new_checkout", V.ON_EVERYWHERE, False),
    "py_ifelse_off_negated": ("python", "legacy_banner", V.OFF_EVERYWHERE, False),
    "js_nested_on": ("javascript", "x", V.ON_EVERYWHERE, False),
    "js_unsupported_compound": ("javascript", "x", V.ON_EVERYWHERE, True),
    "js_unsupported_elseif": ("javascript", "x", V.OFF_EVERYWHERE, True),
}


EXT = {"javascript": "js", "typescript": "tsx", "python": "py"}


def test_golden_rewrites():
    for name, (lang, flag, verdict, unsupported) in CASE.items():
        d = GOLDEN / name
        ext = EXT[lang]
        src = (d / f"input.{ext}").read_text()
        expected = (d / f"output.{ext}").read_text()
        res = rewrite_source(src, lang, flag, verdict)
        got = apply_edits(src, res.edits)
        if unsupported:
            assert res.transformed_count == 0, f"{name}: unsupported code should be untouched"
            assert res.needs_human, f"{name}: should be flagged needs-human"
            assert got == src, f"{name}: source must remain identical"
        else:
            assert res.transformed_count > 0, f"{name}: expected a transform"
            assert got == expected, f"{name}:\nGOT:\n{got}\nWANTED:\n{expected}"
