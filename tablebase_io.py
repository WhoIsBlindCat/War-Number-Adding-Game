from __future__ import annotations

from pathlib import Path
from typing import Any
import pickle


ARTIFACT_VERSION = 1


def save_artifact(path: str | Path, payload: dict[str, Any]) -> Path:
    """Save a tablebase artifact with pickle and return the written path."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"artifact_version": ARTIFACT_VERSION, **payload}
    with target.open("wb") as file:
        pickle.dump(payload, file, protocol=pickle.HIGHEST_PROTOCOL)
    return target


def load_artifact(path: str | Path) -> dict[str, Any]:
    """Load a pickle tablebase artifact and validate its basic shape."""

    source = Path(path)
    with source.open("rb") as file:
        payload = pickle.load(file)
    if not isinstance(payload, dict):
        raise ValueError(f"artifact is not a dict payload: {source}")
    if payload.get("artifact_version") != ARTIFACT_VERSION:
        raise ValueError(f"unsupported artifact version in {source}: {payload.get('artifact_version')}")
    return payload


def file_size_mb(path: str | Path) -> float:
    """Return a file size in MB."""

    return Path(path).stat().st_size / (1024 * 1024)
