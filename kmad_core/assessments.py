"""Assessment Record Contract.

Reviewed Design §4.3 (Assessment Record Contract), plus the load-time
consistency invariant added in r6 (bindingRevision <-> lastDefinitionReview).

Repair (Codex Independent Implementation Review, narrow repair): validation
is strict about *type*, not just value -- ``bool`` is a subclass of ``int``
in Python, so a naive ``value >= 0`` check would silently accept ``True``
where an integer revision is required. The same ``validate()``/``validate``
methods are used both when loading canonical state and immediately before
writing it (see store.py) -- there is exactly one validation semantics, not
a looser one for reads and a stricter one for writes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .validation import is_non_empty_str, is_strict_int, is_utc_timestamp

STATUSES = frozenset({"unassessed", "achieved", "gap"})

SUPPORTED_SCHEMA_VERSION = 1


class AssessmentValidationError(ValueError):
    pass


@dataclass
class CellRecord:
    status: str
    gap: str = ""
    reason: str = ""
    revision: int = 0
    updated_at: str = ""
    actor: str = ""  # attribution metadata only, see §9 -- not an authority proof

    def validate(self, cell_key: str) -> None:
        if not isinstance(self.status, str) or self.status not in STATUSES:
            raise AssessmentValidationError(f"{cell_key}: invalid status {self.status!r}")
        if not isinstance(self.gap, str):
            raise AssessmentValidationError(f"{cell_key}: gap must be a string")
        if not isinstance(self.reason, str):
            raise AssessmentValidationError(f"{cell_key}: reason must be a string")
        if self.status == "gap" and not self.gap:
            raise AssessmentValidationError(f"{cell_key}: gap is required when status=gap")
        if self.status in ("achieved", "gap") and not self.reason:
            raise AssessmentValidationError(
                f"{cell_key}: reason is required when status={self.status!r}"
            )
        if not is_strict_int(self.revision):
            raise AssessmentValidationError(
                f"{cell_key}: revision must be an int, not {type(self.revision).__name__} "
                f"({self.revision!r})"
            )
        if self.revision < 0:
            raise AssessmentValidationError(f"{cell_key}: revision must be non-negative")
        if not is_utc_timestamp(self.updated_at):
            raise AssessmentValidationError(f"{cell_key}: updatedAt must be a UTC timestamp string")
        if not is_non_empty_str(self.actor):
            raise AssessmentValidationError(f"{cell_key}: actor must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "gap": self.gap,
            "reason": self.reason,
            "revision": self.revision,
            "updatedAt": self.updated_at,
            "actor": self.actor,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "CellRecord":
        return CellRecord(
            status=data["status"],
            gap=data.get("gap", ""),
            reason=data.get("reason", ""),
            revision=data["revision"],
            updated_at=data["updatedAt"],
            actor=data["actor"],
        )


@dataclass(frozen=True)
class DefinitionReview:
    """§4.4.3 Rebind-Definition review record, persisted as lastDefinitionReview
    (r4 addition, closing the material finding that Rebind's review evidence
    was not actually persisted anywhere)."""

    from_digest: str
    to_digest: str
    actor: str
    updated_at: str
    reason: str

    def validate(self) -> None:
        if not is_non_empty_str(self.from_digest):
            raise AssessmentValidationError("lastDefinitionReview.fromDigest must be a non-empty string")
        if not is_non_empty_str(self.to_digest):
            raise AssessmentValidationError("lastDefinitionReview.toDigest must be a non-empty string")
        if not is_non_empty_str(self.actor):
            raise AssessmentValidationError("lastDefinitionReview.actor must be a non-empty string")
        if not is_utc_timestamp(self.updated_at):
            raise AssessmentValidationError(
                "lastDefinitionReview.updatedAt must be a UTC timestamp string"
            )
        if not is_non_empty_str(self.reason):
            raise AssessmentValidationError("lastDefinitionReview.reason must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "fromDigest": self.from_digest,
            "toDigest": self.to_digest,
            "actor": self.actor,
            "updatedAt": self.updated_at,
            "reason": self.reason,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "DefinitionReview":
        return DefinitionReview(
            from_digest=data["fromDigest"],
            to_digest=data["toDigest"],
            actor=data["actor"],
            updated_at=data["updatedAt"],
            reason=data["reason"],
        )


@dataclass
class AssessmentCollection:
    """§4.3 Collection envelope."""

    bound_definition_digest: str
    binding_revision: int
    cells: dict[str, CellRecord] = field(default_factory=dict)
    last_definition_review: Optional[DefinitionReview] = None
    schema_version: int = SUPPORTED_SCHEMA_VERSION

    def validate(self) -> None:
        if not is_strict_int(self.schema_version) or self.schema_version != SUPPORTED_SCHEMA_VERSION:
            raise AssessmentValidationError(
                f"schemaVersion must be the integer {SUPPORTED_SCHEMA_VERSION}, "
                f"got {self.schema_version!r}"
            )
        if not is_non_empty_str(self.bound_definition_digest):
            raise AssessmentValidationError("boundDefinitionDigest must be a non-empty string")
        if not is_strict_int(self.binding_revision):
            raise AssessmentValidationError(
                f"bindingRevision must be an int, not {type(self.binding_revision).__name__} "
                f"({self.binding_revision!r})"
            )
        if self.binding_revision < 0:
            raise AssessmentValidationError("bindingRevision must be non-negative")
        if not isinstance(self.cells, dict):
            raise AssessmentValidationError("cells must be a mapping of cell key to CellRecord")
        for key, cell in self.cells.items():
            if not is_non_empty_str(key):
                raise AssessmentValidationError(f"cell key {key!r} must be a non-empty string")
            cell.validate(key)
        if self.last_definition_review is not None:
            self.last_definition_review.validate()
        self._validate_binding_consistency()

    def _validate_binding_consistency(self) -> None:
        """r6 load-time invariant (§4.3, §7.2 current-authority exactness):
        lastDefinitionReview must not silently drift from what bindingRevision
        implies."""
        if self.binding_revision == 0:
            if self.last_definition_review is not None:
                raise AssessmentValidationError(
                    "bindingRevision == 0 requires lastDefinitionReview to be null "
                    "(initial binding has no review yet)"
                )
        else:
            if self.last_definition_review is None:
                raise AssessmentValidationError(
                    "bindingRevision > 0 requires lastDefinitionReview to be present"
                )
            if self.last_definition_review.to_digest != self.bound_definition_digest:
                raise AssessmentValidationError(
                    "lastDefinitionReview.toDigest must equal boundDefinitionDigest"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": self.schema_version,
            "boundDefinitionDigest": self.bound_definition_digest,
            "bindingRevision": self.binding_revision,
            "lastDefinitionReview": (
                self.last_definition_review.to_dict()
                if self.last_definition_review is not None
                else None
            ),
            "cells": {key: cell.to_dict() for key, cell in self.cells.items()},
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "AssessmentCollection":
        review_data = data.get("lastDefinitionReview")
        return AssessmentCollection(
            schema_version=data["schemaVersion"],
            bound_definition_digest=data["boundDefinitionDigest"],
            binding_revision=data["bindingRevision"],
            last_definition_review=(
                DefinitionReview.from_dict(review_data) if review_data is not None else None
            ),
            cells={
                key: CellRecord.from_dict(value) for key, value in data["cells"].items()
            },
        )

    @staticmethod
    def initial(definition_digest: str) -> "AssessmentCollection":
        """The state a brand-new instance starts from: bound to whatever the
        Definition Adapter currently reports, revision 0, no review yet."""
        return AssessmentCollection(
            bound_definition_digest=definition_digest,
            binding_revision=0,
            cells={},
            last_definition_review=None,
        )
