"""Matrix and Panel stores: the layer that wires the domain contracts
(definitions, assessments, binding, panel) to disk (persistence) under one
instance's stateRoot.

This is what a host (an HTTP server, a CLI, a test) actually calls. It is
where §4.3's Read/Write and §4.4's Rebind operations become real file I/O.
"""

from __future__ import annotations

from pathlib import Path

from .assessments import (
    SUPPORTED_SCHEMA_VERSION as ASSESSMENT_SCHEMA_VERSION,
)
from .assessments import AssessmentCollection, CellRecord
from .binding import (
    MismatchKind,
    RebindRequest,
    assert_mutation_allowed,
    classify_mismatch,
)
from .binding import rebind as apply_rebind
from .definitions import Definition, DefinitionAdapter, validate_shape
from .instance import verify_instance
from .panel import PanelRecord
from .panel import SUPPORTED_SCHEMA_VERSION as PANEL_SCHEMA_VERSION
from .panel import InstancePanelValidator
from .persistence import (
    OptimisticConcurrencyError,
    assert_known_schema_version,
    read_json,
    write_json_atomically,
)
from .validation import is_strict_int


def _assert_valid_expected_revision(value: object, label: str) -> None:
    """Codex Independent Repair Verification (material finding): a plain
    `==` comparison against a current revision would accept bool (False ==
    0, True == 1) or float (1.0 == 1) as if they were an exact integer
    match. Every expected-revision input must be checked as a real,
    non-negative int *before* it is compared against canonical state."""
    if not is_strict_int(value):
        raise OptimisticConcurrencyError(
            f"{label} must be an int, not {type(value).__name__} ({value!r})"
        )
    if value < 0:
        raise OptimisticConcurrencyError(f"{label} must be non-negative")


class MatrixPayload:
    """Convenience bundle returned by MatrixStore.get_payload()."""

    def __init__(self, definition: Definition, collection: AssessmentCollection, mismatch: MismatchKind):
        self.definition = definition
        self.collection = collection
        self.mismatch = mismatch


class MatrixStore:
    def __init__(self, state_root: Path, definition_adapter: DefinitionAdapter,
                 instance_id: str | None = None):
        self._state_root = Path(state_root)
        self._path = self._state_root / "assessments.json"
        self._adapter = definition_adapter
        self._instance_id = instance_id

    def _verify_instance(self) -> None:
        """First statement of every public operation (instance.py): an
        established stateRoot must match instance_id, the adapter's
        definition_source and its component_id before anything is loaded."""
        verify_instance(self._state_root, self._instance_id, definition_adapter=self._adapter)

    def _load_definition(self) -> Definition:
        definition = self._adapter.load()
        validate_shape(definition)
        return definition

    def _load_collection(self) -> AssessmentCollection:
        if not self._path.exists():
            raise FileNotFoundError(
                f"{self._path}: no Assessment Collection yet; call initialize() first"
            )
        data = read_json(self._path)
        assert_known_schema_version(data, ASSESSMENT_SCHEMA_VERSION, self._path)
        collection = AssessmentCollection.from_dict(data)
        collection.validate()
        return collection

    def initialize(self, actor, updated_at):
        from .project_revision import store_operation
        handled, value = store_operation(self, "initialize", actor, updated_at)
        return value if handled else self._legacy_initialize(actor, updated_at)

    def _legacy_initialize(self, actor: str, updated_at: str) -> AssessmentCollection:
        """Create a brand-new Assessment Collection bound to whatever the
        Definition Adapter currently reports, with every Cell pre-populated
        as `unassessed` (matching AI_WORKSPACE's New-AssessmentState /
        Analysis's own established practice). Refuses to overwrite an
        existing file."""
        self._verify_instance()
        if self._path.exists():
            raise FileExistsError(f"{self._path}: already initialized")
        definition = self._load_definition()
        cells = {
            cell.key: CellRecord(status="unassessed", revision=0, updated_at=updated_at, actor=actor)
            for cell in definition.cells
        }
        collection = AssessmentCollection(
            bound_definition_digest=definition.definition_digest,
            binding_revision=0,
            cells=cells,
            last_definition_review=None,
        )
        collection.validate()
        write_json_atomically(self._path, collection.to_dict())
        return collection

    def get_payload(self):
        from .project_revision import store_operation
        handled, value = store_operation(self, "get_payload")
        return value if handled else self._legacy_get_payload()

    def _legacy_get_payload(self) -> MatrixPayload:
        """§4.3 Read, merged with the live mismatch status against the
        current Definition."""
        self._verify_instance()
        definition = self._load_definition()
        collection = self._load_collection()
        mismatch = classify_mismatch(definition, collection)
        return MatrixPayload(definition=definition, collection=collection, mismatch=mismatch)

    def write_cell(self, cell_key, new_record, expected_revision):
        from .project_revision import store_operation
        handled, value = store_operation(self, "write_cell", cell_key, new_record, expected_revision)
        return value if handled else self._legacy_write_cell(cell_key, new_record, expected_revision)

    def _legacy_write_cell(
        self, cell_key: str, new_record: CellRecord, expected_revision: int
    ) -> AssessmentCollection:
        """§4.3 Write. Enforces §4.4's mutation policy (forbidden during
        DEFINITION_SHAPE_MIGRATION_REQUIRED, allowed during
        DEFINITION_REVIEW_REQUIRED) ahead of the normal revision check."""
        self._verify_instance()
        definition = self._load_definition()
        collection = self._load_collection()
        mismatch = classify_mismatch(definition, collection)
        assert_mutation_allowed(mismatch)

        defined_keys = {cell.key for cell in definition.cells}
        if cell_key not in defined_keys:
            raise KeyError(f"{cell_key!r} is not a coordinate in the current Definition")

        _assert_valid_expected_revision(expected_revision, "expectedRevision")

        current = collection.cells.get(cell_key)
        current_revision = current.revision if current is not None else 0
        if expected_revision != current_revision:
            raise OptimisticConcurrencyError(
                f"{cell_key}: expected revision {expected_revision}, current is {current_revision}"
            )

        new_record.revision = current_revision + 1
        new_record.validate(cell_key)
        collection.cells[cell_key] = new_record
        # Same validator as load-time (_load_collection), run immediately
        # before the write -- no looser semantics for writes than for reads.
        collection.validate()
        write_json_atomically(self._path, collection.to_dict())
        return collection

    def rebind(self, request):
        from .project_revision import store_operation
        handled, value = store_operation(self, "rebind", request)
        return value if handled else self._legacy_rebind(request)

    def _legacy_rebind(self, request: RebindRequest) -> AssessmentCollection:
        """§4.4.3 Rebind-Definition."""
        self._verify_instance()
        definition = self._load_definition()
        collection = self._load_collection()
        new_collection = apply_rebind(definition, collection, request)
        new_collection.validate()
        write_json_atomically(self._path, new_collection.to_dict())
        return new_collection


class PanelStore:
    def __init__(self, state_root: Path, validator: InstancePanelValidator,
                 instance_id: str | None = None):
        self._state_root = Path(state_root)
        self._path = self._state_root / "panel.json"
        self._validator = validator
        self._instance_id = instance_id

    def _verify_instance(self) -> None:
        """First statement of every public operation: an established stateRoot
        must match instance_id and the validator's component_id. PanelStore
        holds no DefinitionAdapter, so definitionSource is not compared."""
        verify_instance(self._state_root, self._instance_id, panel_validator=self._validator)

    def initialize(self, payload, actor: str, updated_at: str) -> PanelRecord:
        self._verify_instance()
        if self._path.exists():
            raise FileExistsError(f"{self._path}: already initialized")
        self._validator.validate(payload)
        record = PanelRecord(revision=1, updated_at=updated_at, actor=actor, payload=payload)
        record.validate_envelope()
        write_json_atomically(self._path, record.to_dict())
        return record

    def read(self) -> PanelRecord:
        self._verify_instance()
        data = read_json(self._path)
        assert_known_schema_version(data, PANEL_SCHEMA_VERSION, self._path)
        record = PanelRecord.from_dict(data)
        # Fail-close: a corrupted or externally-edited Panel file must never
        # be returned as current (Codex Independent Implementation Review,
        # narrow repair). Same validator used before every write, below.
        record.validate_envelope()
        return record

    def write(self, payload, actor: str, updated_at: str, expected_revision: int) -> PanelRecord:
        self._verify_instance()
        from .instance import load_instance_record
        from .project_document import ProjectDocument
        record = load_instance_record(self._state_root) if (self._state_root/'instance.json').exists() else None
        if record and record['components']['definitionAdapter'] == 'kmad.project-definition.v1':
            from . import draft_store as ds
            # Route through the selected sidecar, never the historical locator.
            source = self._state_root.parent / 'definition.json'
            d = ProjectDocument(Path(str(source.parent)[:-5]))
            from .project_revision import guard
            with guard(d):
                d._load()
                ds.need(d.document['schemaVersion'] != 3, 'NATIVE_DECISION_REQUIRED')
                return self._write_payload(payload, actor, updated_at, expected_revision)
        return self._write_payload(payload, actor, updated_at, expected_revision)

    def _write_payload(self, payload, actor, updated_at, expected_revision):
        _assert_valid_expected_revision(expected_revision, "expectedRevision")
        current = self.read()
        if expected_revision != current.revision:
            raise OptimisticConcurrencyError(
                f"expected revision {expected_revision}, current is {current.revision}"
            )
        self._validator.validate(payload)
        new_record = PanelRecord(
            revision=current.revision + 1, updated_at=updated_at, actor=actor, payload=payload
        )
        new_record.validate_envelope()
        write_json_atomically(self._path, new_record.to_dict())
        return new_record
