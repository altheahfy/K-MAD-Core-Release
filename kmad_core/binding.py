"""Definition Change Integrity Contract.

Reviewed Design §4.4: distinguishes two failure modes when a Definition
changes underneath an Assessment Collection --

- shape mismatch (Cells added/removed) -> DEFINITION_SHAPE_MIGRATION_REQUIRED,
  not auto-resolved in v1, resolved only by offline maintenance (§4.4.2).
- meaning mismatch (same Cells, digest changed) -> DEFINITION_REVIEW_REQUIRED,
  resolved by a Rebind-Definition operation whose preconditions Core verifies
  exactly, never trusting the request's own claims (§4.4.3, hardened through
  r3-r6 review).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .assessments import AssessmentCollection, DefinitionReview
from .definitions import Definition
from .validation import is_strict_int


class MismatchKind(Enum):
    NONE = "none"
    SHAPE_MISMATCH = "DEFINITION_SHAPE_MIGRATION_REQUIRED"
    MEANING_MISMATCH = "DEFINITION_REVIEW_REQUIRED"


class ShapeMigrationRequiredError(RuntimeError):
    """§4.4.2: raised when a normal Cell Assessment mutation is attempted
    while the Definition's cell key set differs from the Collection's.
    Resolution is offline maintenance outside this API, never an automatic
    Core mechanism."""


class RebindRejectedError(RuntimeError):
    """§4.4.3: raised when a Rebind-Definition request fails any precondition.
    No partial mutation occurs."""


def classify_mismatch(definition: Definition, collection: AssessmentCollection) -> MismatchKind:
    """§4.4.1: classify a Definition against a Collection's current state."""
    definition_keys = {cell.key for cell in definition.cells}
    collection_keys = set(collection.cells.keys())
    if definition_keys != collection_keys:
        return MismatchKind.SHAPE_MISMATCH
    if collection.bound_definition_digest != definition.definition_digest:
        return MismatchKind.MEANING_MISMATCH
    return MismatchKind.NONE


def assert_mutation_allowed(mismatch: MismatchKind) -> None:
    """§4.4.2 / §4.4.3 mutation policy for normal Cell writes (§4.3 Write).

    SHAPE_MISMATCH forbids all normal Cell mutation. MEANING_MISMATCH (or no
    mismatch at all) permits it -- Assessment writes stay available during
    DEFINITION_REVIEW_REQUIRED so Operators/AI can update affected Cells
    ahead of a Rebind (§4.4.3 case (b)).
    """
    if mismatch is MismatchKind.SHAPE_MISMATCH:
        raise ShapeMigrationRequiredError(
            "DEFINITION_SHAPE_MIGRATION_REQUIRED: the Definition's cell key set "
            "no longer matches this Collection. Resolve via offline maintenance "
            "(§4.4.2), not through the normal mutation API."
        )


@dataclass(frozen=True)
class RebindRequest:
    from_digest: str
    to_digest: str
    actor: str
    updated_at: str
    reason: str
    expected_binding_revision: int

    def __post_init__(self) -> None:
        if not self.actor:
            raise RebindRejectedError("actor is required")
        if not self.reason:
            raise RebindRejectedError("reason is required")
        # Codex Independent Repair Verification (material finding): a plain
        # `==` comparison against bindingRevision would accept bool (False
        # == 0, True == 1) or float (1.0 == 1) as if they were an exact
        # integer match. expectedBindingRevision must be a real int.
        if not is_strict_int(self.expected_binding_revision):
            raise RebindRejectedError(
                "expectedBindingRevision must be an int, not "
                f"{type(self.expected_binding_revision).__name__} "
                f"({self.expected_binding_revision!r})"
            )
        if self.expected_binding_revision < 0:
            raise RebindRejectedError("expectedBindingRevision must be non-negative")


def rebind(
    definition: Definition,
    collection: AssessmentCollection,
    request: RebindRequest,
) -> AssessmentCollection:
    """§4.4.3 Rebind-Definition.

    Verifies every precondition against Core's own freshly-observed state --
    never trusts the request's fromDigest/toDigest claims. Rejects shape
    mismatches (must be resolved offline first) and no-op Rebinds (r6: a
    Rebind attempted when the Definition is already current, which would
    otherwise let bindingRevision spin forward and overwrite the one
    lastDefinitionReview slot with a meaningless entry).

    On success, returns a *new* AssessmentCollection with
    boundDefinitionDigest, bindingRevision, and lastDefinitionReview updated
    together (conceptually one atomic write, §4.3/§4.4.3 step 6); individual
    Cell records are untouched.
    """
    mismatch = classify_mismatch(definition, collection)

    if mismatch is MismatchKind.SHAPE_MISMATCH:
        raise RebindRejectedError(
            "cell key sets do not match the current Definition; resolve the "
            "shape mismatch via offline maintenance before attempting Rebind (§4.4.2)"
        )
    if mismatch is MismatchKind.NONE:
        raise RebindRejectedError(
            "no-op Rebind rejected: boundDefinitionDigest already equals the "
            "current definitionDigest (r6)"
        )

    # mismatch is MEANING_MISMATCH from this point on.
    if request.from_digest != collection.bound_definition_digest:
        raise RebindRejectedError("fromDigest does not match the current boundDefinitionDigest")
    if request.to_digest != definition.definition_digest:
        raise RebindRejectedError(
            "toDigest does not match the definitionDigest Core just recomputed "
            "from the Definition Adapter"
        )
    if request.expected_binding_revision != collection.binding_revision:
        raise RebindRejectedError(
            "expectedBindingRevision does not match the current bindingRevision"
        )

    new_review = DefinitionReview(
        from_digest=request.from_digest,
        to_digest=request.to_digest,
        actor=request.actor,
        updated_at=request.updated_at,
        reason=request.reason,
    )
    return AssessmentCollection(
        schema_version=collection.schema_version,
        bound_definition_digest=request.to_digest,
        binding_revision=collection.binding_revision + 1,
        cells=collection.cells,
        last_definition_review=new_review,
    )
