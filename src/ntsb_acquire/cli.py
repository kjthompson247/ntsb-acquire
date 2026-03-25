from __future__ import annotations

import platform
import sqlite3
import sys
from pathlib import Path
from typing import Any

import typer

from ntsb_acquire.blobs import download_selected as download_selected_artifacts
from ntsb_acquire.carol import CarolClient
from ntsb_acquire.carol import sync_investigations as sync_carol_investigations
from ntsb_acquire.config import AppConfig, load_config
from ntsb_acquire.db import connect_sqlite, fetch_all
from ntsb_acquire.db import init_db as initialize_db
from ntsb_acquire.dockets import DocketClient, enumerate_docket
from ntsb_acquire.http import build_http_client
from ntsb_acquire.log import emit_console_event
from ntsb_acquire.promotion import promote_selected as promote_selected_artifacts
from ntsb_acquire.runtime import RunContext, create_run_context
from ntsb_acquire.selection import apply_selection

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help=(
        "Deterministic acquisition layer for NTSB investigation discovery, "
        "docket enumeration, download, and promotion."
    ),
)

CONFIG_HELP = "Override config for this invocation."
ENV_FILE_HELP = "Path to a .env-style file. Defaults to the repo-local .env when present."
NTSB_NUMBER_HELP = "Restrict the command to a single NTSB number."


def _config_overrides(
    *,
    data_root: str | None,
    sqlite_path: str | None,
    downstream_raw_root: str | None,
    log_level: str | None,
    http_user_agent: str | None,
    http_rate_limit_per_second: float | None,
    http_max_retries: int | None,
    http_backoff_seconds: float | None,
    carol_base_url: str | None,
    docket_base_url: str | None,
) -> dict[str, object | None]:
    return {
        "data_root": data_root,
        "sqlite_path": sqlite_path,
        "downstream_raw_root": downstream_raw_root,
        "log_level": log_level,
        "http_user_agent": http_user_agent,
        "http_rate_limit_per_second": http_rate_limit_per_second,
        "http_max_retries": http_max_retries,
        "http_backoff_seconds": http_backoff_seconds,
        "carol_base_url": carol_base_url,
        "docket_base_url": docket_base_url,
    }


@app.callback()
def main(
    ctx: typer.Context,
    data_root: str | None = typer.Option(None, help=CONFIG_HELP),
    sqlite_path: str | None = typer.Option(None, help=CONFIG_HELP),
    downstream_raw_root: str | None = typer.Option(None, help=CONFIG_HELP),
    log_level: str | None = typer.Option(None, help=CONFIG_HELP),
    http_user_agent: str | None = typer.Option(None, help=CONFIG_HELP),
    http_rate_limit_per_second: float | None = typer.Option(None),
    http_max_retries: int | None = typer.Option(None),
    http_backoff_seconds: float | None = typer.Option(None),
    carol_base_url: str | None = typer.Option(None, help=CONFIG_HELP),
    docket_base_url: str | None = typer.Option(None, help=CONFIG_HELP),
    env_file: Path | None = typer.Option(None, help=ENV_FILE_HELP),
) -> None:
    ctx.obj = {
        "carol_base_url": carol_base_url,
        "data_root": data_root,
        "docket_base_url": docket_base_url,
        "downstream_raw_root": downstream_raw_root,
        "env_file": env_file,
        "http_backoff_seconds": http_backoff_seconds,
        "http_max_retries": http_max_retries,
        "http_rate_limit_per_second": http_rate_limit_per_second,
        "http_user_agent": http_user_agent,
        "log_level": log_level,
        "sqlite_path": sqlite_path,
    }


def _load_runtime_config(ctx: typer.Context) -> AppConfig:
    state = ctx.obj if isinstance(ctx.obj, dict) else {}
    return load_config(
        cli_overrides=_config_overrides(
            data_root=state.get("data_root"),
            sqlite_path=state.get("sqlite_path"),
            downstream_raw_root=state.get("downstream_raw_root"),
            log_level=state.get("log_level"),
            http_user_agent=state.get("http_user_agent"),
            http_rate_limit_per_second=state.get("http_rate_limit_per_second"),
            http_max_retries=state.get("http_max_retries"),
            http_backoff_seconds=state.get("http_backoff_seconds"),
            carol_base_url=state.get("carol_base_url"),
            docket_base_url=state.get("docket_base_url"),
        ),
        env_file=state.get("env_file"),
    )


def _emit_command_result(
    *,
    command: str,
    status: str,
    state_changed: bool,
    **fields: Any,
) -> None:
    emit_console_event(
        level="info",
        event="command_result",
        command=command,
        phase="acquisition",
        state_changed=state_changed,
        status=status,
        **fields,
    )


def _emit_command_failure(
    *,
    command: str,
    error_message: str,
    error_type: str = "runtime_error",
) -> None:
    emit_console_event(
        level="error",
        event="command_result",
        command=command,
        error_message=error_message,
        error_type=error_type,
        phase="acquisition",
        state_changed=False,
        status="error",
    )


def _manifest_path(run_context: RunContext, filename: str) -> Path:
    path = run_context.paths.acquisition_manifests_root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_runtime_dirs(config: AppConfig) -> None:
    paths = config.paths
    paths.acquisition_state_root.mkdir(parents=True, exist_ok=True)
    paths.acquisition_raw_root.mkdir(parents=True, exist_ok=True)
    paths.acquisition_blobs_root.mkdir(parents=True, exist_ok=True)
    paths.acquisition_manifests_root.mkdir(parents=True, exist_ok=True)
    paths.downstream_raw_root.mkdir(parents=True, exist_ok=True)


def _require_base_url(value: str | None, *, field_name: str) -> str:
    if value:
        return value
    raise ValueError(f"{field_name} is required for this command")


def _with_config(command: str, ctx: typer.Context) -> tuple[AppConfig, RunContext]:
    try:
        config = _load_runtime_config(ctx)
        _ensure_runtime_dirs(config)
        initialize_db(config.paths.sqlite_path)
        return config, create_run_context(config)
    except Exception as error:
        _emit_command_failure(
            command=command,
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error


def _query_ntsb_numbers(
    connection: sqlite3.Connection,
    query: str,
    parameters: tuple[object, ...] = (),
) -> list[str]:
    rows = fetch_all(connection, query, parameters)
    return [str(row["ntsb_number"]) for row in rows]


def _download_phase(
    *,
    connection: sqlite3.Connection,
    config: AppConfig,
    run_context: RunContext,
    ntsb_numbers: list[str],
) -> tuple[int, int, int, int, int]:
    http_client = build_http_client(config)
    try:
        evaluated = 0
        selected = 0
        rejected = 0
        downloaded = 0
        reused = 0
        for ntsb_number in ntsb_numbers:
            selection_result = apply_selection(
                connection,
                ntsb_number=ntsb_number,
                run_context=run_context,
                manifest_path=_manifest_path(run_context, "selection_decisions.jsonl"),
            )
            download_result = download_selected_artifacts(
                connection,
                http_client,
                ntsb_number=ntsb_number,
                run_context=run_context,
                manifest_path=_manifest_path(run_context, "downloads.jsonl"),
            )
            evaluated += selection_result.evaluated
            selected += selection_result.selected
            rejected += selection_result.rejected
            downloaded += download_result.downloaded
            reused += download_result.reused
        return evaluated, selected, rejected, downloaded, reused
    finally:
        http_client.close()


def _doctor_checks(config: AppConfig) -> list[dict[str, object]]:
    python_version = platform.python_version()
    paths = config.paths
    return [
        {
            "detail": python_version,
            "name": "python_version",
            "ok": python_version == "3.12.13" and sys.version_info[:3] == (3, 12, 13),
        },
        {"detail": "loaded", "name": "config", "ok": True},
        {"detail": str(paths.data_root), "name": "data_root", "ok": paths.data_root.is_absolute()},
        {
            "detail": str(paths.sqlite_path),
            "name": "computed_sqlite_path",
            "ok": paths.sqlite_path.is_absolute(),
        },
        {
            "detail": str(paths.downstream_raw_root),
            "name": "computed_downstream_raw_root",
            "ok": paths.downstream_raw_root.is_absolute(),
        },
    ]


@app.command("init-db")
def init_db_command(ctx: typer.Context) -> None:
    config, run_context = _with_config("init-db", ctx)
    _emit_command_result(
        command="init-db",
        status="ok",
        state_changed=True,
        run_id=run_context.run_id,
        sqlite_path=str(config.paths.sqlite_path),
    )


@app.command("sync-investigations")
def sync_investigations_command(
    ctx: typer.Context,
    limit: int | None = typer.Option(
        None,
        help="Optional bound on investigations fetched from CAROL.",
    ),
) -> None:
    config, run_context = _with_config("sync-investigations", ctx)
    try:
        http_client = build_http_client(config)
        try:
            client = CarolClient(
                base_url=_require_base_url(config.carol_base_url, field_name="carol_base_url"),
                http_client=http_client,
            )
            with connect_sqlite(config.paths.sqlite_path) as connection:
                result = sync_carol_investigations(
                    connection,
                    client,
                    run_context=run_context,
                    manifest_path=_manifest_path(run_context, "investigation_sync.jsonl"),
                    limit=limit,
                )
        finally:
            http_client.close()
    except Exception as error:
        _emit_command_failure(
            command="sync-investigations",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    _emit_command_result(
        command="sync-investigations",
        status="ok",
        state_changed=result.changed > 0 or result.discovered > 0,
        run_id=run_context.run_id,
        discovered=result.discovered,
        changed=result.changed,
        unchanged=result.unchanged,
    )


@app.command("enumerate-dockets")
def enumerate_dockets_command(
    ctx: typer.Context,
    ntsb_number: str | None = typer.Option(None, help=NTSB_NUMBER_HELP),
) -> None:
    config, run_context = _with_config("enumerate-dockets", ctx)
    try:
        http_client = build_http_client(config)
        try:
            client = DocketClient(
                base_url=_require_base_url(config.docket_base_url, field_name="docket_base_url"),
                http_client=http_client,
            )
            with connect_sqlite(config.paths.sqlite_path) as connection:
                ntsb_numbers = (
                    [ntsb_number]
                    if ntsb_number
                    else _query_ntsb_numbers(
                        connection,
                        "SELECT ntsb_number FROM investigations_current ORDER BY ntsb_number",
                    )
                )
                changed = 0
                enumerated = 0
                total_items = 0
                for current_ntsb_number in ntsb_numbers:
                    result = enumerate_docket(
                        connection,
                        client,
                        ntsb_number=current_ntsb_number,
                        run_context=run_context,
                        manifest_path=_manifest_path(run_context, "docket_enumeration.jsonl"),
                    )
                    enumerated += 1
                    total_items += result.item_count
                    if result.changed:
                        changed += 1
        finally:
            http_client.close()
    except Exception as error:
        _emit_command_failure(
            command="enumerate-dockets",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    _emit_command_result(
        command="enumerate-dockets",
        status="ok",
        state_changed=changed > 0 or enumerated > 0,
        run_id=run_context.run_id,
        enumerated=enumerated,
        changed=changed,
        total_items=total_items,
    )


@app.command("download-selected")
def download_selected_command(
    ctx: typer.Context,
    ntsb_number: str | None = typer.Option(None, help=NTSB_NUMBER_HELP),
) -> None:
    config, run_context = _with_config("download-selected", ctx)
    try:
        with connect_sqlite(config.paths.sqlite_path) as connection:
            ntsb_numbers = (
                [ntsb_number]
                if ntsb_number
                else _query_ntsb_numbers(
                    connection,
                    """
                    SELECT DISTINCT ntsb_number
                    FROM docket_items_current
                    WHERE is_active = 1
                    ORDER BY ntsb_number
                    """,
                )
            )
            evaluated, selected, rejected, downloaded, reused = _download_phase(
                connection=connection,
                config=config,
                run_context=run_context,
                ntsb_numbers=ntsb_numbers,
            )
    except Exception as error:
        _emit_command_failure(
            command="download-selected",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    _emit_command_result(
        command="download-selected",
        status="ok",
        state_changed=downloaded > 0 or selected > 0 or rejected > 0,
        run_id=run_context.run_id,
        evaluated=evaluated,
        selected=selected,
        rejected=rejected,
        downloaded=downloaded,
        reused=reused,
    )


@app.command("promote")
def promote_command(
    ctx: typer.Context,
    ntsb_number: str | None = typer.Option(None, help=NTSB_NUMBER_HELP),
) -> None:
    config, run_context = _with_config("promote", ctx)
    try:
        with connect_sqlite(config.paths.sqlite_path) as connection:
            ntsb_numbers = (
                [ntsb_number]
                if ntsb_number
                else _query_ntsb_numbers(
                    connection,
                    """
                    SELECT DISTINCT ntsb_number
                    FROM downloads_current
                    ORDER BY ntsb_number
                    """,
                )
            )
            evaluated = 0
            promoted = 0
            reused = 0
            for current_ntsb_number in ntsb_numbers:
                result = promote_selected_artifacts(
                    connection,
                    ntsb_number=current_ntsb_number,
                    run_context=run_context,
                    manifest_path=_manifest_path(run_context, "promotions.jsonl"),
                )
                evaluated += result.evaluated
                promoted += result.promoted
                reused += result.reused
    except Exception as error:
        _emit_command_failure(
            command="promote",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    _emit_command_result(
        command="promote",
        status="ok",
        state_changed=promoted > 0,
        run_id=run_context.run_id,
        evaluated=evaluated,
        promoted=promoted,
        reused=reused,
    )


@app.command("run")
def run_command(
    ctx: typer.Context,
    limit: int | None = typer.Option(None, help="Optional bound on CAROL discovery."),
    ntsb_number: str | None = typer.Option(None, help=NTSB_NUMBER_HELP),
) -> None:
    config, run_context = _with_config("run", ctx)
    try:
        http_client = build_http_client(config)
        try:
            carol_client = CarolClient(
                base_url=_require_base_url(config.carol_base_url, field_name="carol_base_url"),
                http_client=http_client,
            )
            docket_client = DocketClient(
                base_url=_require_base_url(config.docket_base_url, field_name="docket_base_url"),
                http_client=http_client,
            )
            with connect_sqlite(config.paths.sqlite_path) as connection:
                sync_result = sync_carol_investigations(
                    connection,
                    carol_client,
                    run_context=run_context,
                    manifest_path=_manifest_path(run_context, "investigation_sync.jsonl"),
                    limit=limit,
                )
                ntsb_numbers = (
                    [ntsb_number]
                    if ntsb_number
                    else _query_ntsb_numbers(
                        connection,
                        "SELECT ntsb_number FROM investigations_current ORDER BY ntsb_number",
                    )
                )
                enumerated = 0
                total_items = 0
                docket_changed = 0
                for current_ntsb_number in ntsb_numbers:
                    docket_result = enumerate_docket(
                        connection,
                        docket_client,
                        ntsb_number=current_ntsb_number,
                        run_context=run_context,
                        manifest_path=_manifest_path(run_context, "docket_enumeration.jsonl"),
                    )
                    enumerated += 1
                    total_items += docket_result.item_count
                    if docket_result.changed:
                        docket_changed += 1
                evaluated, selected, rejected, downloaded, download_reused = _download_phase(
                    connection=connection,
                    config=config,
                    run_context=run_context,
                    ntsb_numbers=ntsb_numbers,
                )
                promoted = 0
                promotion_reused = 0
                promotion_evaluated = 0
                for current_ntsb_number in ntsb_numbers:
                    promotion_result = promote_selected_artifacts(
                        connection,
                        ntsb_number=current_ntsb_number,
                        run_context=run_context,
                        manifest_path=_manifest_path(run_context, "promotions.jsonl"),
                    )
                    promotion_evaluated += promotion_result.evaluated
                    promoted += promotion_result.promoted
                    promotion_reused += promotion_result.reused
        finally:
            http_client.close()
    except Exception as error:
        _emit_command_failure(
            command="run",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    _emit_command_result(
        command="run",
        status="ok",
        state_changed=(
            sync_result.changed > 0
            or docket_changed > 0
            or downloaded > 0
            or promoted > 0
        ),
        run_id=run_context.run_id,
        investigations_discovered=sync_result.discovered,
        investigations_changed=sync_result.changed,
        dockets_enumerated=enumerated,
        docket_items_total=total_items,
        selection_evaluated=evaluated,
        selection_selected=selected,
        selection_rejected=rejected,
        downloads_created=downloaded,
        downloads_reused=download_reused,
        promotions_evaluated=promotion_evaluated,
        promotions_created=promoted,
        promotions_reused=promotion_reused,
    )


@app.command("doctor")
def doctor(ctx: typer.Context) -> None:
    try:
        config = _load_runtime_config(ctx)
    except Exception as error:
        _emit_command_failure(
            command="doctor",
            error_message=str(error),
            error_type=type(error).__name__,
        )
        raise typer.Exit(code=1) from error

    checks = _doctor_checks(config)
    overall_ok = all(bool(check["ok"]) for check in checks)
    emit_console_event(
        level="info" if overall_ok else "error",
        event="command_result",
        checks=checks,
        command="doctor",
        phase="acquisition",
        state_changed=False,
        status="ok" if overall_ok else "error",
    )
    if not overall_ok:
        raise typer.Exit(code=1)
