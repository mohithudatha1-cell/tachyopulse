"""Runtime capability probe for Python 3.15 Tachyon (profiling.sampling) and sys.monitoring."""

from __future__ import annotations

import importlib
import inspect
import json
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JSON_PATH = REPO_ROOT / "docs" / "tachyon-capability.json"
DEFAULT_MD_PATH = REPO_ROOT / "docs" / "tachyon-capability.md"


def _run_help(args: list[str]) -> dict[str, Any]:
    """Run `python -m profiling.sampling ...` and capture literal output."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "profiling.sampling", *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return {
            "command": f"{Path(sys.executable).name} -m profiling.sampling {' '.join(args)}",
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    except Exception as exc:  # pragma: no cover - defensive fallback
        return {
            "command": f"{Path(sys.executable).name} -m profiling.sampling {' '.join(args)}",
            "returncode": None,
            "stdout": "",
            "stderr": str(exc),
        }


def _extract_cli_options(help_text: str) -> list[str]:
    """Extract CLI option flags (e.g. -r, --sampling-rate) from argparse help text."""
    # Unwrap hyphenated line breaks from argparse wrapping, and skip the usage line.
    normalized = re.sub(r"-\r?\n\s+", "-", help_text)
    body = normalized.split("\noptions:", 1)[-1]
    seen: list[str] = []
    for match in re.findall(r"(?:^|[\s,])(--?[a-zA-Z0-9][a-zA-Z0-9-]*)", body):
        if match not in seen:
            seen.append(match)
    return seen


def _extract_subcommands(help_text: str) -> list[str]:
    """Extract positional subcommand names from `{cmd1,cmd2,...}` in argparse help."""
    m = re.search(r"\{([a-zA-Z0-9_,-]+)\}", help_text)
    if not m:
        return []
    return [part.strip() for part in m.group(1).split(",") if part.strip()]


def collect_capability_report() -> dict[str, Any]:
    """Inspect the live Python runtime and return a machine-readable capability report."""
    python_info = {
        "version": platform.python_version(),
        "full_version": sys.version,
        "implementation": platform.python_implementation(),
        "executable": sys.executable,
    }

    os_info = {
        "system": platform.system(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
        "platform": platform.platform(),
    }

    tachyon_info: dict[str, Any] = {
        "module": "profiling.sampling",
        "importable": False,
        "module_file": None,
        "top_level_exports": [],
        "sample_module": "profiling.sampling.sample",
        "sample_module_importable": False,
        "sample_entry_points": {},
        "cli_subcommands": [],
        "cli_attach_options": [],
        "cli_help_returncode": None,
        "cli_attach_help_returncode": None,
    }

    try:
        mod = importlib.import_module("profiling.sampling")
        tachyon_info["importable"] = True
        tachyon_info["module_file"] = getattr(mod, "__file__", None)
        exports = getattr(mod, "__all__", None)
        if exports is not None:
            tachyon_info["top_level_exports"] = list(exports)
        else:
            tachyon_info["top_level_exports"] = [
                name for name in dir(mod) if not name.startswith("_")
            ]
    except Exception as exc:
        tachyon_info["import_error"] = str(exc)

    if tachyon_info["importable"]:
        try:
            sample_mod = importlib.import_module("profiling.sampling.sample")
            tachyon_info["sample_module_importable"] = True
            entry_points: dict[str, str] = {}
            for name, obj in inspect.getmembers(sample_mod):
                if (
                    not name.startswith("_")
                    and (inspect.isfunction(obj) or inspect.isclass(obj))
                    and getattr(obj, "__module__", "") == sample_mod.__name__
                ):
                    try:
                        entry_points[name] = str(inspect.signature(obj))
                    except (TypeError, ValueError):
                        entry_points[name] = "<signature unavailable>"
            tachyon_info["sample_entry_points"] = entry_points
        except Exception as exc:
            tachyon_info["sample_import_error"] = str(exc)

        top_help = _run_help(["--help"])
        tachyon_info["cli_help_returncode"] = top_help["returncode"]
        tachyon_info["cli_subcommands"] = _extract_subcommands(top_help["stdout"])

        attach_help = _run_help(["attach", "--help"])
        tachyon_info["cli_attach_help_returncode"] = attach_help["returncode"]
        tachyon_info["cli_attach_options"] = _extract_cli_options(attach_help["stdout"])

    has_monitoring = hasattr(sys, "monitoring")
    event_names: list[str] = []
    if has_monitoring and hasattr(sys.monitoring, "events"):
        event_names = sorted(
            name
            for name in dir(sys.monitoring.events)
            if not name.startswith("_") and name.isupper()
        )

    return {
        "python": python_info,
        "os": os_info,
        "tachyon": tachyon_info,
        "sys_monitoring": {
            "available": has_monitoring,
            "events": event_names,
        },
        "external_pid_attach_supported": "untested",
    }


def format_probe_output(report: dict[str, Any]) -> str:
    """Format the literal stdout output of the probe."""
    return json.dumps(report, indent=2)


def render_markdown_summary(report: dict[str, Any], literal_output: str) -> str:
    """Render a short human-readable summary with the literal probe output."""
    py = report["python"]
    os_info = report["os"]
    tachyon = report["tachyon"]
    mon = report["sys_monitoring"]

    lines = [
        "# Tachyon Capability Probe",
        "",
        "## Summary",
        f"- **Python:** {py['version']} (`{py['full_version'].splitlines()[0]}`)",
        f"- **OS:** {os_info['platform']}",
        f"- **Tachyon (`profiling.sampling`) importable:** {'yes' if tachyon['importable'] else 'no'}",
        f"- **Tachyon `sample` module importable:** {'yes' if tachyon['sample_module_importable'] else 'no'}",
        f"- **CLI subcommands:** {', '.join(tachyon['cli_subcommands']) or 'none'}",
        f"- **Sample entry points:** {', '.join(tachyon['sample_entry_points'].keys()) or 'none'}",
        f"- **`sys.monitoring` available:** {'yes' if mon['available'] else 'no'} ({len(mon['events'])} events)",
        f"- **External PID attach supported on this OS:** `{report['external_pid_attach_supported']}`",
        "",
        "## Literal Probe Output",
        "",
        "```json",
        literal_output,
        "```",
        "",
    ]
    return "\n".join(lines)


def write_reports(
    report: dict[str, Any],
    json_path: Path = DEFAULT_JSON_PATH,
    md_path: Path = DEFAULT_MD_PATH,
) -> str:
    """Write JSON and Markdown capability reports and return the literal probe output."""
    literal_output = format_probe_output(report)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(literal_output + "\n", encoding="utf-8")
    md_path.write_text(render_markdown_summary(report, literal_output), encoding="utf-8")
    return literal_output


def main() -> int:
    report = collect_capability_report()
    literal_output = write_reports(report)
    print(literal_output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
