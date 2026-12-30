"""Pure exact-basis semantics shared by Governor and Project adapters."""
import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    allow_nan=False).encode('utf-8')).hexdigest()


def basis_digest(outcome, plan, acceptance, tests):
    return digest(dict(boundOutcome=outcome, plan=plan, acceptanceCriteria=acceptance, testPlan=tests))
