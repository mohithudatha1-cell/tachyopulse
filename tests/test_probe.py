"""Tests for profiler.probe report structure and serialization."""

from __future__ import annotations

import json
from pathlib import Path

from profiler.probe import collect_capability_report, write_reports


def test_capability_report_structure_and_json_serializable() -> None:
    report = collect_capability_report()

    # Top-level required keys
    for key in ("python", "os", "tachyon", "sys_monitoring", "external_pid_attach_supported"):
        assert key in report

    # Python section
    for key in ("version", "full_version", "implementation", "executable"):
        assert key in report["python"]
        assert isinstance(report["python"][key], str)

    # OS section
    for key in ("system", "release", "version", "machine", "platform"):
        assert key in report["os"]
        assert isinstance(report["os"][key], str)

    # Tachyon section
    tachyon = report["tachyon"]
    for key in (
        "module",
        "importable",
        "module_file",
        "top_level_exports",
        "sample_module",
        "sample_module_importable",
        "sample_entry_points",
        "cli_subcommands",
        "cli_attach_options",
    ):
        assert key in tachyon
    assert isinstance(tachyon["importable"], bool)
    assert isinstance(tachyon["sample_module_importable"], bool)
    assert isinstance(tachyon["top_level_exports"], list)
    assert isinstance(tachyon["sample_entry_points"], dict)
    assert isinstance(tachyon["cli_subcommands"], list)
    assert isinstance(tachyon["cli_attach_options"], list)

    # sys.monitoring section
    mon = report["sys_monitoring"]
    assert "available" in mon and isinstance(mon["available"], bool)
    assert "events" in mon and isinstance(mon["events"], list)

    # External PID attach is not tested in Day 6 probe
    assert report["external_pid_attach_supported"] in ("untested", True, False)

    # Must be JSON-serializable round-trip
    encoded = json.dumps(report)
    decoded = json.loads(encoded)
    assert decoded == report


def test_write_reports_creates_json_and_markdown(tmp_path: Path) -> None:
    report = collect_capability_report()
    json_path = tmp_path / "tachyon-capability.json"
    md_path = tmp_path / "tachyon-capability.md"

    output = write_reports(report, json_path=json_path, md_path=md_path)

    assert json_path.exists()
    assert md_path.exists()
    assert json.loads(json_path.read_text(encoding="utf-8")) == report
    md_text = md_path.read_text(encoding="utf-8")
    assert "# Tachyon Capability Probe" in md_text
    assert output in md_text
