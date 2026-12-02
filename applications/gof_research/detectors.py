"""Static structural hints. Never import or evaluate repository source."""

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class Signal:
    pattern: str
    component: str
    lines: tuple[int, ...]


def _self_field(node):
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if node.value.id == "self":
            return node.attr
    return None


def _methods(cls):
    return [
        node
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.args.args
        and node.args.args[0].arg == "self"
    ]


def observer_signals(tree):
    """Find a class storing listeners and calling update on the same collection."""
    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        collections = {
            field
            for method in _methods(cls)
            if method.name == "__init__"
            for stmt in method.body
            if isinstance(stmt, ast.Assign)
            and isinstance(stmt.value, ast.List)
            and not stmt.value.elts
            for target in stmt.targets
            if (field := _self_field(target))
        }
        registrations = {}
        dispatches = {}
        for method in _methods(cls):
            args = {arg.arg for arg in method.args.args[1:]}
            # Immediate statements only. Nested functions and unreachable blocks
            # must not be mistaken for registration or notification.
            for stmt in method.body:
                if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                    call = stmt.value
                    if (
                        isinstance(call.func, ast.Attribute)
                        and call.func.attr == "append"
                        and (field := _self_field(call.func.value))
                        and len(call.args) == 1
                        and isinstance(call.args[0], ast.Name)
                        and call.args[0].id in args
                    ):
                        registrations[field] = (method.name, stmt.lineno)
                if not isinstance(stmt, ast.For) or not isinstance(
                    stmt.target, ast.Name
                ):
                    continue
                field = _self_field(stmt.iter)
                if field and any(
                    isinstance(item, ast.Expr)
                    and isinstance(item.value, ast.Call)
                    and isinstance(item.value.func, ast.Attribute)
                    and item.value.func.attr == "update"
                    and isinstance(item.value.func.value, ast.Name)
                    and item.value.func.value.id == stmt.target.id
                    for item in stmt.body
                ):
                    dispatches[field] = (method.name, stmt.lineno)
        for field in sorted(collections & registrations.keys() & dispatches.keys()):
            register, line1 = registrations[field]
            dispatch, line2 = dispatches[field]
            if register != dispatch:
                yield Signal("Observer", f"{cls.name}.{field}", (line1, line2))


def analyze(snapshot, detectors):
    if not snapshot:
        return None
    if snapshot["state"] == "not_present":
        return {}
    if snapshot["state"] != "available" or snapshot.get("kind") != "file":
        return None
    content = snapshot.get("content")
    if not isinstance(content, str):
        return None
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError, RecursionError):
        return None
    return {
        (signal.pattern, signal.component): signal.lines
        for detector in detectors
        for signal in detector(tree)
    }
