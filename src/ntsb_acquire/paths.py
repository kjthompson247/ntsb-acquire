from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ProjectPaths:
    repo_root: Path
    data_root: Path
    sqlite_path: Path
    acquisition_root: Path
    acquisition_state_root: Path
    acquisition_raw_root: Path
    acquisition_normalized_root: Path
    acquisition_blobs_root: Path
    acquisition_manifests_root: Path
    acquisition_logs_root: Path
    corpus_root: Path
    downstream_raw_root: Path


def resolve_repo_path(value: str | Path, *, repo_root: Path = REPO_ROOT) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return (repo_root / path).resolve()


def compute_project_paths(
    *,
    data_root: str | Path = "./data",
    sqlite_path: str | Path = "./data/acquisition/state/acquisition.db",
    downstream_raw_root: str | Path = "./data/corpus/raw",
    repo_root: Path = REPO_ROOT,
) -> ProjectPaths:
    resolved_data_root = resolve_repo_path(data_root, repo_root=repo_root)
    resolved_sqlite_path = resolve_repo_path(sqlite_path, repo_root=repo_root)
    resolved_downstream_raw_root = resolve_repo_path(downstream_raw_root, repo_root=repo_root)

    acquisition_root = resolved_data_root / "acquisition"
    corpus_root = resolved_data_root / "corpus"

    return ProjectPaths(
        repo_root=repo_root.resolve(),
        data_root=resolved_data_root,
        sqlite_path=resolved_sqlite_path,
        acquisition_root=acquisition_root,
        acquisition_state_root=acquisition_root / "state",
        acquisition_raw_root=acquisition_root / "raw",
        acquisition_normalized_root=acquisition_root / "normalized",
        acquisition_blobs_root=acquisition_root / "blobs",
        acquisition_manifests_root=acquisition_root / "manifests",
        acquisition_logs_root=acquisition_root / "logs",
        corpus_root=corpus_root,
        downstream_raw_root=resolved_downstream_raw_root,
    )
