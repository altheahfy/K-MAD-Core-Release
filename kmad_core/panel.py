"""Panel Record Contract.

Reviewed Design §4.5: Core owns and validates only the envelope (schemaVersion,
revision, updatedAt, actor). The `payload` is opaque to Core; an
instance-supplied Instance Panel Validator checks it. This mirrors the
Definition Adapter split in §4.1 -- Core validates *shape*, the instance
validates *content* -- so that consolidating onto a shared Core does not
silently drop validation a product used to do itself (e.g. AI_WORKSPACE's
Assert-CurrentOutcomeRecordStructure).

`id` was deliberately dropped from the envelope in r3: AI_WORKSPACE and the
Investment Analysis system disagreed on what it would mean, and Panel is a
single record per instance, so instance-id alone is sufficient addressing.

Repair (Codex Independent Implementation Review, narrow repair):
`validate_envelope()` is strict about type (rejects bool/float/str where an
int or UTC-timestamp string is required) and is now called both when a
Panel record is loaded from disk and immediately before it is written --
see store.py's PanelStore.read()/write()/initialize(). A corrupted or
externally-edited Panel file is never returned as current.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .validation import is_non_empty_str, is_strict_int, is_utc_timestamp

SUPPORTED_SCHEMA_VERSION = 1


class PanelValidationError(ValueError):
    pass


class InstancePanelValidator(Protocol):
    """Instance-supplied. Validates payload; Core never interprets it.

    Used with an established instance (a stateRoot holding
    instance-established.json, see instance.py), the validator must also have
    the string attribute ``component_id``."""

    def validate(self, payload: Any) -> None:
        """Raise an exception (PanelValidationError or an instance-specific
        subclass) if payload is invalid. Return None if valid."""
        ...


@dataclass
class PanelRecord:
    revision: int
    updated_at: str
    actor: str
    payload: Any
    schema_version: int = SUPPORTED_SCHEMA_VERSION

    def validate_envelope(self) -> None:
        if not is_strict_int(self.schema_version) or self.schema_version != SUPPORTED_SCHEMA_VERSION:
            raise PanelValidationError(
                f"schemaVersion must be the integer {SUPPORTED_SCHEMA_VERSION}, "
                f"got {self.schema_version!r}"
            )
        if not is_strict_int(self.revision):
            raise PanelValidationError(
                f"revision must be an int, not {type(self.revision).__name__} ({self.revision!r})"
            )
        if self.revision < 1:
            raise PanelValidationError("revision must be a positive integer")
        if not is_utc_timestamp(self.updated_at):
            raise PanelValidationError("updatedAt must be a UTC timestamp string")
        if not is_non_empty_str(self.actor):
            raise PanelValidationError("actor must be a non-empty string")
        # payload is instance-owned and opaque to Core -- no type enforced.

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": self.schema_version,
            "revision": self.revision,
            "updatedAt": self.updated_at,
            "actor": self.actor,
            "payload": self.payload,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "PanelRecord":
        return PanelRecord(
            schema_version=data["schemaVersion"],
            revision=data["revision"],
            updated_at=data["updatedAt"],
            actor=data["actor"],
            payload=data["payload"],
        )
