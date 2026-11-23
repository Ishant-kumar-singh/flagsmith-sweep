"""Rewriter unit tests (used as the Phase-1 vertical slice proof)."""

import sys

sys.path.insert(0, "sweep")

from sweep.models import Verdict as V
from sweep.rewrite import rewrite_source


def once(src, lang, flag, verdict):
    r = rewrite_source(src, lang, flag, verdict)
    return (r.edits[0].apply(src) if r.edits else src), r


def test_if_else_on_keeps_then():
    out, r = once(
        'function f(){ if (flagsmith.hasFeature("x")) { a(); } else { b(); } }',
        "javascript", "x", V.ON_EVERYWHERE,
    )
    assert "a()" in out and "b()" not in out


def test_if_else_off_keeps_else():
    out, r = once(
        'function f(){ if (flagsmith.hasFeature("x")) { a(); } else { b(); } }',
        "javascript", "x", V.OFF_EVERYWHERE,
    )
    assert "b()" in out and "a()" not in out


def test_negated_if_else_on_keeps_else():
    out, _ = once(
        'function f(){ if (!flagsmith.hasFeature("x")) { a(); } else { b(); } }',
        "javascript", "x", V.ON_EVERYWHERE,
    )
    assert "b()" in out and "a()" not in out


def test_ternary_on_keeps_consequence():
    out, _ = once('const y = flagsmith.hasFeature("x") ? 1 : 2;', "javascript", "x", V.ON_EVERYWHERE)
    assert out == "const y = 1;"


def test_ternary_off_keeps_alternative():
    out, _ = once('const y = flagsmith.hasFeature("x") ? 1 : 2;', "javascript", "x", V.OFF_EVERYWHERE)
    assert out == "const y = 2;"


def test_early_return_guard_off_becomes_return():
    out, _ = once('function f(){ if (!flagsmith.hasFeature("x")) return; doWork(); }', "javascript", "x", V.OFF_EVERYWHERE)
    assert out.startswith("function f(){ return;") and "doWork()" in out


def test_python_if_else_on():
    src = 'if flags.is_feature_enabled("x"):\n    a()\nelse:\n    b()\n'
    out, _ = once(src, "python", "x", V.ON_EVERYWHERE)
    assert "a()" in out and "b()" not in out


def test_python_if_else_off():
    src = 'if flags.is_feature_enabled("x"):\n    a()\nelse:\n    b()\n'
    out, _ = once(src, "python", "x", V.OFF_EVERYWHERE)
    assert "b()" in out and "a()" not in out


def test_python_negated():
    src = 'if not flags.is_feature_enabled("x"):\n    a()\nelse:\n    b()\n'
    out, _ = once(src, "python", "x", V.ON_EVERYWHERE)
    assert "b()" in out and "a()" not in out


def test_unsupported_elseif_is_needs_human():
    src = 'function f(){ if (flagsmith.hasFeature("x")) { a(); } else if (y) { b(); } }'
    _, r = once(src, "javascript", "x", V.OFF_EVERYWHERE)
    assert r.needs_human and not r.edits
