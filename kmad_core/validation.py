"""Strict-type primitive checks shared by the Core's canonical validators
(assessments.py, panel.py, definitions.py, persistence.py).

This is not a generic validation framework -- just the handful of primitive
checks needed because Python's normal equality/duck typing accepts more than
the Reviewed Design allows. In particular `bool` is a subclass of `int` in
Python, so `value == 1` alone would accept `True`; these helpers use
`type(value) is int` to reject that.
"""

from __future__ import annotations

from datetime import datetime


def is_strict_int(value: object) -> bool:
    """True only for actual ``int`` values. Rejects ``bool`` (a subclass of
    ``int`` in Python), ``float``, ``str``, and everything else."""
    return type(value) is int


def is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and value != ""


def is_utc_timestamp(value: object) -> bool:
    """Accepts ISO-8601 timestamps with an explicit UTC marker (a ``Z``
    suffix, or a ``+00:00``/``-00:00`` offset). Naive timestamps (no
    timezone) and non-UTC offsets are rejected."""
    if not isinstance(value, str) or not value:
        return False
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return False
    if parsed.tzinfo is None:
        return False
    offset = parsed.utcoffset()
    return offset is not None and offset.total_seconds() == 0
