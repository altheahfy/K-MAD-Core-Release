"""Definition Adapter contract and shape validation.

Reviewed Design §4.1 (Definition Adapter Output Contract) and §4.2
(Definition Shape検証).

Design decision this module exists to protect (§2 "最重要の設計判断"):
Matrix definition *parsing* is never Core's responsibility. AI_WORKSPACE and
the Investment Analysis system already parse their own Markdown definitions
with different, incompatible grammars, for legitimate taxonomy-specific
reasons (presence or absence of non-Cell intersections). Core only validates
the *shape* of whatever a product's own Definition Adapter produces.

Repair (Codex Independent Implementation Review, narrow repair):
`validate_shape()` now checks declared field *types* (definitionDigest,
element/process id and name, cell key/elementId/processId/title), not just
uniqueness and reference integrity. `Cell.content` remains opaque -- no type
is enforced on it, by design.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from .validation import is_non_empty_str


@dataclass(frozen=True)
class Element:
    id: str
    name: str


@dataclass(frozen=True)
class Process:
    id: str
    name: str


@dataclass(frozen=True)
class Cell:
    key: str
    element_id: str
    process_id: str
    title: str
    content: Any = None  # opaque to Core; instance-defined


@dataclass(frozen=True)
class Definition:
    """Output of an instance-supplied Definition Adapter (§4.1)."""

    definition_digest: str
    elements: Sequence[Element]
    processes: Sequence[Process]
    cells: Sequence[Cell]


class DefinitionAdapter(Protocol):
    """Instance-supplied. Core never parses Markdown or any other source
    format itself.

    Used with an established instance (a stateRoot holding
    instance-established.json, see instance.py), the adapter must also have
    the string attributes ``definition_source`` and ``component_id``."""

    def load(self) -> Definition: ...


def make_cell_key(element_id: str, process_id: str) -> str:
    return f"{element_id}×{process_id}"


class DefinitionShapeError(ValueError):
    """Raised when a Definition Adapter's output violates §4.2 shape rules."""


def validate_shape(definition: Definition) -> None:
    """§4.2 Definition Shape検証.

    Deliberately does NOT assert a fixed element or process count. "8
    elements x 6 processes" was a coincidence shared by the two real
    instances this contract was derived from, not a Core rule (§2, §11).
    """
    if not is_non_empty_str(definition.definition_digest):
        raise DefinitionShapeError(
            f"definitionDigest must be a non-empty string, got {definition.definition_digest!r}"
        )

    if not definition.elements:
        raise DefinitionShapeError("elements must be non-empty")
    if not definition.processes:
        raise DefinitionShapeError("processes must be non-empty")
    if not definition.cells:
        raise DefinitionShapeError("cells must be non-empty")

    element_ids: list[str] = []
    for element in definition.elements:
        if not is_non_empty_str(element.id):
            raise DefinitionShapeError(f"element id must be a non-empty string, got {element.id!r}")
        if not isinstance(element.name, str):
            raise DefinitionShapeError(f"element {element.id!r}: name must be a string")
        element_ids.append(element.id)
    if len(set(element_ids)) != len(element_ids):
        raise DefinitionShapeError("duplicate element id")

    process_ids: list[str] = []
    for process in definition.processes:
        if not is_non_empty_str(process.id):
            raise DefinitionShapeError(f"process id must be a non-empty string, got {process.id!r}")
        if not isinstance(process.name, str):
            raise DefinitionShapeError(f"process {process.id!r}: name must be a string")
        process_ids.append(process.id)
    if len(set(process_ids)) != len(process_ids):
        raise DefinitionShapeError("duplicate process id")

    element_id_set = set(element_ids)
    process_id_set = set(process_ids)

    seen_keys: set[str] = set()
    for cell in definition.cells:
        if not is_non_empty_str(cell.key):
            raise DefinitionShapeError(f"cell key must be a non-empty string, got {cell.key!r}")
        if not is_non_empty_str(cell.element_id):
            raise DefinitionShapeError(f"cell {cell.key!r}: elementId must be a non-empty string")
        if not is_non_empty_str(cell.process_id):
            raise DefinitionShapeError(f"cell {cell.key!r}: processId must be a non-empty string")
        if not isinstance(cell.title, str):
            raise DefinitionShapeError(f"cell {cell.key!r}: title must be a string")
        # cell.content is opaque to Core; no type is enforced on it.

        if cell.element_id not in element_id_set:
            raise DefinitionShapeError(
                f"cell {cell.key!r} references unknown element_id {cell.element_id!r}"
            )
        if cell.process_id not in process_id_set:
            raise DefinitionShapeError(
                f"cell {cell.key!r} references unknown process_id {cell.process_id!r}"
            )
        expected_key = make_cell_key(cell.element_id, cell.process_id)
        if cell.key != expected_key:
            raise DefinitionShapeError(
                f"cell key {cell.key!r} does not match element_id/process_id "
                f"(expected {expected_key!r})"
            )
        if cell.key in seen_keys:
            raise DefinitionShapeError(f"duplicate cell key {cell.key!r}")
        seen_keys.add(cell.key)
