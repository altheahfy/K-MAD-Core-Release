"""Read-only observational coherence. No writer coordination or snapshot claim."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from .assessments import AssessmentCollection, SUPPORTED_SCHEMA_VERSION
from .binding import classify_mismatch, MismatchKind
from .definitions import Definition, Element, Process, Cell, validate_shape
from .instance import (validate_instance_binding, validate_instance_sentinel,
                       RECORD_FILENAME, SENTINEL_FILENAME)
from .persistence import assert_known_schema_version, SchemaVersionError
from .wire import (content_value, encode_json, decode_json, error_payload,
                   UnsupportedContent)

MAX_ATTEMPTS = 3


class ReadFailure(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Observation:
    """Only immutable bytes survive a collect; equality includes raw file bytes."""
    sentinel: bytes
    record: bytes
    adapter: bytes
    definition: bytes
    assessment: bytes
    collection: bytes
    mismatch: str


@dataclass(frozen=True)
class ReadResult:
    status: int
    body: bytes


def _identity(root, instance_id, adapter):
    try:
        # Preserve _classify ordering: sentinel before record; never accept legacy.
        try:
            sentinel = (root / SENTINEL_FILENAME).read_bytes()
        except FileNotFoundError as exc:
            raise ReadFailure("INSTANCE_INVALID") from exc
        data = decode_json(sentinel)
        if not isinstance(data, dict):
            raise ValueError("sentinel object required")
        validate_instance_sentinel(data, root / SENTINEL_FILENAME)
        try:
            record = (root / RECORD_FILENAME).read_bytes()
        except FileNotFoundError as exc:
            raise ReadFailure("INSTANCE_INVALID") from exc
        parsed = decode_json(record)
        source = getattr(adapter, "definition_source", None)
        component = getattr(adapter, "component_id", None)
        pair = SimpleNamespace(definition_source=source, component_id=component)
        validate_instance_binding(parsed, instance_id, definition_adapter=pair)
        return sentinel, record, encode_json([source, component])
    except ReadFailure:
        raise
    except SchemaVersionError as exc:
        raise ReadFailure("UNSUPPORTED_SCHEMA") from exc
    except OSError as exc:
        raise ReadFailure("INPUT_UNAVAILABLE") from exc
    except (ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        raise ReadFailure("INSTANCE_INVALID") from exc


def _definition_from_wire(data):
    return Definition(
        data["definitionDigest"],
        tuple(Element(**e) for e in data["elements"]),
        tuple(Process(**p) for p in data["processes"]),
        tuple(Cell(c["key"], c["elementId"], c["processId"], c["title"], c["content"])
              for c in data["cells"]))


def _load_definition(adapter):
    try:
        original = adapter.load()
        data = {
            "definitionDigest": original.definition_digest,
            "elements": [{"id": e.id, "name": e.name} for e in original.elements],
            "processes": [{"id": p.id, "name": p.name} for p in original.processes],
            "cells": [{"key": c.key, "elementId": c.element_id,
                       "processId": c.process_id, "title": c.title,
                       "content": content_value(c.content)} for c in original.cells],
        }
        # Detach before validation/binding. Never retain provider-owned containers.
        frozen = encode_json(data)
        detached = _definition_from_wire(decode_json(frozen))
        validate_shape(detached)
        return frozen, detached
    except UnsupportedContent as exc:
        raise ReadFailure("UNSUPPORTED_CONTENT") from exc
    except Exception as exc:
        raise ReadFailure("INVALID_DEFINITION") from exc


def _decode_collection(raw):
    data = decode_json(raw)
    if not isinstance(data, dict):
        raise ValueError("collection object required")
    assert_known_schema_version(data, SUPPORTED_SCHEMA_VERSION, Path("assessments.json"))
    collection = AssessmentCollection.from_dict(data)
    collection.validate()
    return collection


def collect(root: Path, instance_id: str, adapter) -> Observation:
    from .project_revision import document_for, guard, current, source_definition
    _identity(root, instance_id, adapter)  # Preserve fail-close error classification before dispatch.
    d = document_for(root, instance_id, adapter)
    if d is not None:
        with guard(d):
            d._load()
            if d.document['schemaVersion'] in (2, 3):
                before = _identity(root, instance_id, adapter)
                state = current(d)
                class FrozenAdapter:
                    def load(self): return source_definition(state['source'])
                definition_bytes, definition = _load_definition(FrozenAdapter())
                raw = encode_json(state['assessments'])
                collection = _decode_collection(raw)
                if before != _identity(root, instance_id, adapter): raise ReadFailure('UNSTABLE_INPUT')
                return Observation(*before, definition_bytes, raw, encode_json(collection.to_dict()),
                                   classify_mismatch(definition, collection).value)
            return _collect_legacy(root, instance_id, adapter)
    return _collect_legacy(root, instance_id, adapter)


def _collect_legacy(root, instance_id, adapter):
    before = _identity(root, instance_id, adapter)
    definition_bytes, definition = _load_definition(adapter)
    try:
        raw = (root / "assessments.json").read_bytes()
        collection = _decode_collection(raw)
        frozen_collection = encode_json(collection.to_dict())
    except SchemaVersionError as exc:
        raise ReadFailure("UNSUPPORTED_SCHEMA") from exc
    except OSError as exc:
        raise ReadFailure("INPUT_UNAVAILABLE") from exc
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ReadFailure("INVALID_STATE") from exc
    after = _identity(root, instance_id, adapter)
    if before != after:
        raise ReadFailure("UNSTABLE_INPUT")
    return Observation(*before, definition_bytes, raw, frozen_collection,
                       classify_mismatch(definition, collection).value)


def _response(observation: Observation, instance_id: str) -> ReadResult:
    # Pure revalidation; no live reads, provider metadata or getters here.
    identity = decode_json(observation.record)
    validate_instance_sentinel(decode_json(observation.sentinel), Path(SENTINEL_FILENAME))
    source, component = decode_json(observation.adapter)
    validate_instance_binding(identity, instance_id, definition_adapter=SimpleNamespace(
        definition_source=source, component_id=component))
    definition_data = decode_json(observation.definition)
    definition = _definition_from_wire(definition_data)
    validate_shape(definition)
    collection = _decode_collection(observation.assessment)
    if encode_json(collection.to_dict()) != observation.collection:
        raise ReadFailure("INVALID_STATE")
    mismatch = classify_mismatch(definition, collection).value
    if mismatch != observation.mismatch:
        raise ReadFailure("UNSTABLE_INPUT")
    current = mismatch == MismatchKind.NONE.value
    body = {
        "schemaVersion": 1, "currentness": "CURRENT" if current else "NON_CURRENT",
        "identity": identity, "definition": definition_data,
        "assessment": decode_json(observation.collection),
        "binding": {"mismatch": mismatch, "definitionDigest": definition.definition_digest,
                    "boundDefinitionDigest": collection.bound_definition_digest,
                    "bindingRevision": collection.binding_revision},
        "error": None if current else {"code": mismatch, "message": "Definition binding is not current"},
    }
    return ReadResult(200 if current else 409, encode_json(body))


def read_cognition(root: Path, instance_id: str, adapter) -> ReadResult:
    last = "UNSTABLE_INPUT"
    for _ in range(MAX_ATTEMPTS):
        try:
            first = collect(Path(root), instance_id, adapter)
            second = collect(Path(root), instance_id, adapter)
            if first != second:
                raise ReadFailure("UNSTABLE_INPUT")
            return _response(second, instance_id)
        except ReadFailure as exc:
            last = exc.code
        except Exception:
            return ReadResult(500, encode_json(error_payload(
                "INTERNAL_ERROR", "Cognition read failed")))
    return ReadResult(503, encode_json(error_payload(last, "Canonical input could not be validated")))
