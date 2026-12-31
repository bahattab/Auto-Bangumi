"""Masking and restoring secret fields in plugin config.

Plugins declare secret fields with ``ab_sdk.secret_field()`` (a ``secret`` flag in the
JSON Schema, or ``format: password`` / ``writeOnly``). Read APIs return a mask; write
APIs restore the saved value when they receive the mask, like /config does for
password fields.

Secret fields may sit in nested objects, object arrays and dict values. Array rows
have no stable id, so restore first matches returned rows to saved rows by "identical
after masking"; deleting or reordering rows therefore never crosses passwords.
"""

from typing import Any

MASK = "********"


# Without a schema (plugin code not loaded in this process) secret fields cannot be
# told apart, so every string is treated as secret
_ALL: dict[str, Any] = {"secret": True}
_MISSING = object()


def _branches(schema: dict[str, Any], root: dict[str, Any]) -> list[dict[str, Any]]:
    """Candidate branches after expanding $ref, anyOf / oneOf (e.g. ``Server | None``).

    The outer node is kept too: ``secret_field()`` marks sit outside anyOf / $ref.
    """
    nodes = [schema]
    while "$ref" in schema:
        schema = root["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
        nodes.append(schema)
    subs = schema.get("anyOf", []) + schema.get("oneOf", [])
    return nodes + [b for s in subs for b in _branches(s, root)]


def _is_secret(branches: list[dict[str, Any]]) -> bool:
    return any(
        b.get("secret") or b.get("writeOnly") or b.get("format") == "password"
        for b in branches
    )


def _union(branches: list[dict[str, Any]], subs: list[Any]) -> dict[str, Any]:
    # If a container is secret, its elements / dict values / nested fields are too
    return {
        "anyOf": [s for s in subs if isinstance(s, dict)],
        "secret": _is_secret(branches),
    }


def _child(branches: list[dict[str, Any]], key: str) -> dict[str, Any]:
    subs = [
        b.get("properties", {}).get(key, b.get("additionalProperties"))
        for b in branches
    ]
    return _union(branches, subs)


def _items(branches: list[dict[str, Any]]) -> dict[str, Any]:
    return _union(branches, [b.get("items") for b in branches])


def _mask(value: Any, schema: dict[str, Any], root: dict[str, Any]) -> Any:
    branches = _branches(schema, root)
    if isinstance(value, str):
        return MASK if value and _is_secret(branches) else value
    if isinstance(value, dict):
        return {k: _mask(v, _child(branches, k), root) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v, _items(branches), root) for v in value]
    return value


def _restore(
    value: Any, current: Any, schema: dict[str, Any], root: dict[str, Any]
) -> Any:
    """Return the restored value; ``_MISSING`` (drop) if a mask has no saved value."""
    branches = _branches(schema, root)
    if isinstance(value, str):
        if value == MASK and _is_secret(branches):
            return current if isinstance(current, str) else _MISSING
        return value
    if isinstance(value, dict):
        saved = current if isinstance(current, dict) else {}
        restored = {
            k: _restore(v, saved.get(k), _child(branches, k), root)
            for k, v in value.items()
        }
        return {k: v for k, v in restored.items() if v is not _MISSING}
    if isinstance(value, list):
        saved_rows = current if isinstance(current, list) else []
        item = _items(branches)
        masked = [_mask(c, item, root) for c in saved_rows]
        rows: list[Any] = []
        for i, row in enumerate(value):
            if i < len(masked) and masked[i] == row:
                j = i
            elif row in masked:
                j = masked.index(row)
            elif len(value) == len(saved_rows):
                j = i  # row content changed and row count same: match by position
            else:
                j = -1  # cannot tell which row: drop the mask over crossing passwords
            r = _restore(row, saved_rows[j] if j >= 0 else None, item, root)
            if r is not _MISSING:
                rows.append(r)
        return rows
    return value


def mask_options(
    options: dict[str, Any], schema: dict[str, Any] | None
) -> dict[str, Any]:
    return _mask(options, _ALL if schema is None else schema, schema or _ALL)


def restore_options(
    incoming: dict[str, Any], current: dict[str, Any], schema: dict[str, Any] | None
) -> dict[str, Any]:
    return _restore(
        incoming, current, _ALL if schema is None else schema, schema or _ALL
    )
