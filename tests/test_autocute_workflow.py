from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("autocute_workflow_under_test", ROOT / "scripts" / "autocute_workflow.py")
assert SPEC and SPEC.loader
workflow = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = workflow
SPEC.loader.exec_module(workflow)


def _state(tmp_path: Path):
    source = tmp_path / "source"
    work = tmp_path / "work"
    report = tmp_path / "report"
    source.mkdir()
    (source / "input.mp4").write_bytes(b"video bytes v1")
    inventory = workflow.source_inventory(source)
    state = workflow._new_state(
        "test_job", inventory, work.resolve(), report.resolve(), 3, 15, 7,
        "omnivoice", "L1", "AUTO_TEST", None,
    )
    return source, work, report, state


def test_source_inventory_fingerprint_changes_when_input_changes(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    clip = source / "one.mp4"
    clip.write_bytes(b"original")
    before = workflow.source_inventory(source)
    assert before["file_count"] == 1
    assert workflow.source_inventory(source)["fingerprint"] == before["fingerprint"]

    clip.write_bytes(b"modified")
    after = workflow.source_inventory(source)
    assert after["fingerprint"] != before["fingerprint"]


def test_default_pair_prefix_matches_voice_qa_constraints():
    prefix = workflow.default_pair_prefix("input_ab12_3s15s")
    assert prefix == "AUTO_INPUT_AB12_3S15S"
    assert len(prefix) <= 64
    assert workflow.re.fullmatch(r"[A-Z0-9_]+", prefix)


def test_checkpoint_is_atomic_and_bound_to_its_work_and_source(tmp_path):
    source, work, report, state = _state(tmp_path)
    work.mkdir()
    workflow.atomic_json(work / workflow.STATE_NAME, state)
    loaded = workflow._load_state(work)
    assert loaded["source"]["fingerprint"] == state["source"]["fingerprint"]

    loaded["work"] = str(tmp_path / "other-work")
    workflow.atomic_json(work / workflow.STATE_NAME, loaded)
    with pytest.raises(workflow.WorkflowError, match="work คนละตำแหน่ง"):
        workflow._load_state(work)

    loaded["work"] = str(work.resolve())
    workflow.atomic_json(work / workflow.STATE_NAME, loaded)
    (source / "input.mp4").write_bytes(b"changed after checkpoint")
    with pytest.raises(workflow.WorkflowError, match="ต้นฉบับเปลี่ยน"):
        workflow._validate_saved_sources(loaded)


def test_malformed_checkpoint_shape_returns_actionable_workflow_error(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / workflow.STATE_NAME).write_text("[]", encoding="utf-8")

    with pytest.raises(workflow.WorkflowError, match="JSON object"):
        workflow._load_state(work)


def test_prepare_command_updates_the_picture_checkpoint_stage(tmp_path, monkeypatch):
    _, work, _, state = _state(tmp_path)
    work.mkdir()

    class FakeProcess:
        pid = 42001

        @staticmethod
        def wait():
            return 0

        @staticmethod
        def poll():
            return 0

    def fake_popen(command, cwd, stdout, stderr, **options):
        stdout.write(b"prepare complete\n")
        return FakeProcess()

    monkeypatch.setattr(workflow.subprocess, "Popen", fake_popen)
    workflow._stage_call(state, "prepare", ["--work", str(work)])

    assert state["stages"]["picture"]["status"] == "complete"
    assert "prepare" not in state["stages"]
    assert state["current_stage"] == "picture"
    assert state["attempts"][0]["status"] == "complete"


def test_failed_voice_pair_gets_a_fresh_attempt_id(tmp_path):
    _, work, report, state = _state(tmp_path)
    (report / "pairs").mkdir(parents=True)
    old_pair = "AUTO_TEST-001-L1"
    (report / "pairs" / f"{old_pair}__binding.json").write_text(
        json.dumps({"pair_id": old_pair, "pair_verdict": "FAIL"}), encoding="utf-8"
    )

    assert workflow._attempt_for_clip(state, 1) == "L2"


def test_non_numeric_retake_attempt_uses_url_safe_separator(tmp_path):
    _, work, report, state = _state(tmp_path)
    state["settings"]["attempt"] = "FIRST"
    (report / "pairs").mkdir(parents=True)
    old_pair = "AUTO_TEST-001-FIRST"
    (report / "pairs" / f"{old_pair}__binding.json").write_text(
        json.dumps({"pair_id": old_pair, "pair_verdict": "FAIL"}), encoding="utf-8"
    )

    assert workflow._attempt_for_clip(state, 1) == "FIRST_R1"


def test_cover_art_exact_hash_reuse_from_another_run_is_rejected(tmp_path):
    parent = tmp_path / "runs"
    previous = parent / "autocute_previous"
    current = parent / "autocute_current"
    for run in (previous, current):
        (run / "generated_art").mkdir(parents=True)
        (run / "plan_3s.json").write_text("{}", encoding="utf-8")
    (previous / "generated_art" / "clip_001.png").write_bytes(b"cover art")
    (current / "generated_art" / "clip_001.png").write_bytes(b"cover art")

    reused = workflow._cross_run_cover_reuse(current, [1])
    assert reused == ["clip_001: PNG hash matches another run (autocute_previous/clip_001.png)"]


def test_resume_refuses_to_run_while_checkpointed_child_is_alive(tmp_path, monkeypatch):
    _, work, _, state = _state(tmp_path)
    work.mkdir()
    state["status"] = "running"
    state["current_stage"] = "picture"
    state["attempts"].append({"stage": "prepare", "status": "running", "pid": 42001})
    monkeypatch.setattr(workflow, "_pid_is_running", lambda pid: True)

    with pytest.raises(workflow.WorkflowError, match="ยังมี subprocess ขั้น picture ทำงานอยู่"):
        workflow._resume_locked(state)


def test_existing_run_rejects_a_different_report_path(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "input.mp4").write_bytes(b"video bytes")
    work = tmp_path / "work"
    report = tmp_path / "report"
    other_report = tmp_path / "other-report"
    monkeypatch.setattr(workflow, "preflight", lambda *args, **kwargs: {"status": "PASS"})
    monkeypatch.setattr(workflow, "_resume_locked", lambda state: {"status": "test-stopped"})

    first = workflow.parser().parse_args(
        ["start", "--input", str(source), "--work", str(work), "--report", str(report)]
    )
    assert workflow.start(first)["status"] == "test-stopped"

    second = workflow.parser().parse_args(
        ["start", "--input", str(source), "--work", str(work), "--report", str(other_report)]
    )
    with pytest.raises(workflow.WorkflowError, match="work/report ไม่ตรง checkpoint"):
        workflow.start(second)


def test_start_preflight_block_writes_report_without_partial_work(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "input.mp4").write_bytes(b"video bytes")
    work = tmp_path / "work"
    report = tmp_path / "report"

    def blocked(*args, **kwargs):
        raise workflow.WorkflowError("Python environment ขาด package: playwright")

    monkeypatch.setattr(workflow, "preflight", blocked)
    args = workflow.parser().parse_args(
        ["start", "--input", str(source), "--work", str(work), "--report", str(report)]
    )
    result = workflow.start(args)

    assert result["status"] == "blocked"
    blocked_report = Path(result["report"])
    assert blocked_report != report
    assert not work.exists()
    assert (blocked_report / "report.md").is_file()
    assert (blocked_report / "report.html").is_file()
    assert json.loads((blocked_report / "summary.json").read_text(encoding="utf-8"))["status"] == "BLOCKED"
    assert json.loads((blocked_report / "test_matrix.json").read_text(encoding="utf-8"))["checks_total"] == 1
    assert all((blocked_report / name).is_dir() for name in ("screenshots", "api", "pairs", "logs"))


def test_resume_preflight_block_persists_checkpoint_for_retry(tmp_path, monkeypatch):
    _, work, report, state = _state(tmp_path)
    work.mkdir()
    workflow.atomic_json(work / workflow.STATE_NAME, state)
    monkeypatch.setattr(workflow, "_validate_saved_sources", lambda saved: saved["source"])
    monkeypatch.setattr(
        workflow,
        "preflight",
        lambda *args, **kwargs: (_ for _ in ()).throw(workflow.WorkflowError("OmniVoice runtime ต้องเห็น CUDA")),
    )

    result = workflow._resume_locked(state)
    saved = workflow._load_state(work)

    assert result["status"] == "blocked"
    assert saved["status"] == "blocked"
    assert saved["current_stage"] == "preflight"
    assert saved["failure"]["code"] == "PREFLIGHT_BLOCKED"
    assert Path(saved["failure"]["report"]).is_dir()
    assert saved["failure"]["required_access"]
    assert saved["failure"]["next_step"]


def test_help_is_usable_in_a_default_windows_console_encoding():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "autocute_workflow.py"), "--help"],
        cwd=ROOT,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "ตรวจต้นฉบับ" in result.stdout
    assert "UnicodeEncodeError" not in result.stderr
