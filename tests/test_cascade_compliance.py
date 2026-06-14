"""
tests/test_cascade_compliance.py — cascade resolver, compliance gate, and
CSV<->JSON migration round-trip.

Run: python -m pytest tests/ -v
"""

import csv
from pathlib import Path

import pytest

from migrate_csv_to_json import export_flat_csv, migrate
from pipeline.cascade import resolve_cascade
from pipeline.compliance import ComplianceError, assert_keyframe_required, check_compliance
from pipeline.schema import MainPrompt, PlanPrompt, Project, Sequence

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "prompts" / "hijra_prompts.csv"


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Project:
    out = tmp_path_factory.mktemp("migrate") / "hijra_project.json"
    return migrate(str(CSV_PATH), str(out))


# ─── Cascade resolver ────────────────────────────────────────────────────────

def test_resolve_cascade_contains_main_respect_rules(project: Project):
    main = project.main_prompt
    for seq, plan in project.all_plans():
        resolved = resolve_cascade(plan, seq, main)
        assert main.respect_rules in resolved


def test_resolve_cascade_empty_sequence_is_noop():
    main = MainPrompt(visual_style="STYLE", color_palette="", negative_essentials="",
                       respect_rules="RULES", global_directives="")
    seq = Sequence(id="S001", plans=[])
    plan = PlanPrompt(id="001", plan_prompt="PLAN TEXT")
    resolved = resolve_cascade(plan, seq, main)
    assert "STYLE" in resolved
    assert "RULES" in resolved
    assert "PLAN TEXT" in resolved


# ─── Compliance gate ─────────────────────────────────────────────────────────

def test_check_compliance_flags_face_violation():
    result = check_compliance("Abu Bakr's face is shown in close-up", respect_lock=True)
    assert not result.ok
    assert result.violations


def test_check_compliance_passes_symbolic_depiction():
    result = check_compliance(
        "Abu Bakr seen from behind, his hands resting on the rock", respect_lock=True
    )
    assert result.ok
    assert result.violations == []


def test_check_compliance_skipped_when_not_locked():
    result = check_compliance("Abu Bakr's face is shown in close-up", respect_lock=False)
    assert result.ok


def test_assert_keyframe_required_raises_without_keyframe():
    with pytest.raises(ComplianceError):
        assert_keyframe_required(respect_lock=True, keyframe_url_or_path=None)


def test_assert_keyframe_required_ok_with_keyframe():
    assert_keyframe_required(respect_lock=True, keyframe_url_or_path="keyframes/001.png")
    assert_keyframe_required(respect_lock=False, keyframe_url_or_path=None)


# ─── CSV <-> JSON migration round-trip ──────────────────────────────────────

def test_export_flat_csv_round_trip(tmp_path, project: Project):
    out_csv = tmp_path / "exported.csv"
    n = export_flat_csv(project, str(out_csv))

    with open(CSV_PATH, encoding="utf-8") as f:
        src_rows = list(csv.DictReader(f))
    with open(out_csv, encoding="utf-8") as f:
        out_rows = list(csv.DictReader(f))

    assert n == len(src_rows) == 70
    assert [r["id"] for r in out_rows] == [r["id"] for r in src_rows]
