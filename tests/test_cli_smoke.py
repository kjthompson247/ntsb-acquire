from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ntsb_acquire.cli import app

runner = CliRunner()


def parse_structured_output(stdout: str) -> dict[str, object]:
    return json.loads(stdout.strip())


def test_help_lists_acquisition_commands() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in [
        "init-db",
        "sync-investigations",
        "enumerate-dockets",
        "download-selected",
        "promote",
        "run",
        "doctor",
    ]:
        assert command in result.stdout


def test_init_db_emits_structured_ok_result(tmp_path: Path) -> None:
    sqlite_path = tmp_path / "state" / "acquisition.db"
    data_root = tmp_path / "data"
    downstream_raw_root = tmp_path / "corpus" / "raw"

    result = runner.invoke(
        app,
        [
            "--data-root",
            str(data_root),
            "--sqlite-path",
            str(sqlite_path),
            "--downstream-raw-root",
            str(downstream_raw_root),
            "init-db",
        ],
    )

    assert result.exit_code == 0
    payload = parse_structured_output(result.stdout)
    assert payload["command"] == "init-db"
    assert payload["status"] == "ok"
    assert payload["state_changed"] is True
    assert sqlite_path.exists()


def test_doctor_succeeds_when_runtime_contract_is_valid(monkeypatch) -> None:
    monkeypatch.setattr("ntsb_acquire.cli.platform.python_version", lambda: "3.12.13")
    monkeypatch.setattr("ntsb_acquire.cli.sys.version_info", (3, 12, 13))

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    payload = parse_structured_output(result.stdout)
    assert payload["command"] == "doctor"
    assert payload["status"] == "ok"
    assert payload["state_changed"] is False
    assert all(check["ok"] for check in payload["checks"])  # type: ignore[index]


def test_doctor_fails_when_python_version_is_invalid(monkeypatch) -> None:
    monkeypatch.setattr("ntsb_acquire.cli.platform.python_version", lambda: "3.12.12")
    monkeypatch.setattr("ntsb_acquire.cli.sys.version_info", (3, 12, 12))

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 1
    payload = parse_structured_output(result.stdout)
    assert payload["command"] == "doctor"
    assert payload["status"] == "error"
