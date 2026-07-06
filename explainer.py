from datetime import datetime, timezone
from models import FieldEntry, LogOperation

SYSTEM_FIELDS = {"CreatedDate", "CreatedBy", "CreatedSource", "ModifiedDate", "ModifiedBy"}
OPERATION_LABELS = {1: "Create", 2: "Update", 3: "Delete"}

# Field type constants
TYPE_DATETIME = 26
TYPE_UUID = 27


def explain_operations(ops: list[LogOperation]) -> tuple[str, list[str]]:
    if not ops:
        return "No operations found.", []

    entity_counts: dict[str, int] = {}
    for op in ops:
        entity_counts[op.entity] = entity_counts.get(op.entity, 0) + 1

    if len(entity_counts) == 1:
        entity, count = next(iter(entity_counts.items()))
        summary = f"{count} operation{'s' if count != 1 else ''} on {entity} record{'s' if count != 1 else ''}:"
    else:
        total = len(ops)
        entity_summary = ", ".join(f"{v} {k}" for k, v in entity_counts.items())
        summary = f"{total} operations ({entity_summary}):"

    lines = [f"{i + 1}. {_explain_single(op)}" for i, op in enumerate(ops)]
    return summary, lines


def _explain_single(op: LogOperation) -> str:
    entity = op.entity

    if op.operation == 1:
        return _explain_create(entity, op.fields)
    elif op.operation == 2:
        return _explain_update(entity, op.fields, op.conditions)
    elif op.operation == 3:
        return _explain_delete(entity, op.conditions)
    else:
        return f"Unknown operation ({op.operation}) on {entity}"


def _explain_create(entity: str, fields: list[FieldEntry]) -> str:
    record_id = _extract_id(fields)
    id_str = f" '{record_id}'" if record_id else ""

    data_fields = _format_fields(fields, skip_system=False, include_types=[TYPE_DATETIME])
    created_on = _extract_datetime(fields, "CreatedDate")
    created_by = _extract_short_id(fields, "CreatedBy")

    # Core fields (not system, not id)
    core = _format_fields(fields, skip_system=True)

    parts = [f"Created new {entity}{id_str}"]
    if core:
        parts.append(f": {core}")
    if created_on:
        parts.append(f", created on {created_on}")
    if created_by:
        parts.append(f" by device '{created_by}'")

    return "".join(parts)


def _explain_update(entity: str, fields: list[FieldEntry], conditions: list) -> str:
    record_id = _extract_id_from_conditions(conditions) or _extract_id(fields)
    id_str = f" '{record_id}'" if record_id else ""

    core = _format_fields(fields, skip_system=True)

    if core:
        return f"Updated {entity}{id_str}: set {core}"
    return f"Updated {entity}{id_str}"


def _explain_delete(entity: str, conditions: list) -> str:
    record_id = _extract_id_from_conditions(conditions)
    id_str = f" '{record_id}'" if record_id else ""
    return f"Deleted {entity}{id_str}"


def _format_fields(
    fields: list[FieldEntry],
    skip_system: bool = True,
    include_types: list[int] | None = None,
) -> str:
    parts = []
    for f in fields:
        if f.key.lower() in ("id",):
            continue
        if skip_system and f.key in SYSTEM_FIELDS:
            continue
        val = _format_value(f)
        parts.append(f"{f.key} = '{val}'")
    return ", ".join(parts)


def _format_value(f: FieldEntry) -> str:
    if f.value is None:
        return "null"
    val = str(f.value)
    if f.type == TYPE_DATETIME or _looks_like_iso(val):
        return _format_datetime(val)
    if f.type == TYPE_UUID or _looks_like_uuid(val):
        return val[:8]
    return val


def _format_datetime(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y at %H:%M UTC")
    except (ValueError, AttributeError):
        return value


def _extract_id(fields: list[FieldEntry]) -> str | None:
    for f in fields:
        if f.key.lower() == "id":
            return str(f.value)[:8] if f.value else None
    return None


def _extract_id_from_conditions(conditions: list) -> str | None:
    for cond in conditions:
        for f in cond.data:
            if f.key.lower() == "id" and f.value:
                return str(f.value)[:8]
    return None


def _extract_datetime(fields: list[FieldEntry], key: str) -> str | None:
    for f in fields:
        if f.key == key and f.value:
            return _format_datetime(str(f.value))
    return None


def _extract_short_id(fields: list[FieldEntry], key: str) -> str | None:
    for f in fields:
        if f.key == key and f.value:
            return str(f.value)[:8]
    return None


def _looks_like_uuid(val: str) -> bool:
    import re
    return bool(re.fullmatch(r"[0-9a-fA-F\-]{36}", val))


def _looks_like_iso(val: str) -> bool:
    return len(val) > 10 and "T" in val and (val.endswith("Z") or "+" in val[10:])
