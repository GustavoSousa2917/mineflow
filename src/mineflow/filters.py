"""Provider-independent predicates over normalized records."""

import math
import operator
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from types import MappingProxyType
from typing import TypeAlias, TypeGuard, cast

from ._identifiers import _is_public_identifier
from .errors import InvalidRequestError

RecordFilter: TypeAlias = Mapping[str, object] | Callable[[Mapping[str, object]], bool]

_MAX_DEPTH = 8
_MAX_NODES = 64
_TEXT = {
    "startswith": str.startswith,
    "endswith": str.endswith,
    "contains": operator.contains,
}
_ORDER = {"lt": operator.lt, "lte": operator.le, "gt": operator.gt, "gte": operator.ge}
_TEMPORAL = {
    "before": operator.lt,
    "after": operator.gt,
    "at_or_before": operator.le,
    "at_or_after": operator.ge,
}
_URL_USERINFO = re.compile(r"://[^/\s?#]*@|(?:^|[\s(])//[^/\s?#]*@")
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.(?P<fraction>[0-9]{1,6}))?(?P<offset>Z|[+-][0-9]{2}:[0-5][0-9])"
)


def _number(value: object) -> TypeGuard[int | float]:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _scalar(value: object) -> bool:
    return value is None or type(value) in (str, bool) or _number(value)


def _timestamp(value: object) -> datetime | None:
    if type(value) is not str or len(value) > 32:
        return None
    match = _TIMESTAMP.fullmatch(value)
    if match is None:
        return None
    fraction = match.group("fraction")
    offset = match.group("offset")
    fraction_text = "." + fraction.ljust(6, "0") if fraction else ""
    try:
        instant = datetime.fromisoformat(
            value[:19] + fraction_text + ("+00:00" if offset == "Z" else offset)
        )
        return instant.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _normalize(expression: object) -> Mapping[str, object]:
    """Validate the entire tree and freeze a public snapshot of its parameters."""
    remaining = _MAX_NODES
    active: set[int] = set()

    def visit(node: object, depth: int) -> Mapping[str, object]:
        nonlocal remaining
        if depth > _MAX_DEPTH or remaining == 0:
            raise InvalidRequestError("Filter exceeds the depth or node limit.")
        if not isinstance(node, Mapping) or not 2 <= len(node) <= 3:
            raise InvalidRequestError("Expected a filter expression mapping.")
        if id(node) in active:
            raise InvalidRequestError("Filter expressions must be acyclic.")
        remaining -= 1
        op = node.get("op")
        if type(op) is not str:
            raise InvalidRequestError("Expected a filter operator.")
        if op in ("and", "or", "not"):
            children = node.get("args")
            if (
                set(node) != {"op", "args"}
                or not isinstance(children, (list, tuple))
                or not 1 <= len(children) <= remaining
                or (op == "not" and len(children) != 1)
            ):
                raise InvalidRequestError(
                    "Invalid number or shape of logical operands."
                )
            active.add(id(node))
            try:
                return MappingProxyType(
                    {
                        "op": op,
                        "args": tuple(visit(child, depth + 1) for child in children),
                    }
                )
            finally:
                active.remove(id(node))

        field = node.get("field")
        if (
            set(node) != {"op", "field", "value"}
            or type(field) is not str
            or not _is_public_identifier(field)
            or _URL_USERINFO.search(field)
        ):
            raise InvalidRequestError("Expected a field and a value for the filter.")
        value = node["value"]
        if op in _TEXT:
            valid = type(value) is str
        elif op in _ORDER:
            valid = type(value) is str or _number(value)
        elif op in _TEMPORAL:
            valid = _timestamp(value) is not None
        elif op in ("eq", "ne"):
            valid = _scalar(value)
        else:
            raise InvalidRequestError("Unknown filter operator.")
        if not valid:
            raise InvalidRequestError("Invalid value for the filter operator.")
        if isinstance(value, str) and ("://" in value or value.startswith("//")):
            if not _is_public_identifier(value) or _URL_USERINFO.search(value):
                raise InvalidRequestError("Filter operands must be public values.")
        return MappingProxyType({"op": op, "field": field, "value": value})

    return visit(expression, 1)


def _matches(expression: RecordFilter, record: Mapping[str, object]) -> bool:
    if callable(expression):
        decision = expression(MappingProxyType(record))
        if type(decision) is not bool:
            raise TypeError("A custom filter must return bool.")
        return decision

    op = cast(str, expression["op"])
    if op in ("and", "or", "not"):
        children = cast(tuple[Mapping[str, object], ...], expression["args"])
        decisions = (_matches(child, record) for child in children)
        if op == "not":
            return not next(decisions)
        return all(decisions) if op == "and" else any(decisions)

    field = cast(str, expression["field"])
    if field not in record:
        return False
    actual, expected = record[field], expression["value"]
    if op in ("eq", "ne"):
        if not _scalar(actual):
            return False
        comparable = type(actual) is type(expected) or (
            _number(actual) and _number(expected)
        )
        equal = comparable and actual == expected
        return equal if op == "eq" else not equal
    if op in _TEXT:
        return type(actual) is str and _TEXT[op](actual, cast(str, expected))
    if op in _ORDER:
        comparable = (type(actual) is str and type(expected) is str) or (
            _number(actual) and _number(expected)
        )
        return comparable and _ORDER[op](actual, expected)

    actual_time = _timestamp(actual)
    expected_time = _timestamp(expected)
    assert expected_time is not None
    return actual_time is not None and _TEMPORAL[op](actual_time, expected_time)
