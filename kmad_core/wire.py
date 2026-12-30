"""Product-neutral value encoding for the r0.3 cognition wire contract."""
from __future__ import annotations

import json
import math
from dataclasses import fields, is_dataclass
from typing import Any


class UnsupportedContent(ValueError):
    pass


def encode_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def decode_json(raw: bytes) -> Any:
    """Match the canonical UTF-8 reader; never autodetect bytes encodings."""
    text = raw.decode("utf-8", errors="strict")
    if text.startswith("\ufeff"):
        raise ValueError("UTF-8 BOM is not supported")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def constant(_):
        raise ValueError("nonfinite JSON token")

    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("nonfinite JSON number")
        return value

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                      parse_float=finite_float)


def content_value(value: Any) -> dict:
    """Detach values without repr fallbacks, custom iterators or deepcopy hooks."""
    active = set()

    def visit(item, depth):
        if depth > 64:
            raise UnsupportedContent("content nesting exceeds 64")
        kind = type(item)
        if item is None:
            return {"kind": "null"}
        if kind is bool:
            return {"kind": "bool", "value": item}
        if kind is int:
            try:
                return {"kind": "int", "value": str(item)}
            except ValueError as exc:
                raise UnsupportedContent("integer cannot be encoded") from exc
        if kind is float:
            if not math.isfinite(item):
                raise UnsupportedContent("nonfinite content")
            return {"kind": "float", "value": item}
        if kind is str:
            return {"kind": "string", "value": item}
        dataclass_value = not isinstance(item, type) and is_dataclass(item)
        if kind not in (list, tuple, dict) and not dataclass_value:
            raise UnsupportedContent("unsupported content type")
        identity = id(item)
        if identity in active:
            raise UnsupportedContent("cyclic content")
        active.add(identity)
        try:
            if kind in (list, tuple):
                return {"kind": "list" if kind is list else "tuple",
                        "items": [visit(v, depth + 1) for v in item]}
            if kind is dict:
                if any(type(k) is not str for k in item):
                    raise UnsupportedContent("content dictionary keys must be strings")
                return {"kind": "dict", "entries":
                        [[k, visit(v, depth + 1)] for k, v in item.items()]}
            return {"kind": "dataclass",
                    "type": type(item).__module__ + "." + type(item).__qualname__,
                    "fields": [[f.name, visit(getattr(item, f.name), depth + 1)]
                               for f in fields(item)]}
        finally:
            active.remove(identity)

    try:
        result = visit(value, 0)
        encode_json(result)
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, UnsupportedContent):
            raise
        raise UnsupportedContent("content cannot be encoded") from exc


def error_payload(code: str, message: str) -> dict:
    return {"schemaVersion": 1, "currentness": "ERROR", "identity": None,
            "definition": None, "assessment": None, "binding": None,
            "error": {"code": code, "message": message}}
