"""Instance Establishment.

Design: Design/K_MAD_CORE_INSTANCE_ESTABLISHMENT_DESIGN.md (r2), governed by
Governor K-MAD execution-kmad-core-instance-establishment-r2 (fixed basis).

A stateRoot becomes an established K-MAD instance through two canonical files:

- ``instance-established.json`` -- an immutable sentinel with fixed content
  (``schemaVersion``, ``established: true``). It records only that an instance
  was once established here, so a lost ``instance.json`` is never mistaken for
  a never-established stateRoot. Core has no operation that changes or removes it.
- ``instance.json`` -- the current canonical identity: ``schemaVersion``,
  ``instanceId``, ``definitionSource``, ``components`` (``definitionAdapter``,
  ``panelValidator``), ``establishedAt`` and ``actor`` -- exactly these six.

``MatrixStore`` / ``PanelStore`` call ``verify_instance`` at the start of every
public operation. An unestablished stateRoot opened without an ``instance_id``
behaves exactly as before; everything else is verified against the record and
fails closed with ``InstanceIdentityError`` without touching any file.

Establishing on an existing stateRoot (one holding ``assessments.json`` or
``panel.json``) is an offline administrative operation: the caller stops that
stateRoot's writers first. Core does not detect or enforce this and adds no
lock, transaction or writer coordination. The sentinel's create-if-absent only
makes concurrent *establishments* exclusive. ``actor`` is attribution, not an
authentication proof. Component identities are self-declared strings.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .binding import MismatchKind
from .persistence import assert_known_schema_version, read_json, write_json_atomically
from .validation import is_non_empty_str, is_utc_timestamp

SUPPORTED_SCHEMA_VERSION = 1
SENTINEL_FILENAME = "instance-established.json"
RECORD_FILENAME = "instance.json"

_INSTANCE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_SENTINEL_CONTENT = {"schemaVersion": SUPPORTED_SCHEMA_VERSION, "established": True}
_RECORD_KEYS = frozenset(
    {"schemaVersion", "instanceId", "definitionSource", "components", "establishedAt", "actor"}
)
_COMPONENT_KEYS = frozenset({"definitionAdapter", "panelValidator"})

_UNESTABLISHED = "UNESTABLISHED"
_ESTABLISHED = "ESTABLISHED"
_RECORD_MISSING = "ESTABLISHED_BUT_RECORD_MISSING"


class InstanceIdentityError(RuntimeError):
    """The stateRoot's instance identity is absent, invalid or does not match
    what the caller presented. No file is changed when this is raised."""


def _read_canonical(path: Path) -> dict[str, Any]:
    try:
        data = read_json(path)
    except (ValueError, UnicodeDecodeError) as exc:  # JSONDecodeError is a ValueError
        raise InstanceIdentityError(f"{path}: not readable as canonical JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise InstanceIdentityError(f"{path}: top level must be a JSON object")
    return data


def validate_instance_sentinel(data: dict[str, Any], path: Path) -> None:
    assert_known_schema_version(data, SUPPORTED_SCHEMA_VERSION, path)
    if set(data) != set(_SENTINEL_CONTENT):
        raise InstanceIdentityError(f"{path}: sentinel must have exactly {sorted(_SENTINEL_CONTENT)}")
    if data["established"] is not True:
        raise InstanceIdentityError(f"{path}: established must be true")


def validate_instance_record(data: Any, path: Path = Path(RECORD_FILENAME)) -> None:
    """The one canonical validator for instance.json, used on load and before write."""
    if not isinstance(data, dict):
        raise InstanceIdentityError(f"{path}: instance record must be a JSON object")
    assert_known_schema_version(data, SUPPORTED_SCHEMA_VERSION, path)
    if set(data) != _RECORD_KEYS:
        raise InstanceIdentityError(f"{path}: instance record must have exactly {sorted(_RECORD_KEYS)}, "
                                    f"got {sorted(data)}")
    instance_id = data["instanceId"]
    if type(instance_id) is not str or not _INSTANCE_ID_RE.fullmatch(instance_id):
        raise InstanceIdentityError(
            f"{path}: instanceId must be lowercase letters/digits separated by single hyphens, "
            f"got {instance_id!r}")
    if not is_non_empty_str(data["definitionSource"]):
        raise InstanceIdentityError(f"{path}: definitionSource must be a non-empty string")
    components = data["components"]
    if not isinstance(components, dict) or set(components) != _COMPONENT_KEYS:
        raise InstanceIdentityError(f"{path}: components must have exactly {sorted(_COMPONENT_KEYS)}")
    for key in sorted(_COMPONENT_KEYS):
        if not is_non_empty_str(components[key]):
            raise InstanceIdentityError(f"{path}: components.{key} must be a non-empty string")
    if not is_utc_timestamp(data["establishedAt"]):
        raise InstanceIdentityError(f"{path}: establishedAt must be a UTC timestamp")
    if not is_non_empty_str(data["actor"]):
        raise InstanceIdentityError(f"{path}: actor must be a non-empty string")


def _classify(state_root: Path) -> tuple[str, dict[str, Any] | None]:
    """Establishment state from the sentinel / record pair. Reads only; the
    sentinel is validated before the record; invalid combinations raise."""
    sentinel = Path(state_root) / SENTINEL_FILENAME
    record_path = Path(state_root) / RECORD_FILENAME
    if not sentinel.exists():
        if record_path.exists():
            raise InstanceIdentityError(
                f"{record_path}: instance record without {SENTINEL_FILENAME}; refusing to use it")
        return _UNESTABLISHED, None
    validate_instance_sentinel(_read_canonical(sentinel), sentinel)
    if not record_path.exists():
        return _RECORD_MISSING, None
    record = _read_canonical(record_path)
    validate_instance_record(record, record_path)
    return _ESTABLISHED, record


def _record_missing_error(state_root: Path) -> InstanceIdentityError:
    return InstanceIdentityError(
        f"{state_root}: ESTABLISHED_BUT_RECORD_MISSING -- {SENTINEL_FILENAME} exists but "
        f"{RECORD_FILENAME} does not; refusing to treat it as unestablished")


def load_instance_record(state_root: Path) -> dict[str, Any]:
    """The validated instance record of an established stateRoot."""
    state, record = _classify(Path(state_root))
    if state == _UNESTABLISHED:
        raise InstanceIdentityError(f"{state_root}: no instance has been established here")
    if state == _RECORD_MISSING:
        raise _record_missing_error(Path(state_root))
    return record


def _identity(component: Any, attribute: str) -> str:
    value = getattr(component, attribute, None)
    if not is_non_empty_str(value):
        raise InstanceIdentityError(
            f"{type(component).__name__}.{attribute} must be a non-empty string (got {value!r})")
    return value


def verify_instance(state_root: Path, instance_id: Any, *, definition_adapter: Any = None,
                    panel_validator: Any = None) -> None:
    """Called first by every public Store operation. Each Store verifies only
    what it holds: MatrixStore the adapter's definition_source and component_id,
    PanelStore the validator's component_id (never definitionSource)."""
    if (definition_adapter is None) == (panel_validator is None):
        raise TypeError("verify_instance takes exactly one of definition_adapter / panel_validator")
    state_root = Path(state_root)
    state, record = _classify(state_root)
    if state == _UNESTABLISHED:
        if instance_id is None:
            return  # legacy, unestablished stateRoot: unchanged behaviour, no attribute access
        raise InstanceIdentityError(
            f"{state_root}: no instance record, but instance {instance_id!r} was expected")
    if state == _RECORD_MISSING:
        raise _record_missing_error(state_root)
    validate_instance_binding(record, instance_id,
                              definition_adapter=definition_adapter,
                              panel_validator=panel_validator)


def validate_instance_binding(record: Any, instance_id: Any, *,
                              definition_adapter: Any = None,
                              panel_validator: Any = None) -> None:
    """Validate captured identity without filesystem reads or writes."""
    if (definition_adapter is None) == (panel_validator is None):
        raise TypeError("validate_instance_binding takes exactly one component")
    validate_instance_record(record)
    if instance_id is None:
        raise InstanceIdentityError(
            f"instance: established instance {record['instanceId']!r}; an instance_id is required")
    if type(instance_id) is not str or instance_id != record["instanceId"]:
        raise InstanceIdentityError(
            f"instance: instance is {record['instanceId']!r}, not {instance_id!r}")
    if definition_adapter is not None:
        checks = [("definition source", _identity(definition_adapter, "definition_source"),
                   record["definitionSource"]),
                  ("definition adapter", _identity(definition_adapter, "component_id"),
                   record["components"]["definitionAdapter"])]
    else:
        checks = [("panel validator", _identity(panel_validator, "component_id"),
                   record["components"]["panelValidator"])]
    for label, presented, established in checks:
        if presented != established:
            raise InstanceIdentityError(
                f"instance: {label} {presented!r} is not the established {established!r}")


def _create_sentinel_if_absent(path: Path) -> None:
    """The fully written temp file becomes the sentinel through one hard link:
    os.link fails with FileExistsError if the name exists, so exactly one
    concurrent establishment wins and the sentinel never appears partially
    written. Temp cleanup is best effort; a left-over temp is never read, reused
    or rewritten (after a successful link it is another name for the sentinel)."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(_SENTINEL_CONTENT, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _check_existing_state(state_root: Path, definition_adapter: Any, panel_validator: Any) -> None:
    """Existing stateRoot (offline administrative operation): reuses the Store
    read paths, which never write. Core exceptions propagate unchanged."""
    from .store import MatrixStore, PanelStore  # store imports this module at load time

    if (state_root / "assessments.json").exists():
        payload = MatrixStore(state_root, definition_adapter).get_payload()
        if payload.mismatch is not MismatchKind.NONE:
            raise InstanceIdentityError(
                f"{state_root}: existing assessments are {payload.mismatch.value} for this adapter; "
                "not establishing")
    if (state_root / "panel.json").exists():
        record = PanelStore(state_root, panel_validator).read()
        panel_validator.validate(record.payload)


def establish_instance(state_root: Path, instance_id: str, definition_adapter: Any, panel_validator: Any,
                       actor: str, established_at: str) -> dict[str, Any]:
    """input validation -> existing stateRoot check -> sentinel create-if-absent
    -> instance.json atomic write. Nothing is written before the sentinel; a
    failure after it leaves ESTABLISHED_BUT_RECORD_MISSING (fail-closed)."""
    state_root = Path(state_root)
    sentinel = state_root / SENTINEL_FILENAME
    record_path = state_root / RECORD_FILENAME
    record = {
        "schemaVersion": SUPPORTED_SCHEMA_VERSION,
        "instanceId": instance_id,
        "definitionSource": _identity(definition_adapter, "definition_source"),
        "components": {
            "definitionAdapter": _identity(definition_adapter, "component_id"),
            "panelValidator": _identity(panel_validator, "component_id"),
        },
        "establishedAt": established_at,
        "actor": actor,
    }
    validate_instance_record(record, record_path)

    if sentinel.exists() or record_path.exists():
        raise FileExistsError(f"{state_root}: an instance has already been established here")
    try:
        _check_existing_state(state_root, definition_adapter, panel_validator)
    except InstanceIdentityError as exc:
        # A concurrent establishment won while this one was reading: report it as
        # the duplicate it is (E6).
        if sentinel.exists() or record_path.exists():
            raise FileExistsError(f"{state_root}: an instance has already been established here") from exc
        raise

    state_root.mkdir(parents=True, exist_ok=True)
    _create_sentinel_if_absent(sentinel)
    write_json_atomically(record_path, record)
    return dict(record, components=dict(record["components"]))
