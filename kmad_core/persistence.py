"""Persistence primitives.

Reviewed Design §8 (Persistence Model): Core owns *how* state is saved
(atomic write, schemaVersion fail-close), never *where* -- each instance
supplies its own `stateRoot`, and Core only ever reads/writes inside it.

v1 note: instance isolation (§7.2) is achieved structurally in this version
by the "one process per instance" hosting decision (2026-09-14) -- each
running Core process is configured with exactly one stateRoot and never
touches any other path. There is no separate in-process multi-tenant
namespacing to get wrong, because there is no multi-tenancy yet (§12 Open
Question 1, deferred).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class SchemaVersionError(RuntimeError):
    """Raised when a stored file's schemaVersion is not one this Core build
    recognizes (§9). This is a hard fail-close, not a migration trigger --
    no migration engine exists in v1."""


def assert_known_schema_version(data: dict[str, Any], supported: int, path: Path) -> None:
    """Fail-close on schemaVersion. Type and value are checked separately:
    in Python ``True == 1``, so a bare value comparison would silently
    accept a boolean where an integer is required (Codex Independent
    Implementation Review, narrow repair)."""
    version = data.get("schemaVersion")
    if type(version) is not int:
        raise SchemaVersionError(
            f"{path}: schemaVersion must be an integer, got {version!r} "
            f"({type(version).__name__})"
        )
    if version != supported:
        raise SchemaVersionError(
            f"{path}: unrecognized schemaVersion {version!r}; "
            f"this Core build only reads schemaVersion {supported!r}"
        )


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json_atomically(path: Path, data: dict[str, Any]) -> None:
    """§8 atomic write: write to a temp file in the same directory, then
    rename. Rename is atomic on the same filesystem, so a crash mid-write
    leaves either the old file or a fully-written new one, never a partial
    file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        from . import draft_store as ds
        ds.effect_started()
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class OptimisticConcurrencyError(RuntimeError):
    """Raised when an expected-revision (or expected-bindingRevision) check
    fails on write. No mutation occurs."""
