#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, is_dataclass
from datetime import date
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
TRACKER_DIR = ROOT / "tools" / "recurring_tracker"
if str(TRACKER_DIR) not in sys.path:
    sys.path.insert(0, str(TRACKER_DIR))

import tracker  # noqa: E402


SERVER_NAME = "recurring_tracker"
SERVER_VERSION = "0.1.0"
SUPPORTED_PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26"}


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _serialize_event(event: dict[str, Any]) -> dict[str, Any]:
    due_in_days = (tracker.parse_iso_date(event["next_due_date"]) - date.today()).days
    sync_state = tracker.sync_state_for(event["id"])
    return {
        "id": event["id"],
        "title": event["title"],
        "category": event["category"],
        "notes": event["notes"],
        "timezone": event["timezone"],
        "mode": event["mode"],
        "schedule_type": event["schedule"]["type"],
        "schedule_interval": int(event["schedule"]["interval"]),
        "start_date": event["start_date"],
        "next_due_date": event["next_due_date"],
        "manual_due_override": bool(event.get("manual_due_override", False)),
        "all_day": bool(event["all_day"]),
        "event_time": event["time"],
        "reminder_offsets": list(event["reminder_offsets"]),
        "calendar_enabled": bool(event["calendar_enabled"]),
        "calendar_name": event["calendar_name"],
        "status": event["status"],
        "completion_state": event["completion_state"],
        "display_state": tracker.display_state(event),
        "due_in_days": due_in_days,
        "last_completed_at": event["last_completed_at"],
        "deleted_from_status": event.get("deleted_from_status", ""),
        "calendar_sync": sync_state,
    }


def _serialize_history(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "ts": entry.get("ts", ""),
        "action": entry.get("action", ""),
        "event_id": entry.get("event_id", ""),
        "next_due_date": entry.get("next_due_date", ""),
        "completed_on": entry.get("completed_on", ""),
        "detail": entry.get("detail", ""),
        "count": entry.get("count"),
    }


def _normalize_reminder_offsets(value: Any) -> str:
    if isinstance(value, list):
        return ",".join(str(int(item)) for item in value)
    if value is None:
        return ""
    return str(value)


def _base_form_values_for_create() -> dict[str, Any]:
    values = dict(tracker.default_form_values())
    values.pop("event_label", None)
    values.pop("last_completed_at", None)
    values.pop("completion_state", None)
    return values


def _base_form_values_for_update(event_id: str) -> dict[str, Any]:
    event = tracker.find_event(event_id)
    values = dict(tracker.event_to_form(event))
    values.pop("event_label", None)
    values.pop("last_completed_at", None)
    values.pop("completion_state", None)
    return values


def _build_payload(arguments: dict[str, Any], *, update_event_id: str | None = None) -> dict[str, Any]:
    values = _base_form_values_for_update(update_event_id) if update_event_id else _base_form_values_for_create()

    key_map = {
        "title": "title",
        "category": "category",
        "notes": "notes",
        "timezone": "timezone",
        "mode": "mode",
        "schedule_type": "schedule_type",
        "schedule_interval": "schedule_interval",
        "start_date": "start_date",
        "next_due_date": "next_due_date",
        "manual_due_override": "manual_due_override",
        "all_day": "all_day",
        "event_time": "event_time",
        "reminder_offsets": "reminder_offsets",
        "calendar_enabled": "calendar_enabled",
        "calendar_name": "calendar_name",
        "status": "status",
    }
    for arg_key, value_key in key_map.items():
        if arg_key in arguments:
            values[value_key] = arguments[arg_key]

    values["reminder_offsets"] = _normalize_reminder_offsets(values.get("reminder_offsets", ""))

    return tracker.validate_payload(
        title=values.get("title", ""),
        category=values.get("category", ""),
        notes=values.get("notes", ""),
        timezone=values.get("timezone", ""),
        mode=values.get("mode", "rolling"),
        schedule_type=values.get("schedule_type", "every_n_days"),
        schedule_interval=int(values.get("schedule_interval", 1)),
        start_date=values.get("start_date", ""),
        next_due_date=values.get("next_due_date", ""),
        manual_due_override=bool(values.get("manual_due_override", False)),
        all_day=bool(values.get("all_day", True)),
        event_time=values.get("event_time", ""),
        reminder_offsets=values.get("reminder_offsets", ""),
        calendar_enabled=bool(values.get("calendar_enabled", True)),
        calendar_name=values.get("calendar_name", tracker.DEFAULT_CALENDAR_NAME),
        status=values.get("status", tracker.LIFECYCLE_IN_PROGRESS),
    )


def _ok(**payload: Any) -> dict[str, Any]:
    return {"ok": True, **payload}


def _tool_success(payload: dict[str, Any]) -> dict[str, Any]:
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": payload,
        "isError": payload.get("ok") is False,
    }


def _tool_error(message: str) -> dict[str, Any]:
    payload = {"ok": False, "error": message}
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
        "structuredContent": payload,
        "isError": True,
    }


def _tool_definitions() -> list[dict[str, Any]]:
    item_id_array = {
        "type": "array",
        "items": {"type": "string"},
        "minItems": 1,
    }
    payload_properties = {
        "title": {"type": "string"},
        "category": {"type": "string"},
        "notes": {"type": "string"},
        "timezone": {"type": "string"},
        "mode": {"type": "string", "enum": ["rolling", "fixed"]},
        "schedule_type": {"type": "string", "enum": ["every_n_days", "monthly", "yearly"]},
        "schedule_interval": {"type": "integer", "minimum": 1},
        "start_date": {"type": "string", "description": "YYYY-MM-DD"},
        "next_due_date": {"type": "string", "description": "YYYY-MM-DD"},
        "manual_due_override": {"type": "boolean"},
        "all_day": {"type": "boolean"},
        "event_time": {"type": "string", "description": "HH:MM when all_day=false"},
        "reminder_offsets": {
            "description": "Either a comma-separated string like -14,-7,0 or an integer array",
            "oneOf": [
                {"type": "string"},
                {"type": "array", "items": {"type": "integer"}},
            ],
        },
        "calendar_enabled": {"type": "boolean"},
        "calendar_name": {"type": "string"},
        "status": {"type": "string", "enum": ["in_progress", "paused"]},
    }
    return [
        {
            "name": "list_items",
            "description": "List all non-deleted recurring tracker items.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "get_item",
            "description": "Get one recurring tracker item by event_id.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "create_item",
            "description": "Create a new recurring tracker item. Only title is strictly required; omitted fields use tracker defaults.",
            "inputSchema": {
                "type": "object",
                "properties": payload_properties,
                "required": ["title"],
                "additionalProperties": False,
            },
        },
        {
            "name": "update_item",
            "description": "Update an existing recurring tracker item. Omitted fields reuse current stored values.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}, **payload_properties},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "parse_import",
            "description": "Parse a pasted import block into structured recurring tracker fields without creating an item.",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
        {
            "name": "complete_item",
            "description": "Mark the current round complete. Clears future scheduled reminders and adds a same-day (Completed) record.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "event_id": {"type": "string"},
                    "completed_on": {"type": "string", "description": "Optional YYYY-MM-DD; defaults to today."},
                },
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "start_next_round",
            "description": "Restore a completed item to open state and automatically sync the next round of reminders.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "delete_item",
            "description": "Soft-delete an item into Trash and clear all its Calendar events.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "sync_calendar",
            "description": "Sync future reminders for one item to Apple Calendar using current tracker rules.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "clear_calendar",
            "description": "Clear all Apple Calendar events for one item.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "list_trash",
            "description": "List all soft-deleted recurring tracker items.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "restore_item",
            "description": "Restore an item from Trash.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "delete_permanently",
            "description": "Permanently delete one item from Trash and purge its history/sync state.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "empty_trash",
            "description": "Permanently delete all items in Trash.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "list_history",
            "description": "List recent recurring tracker history entries.",
            "inputSchema": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 500}},
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_create_items",
            "description": "Create multiple recurring tracker items in one call.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": payload_properties,
                            "required": ["title"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["items"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_complete_items",
            "description": "Complete multiple items. Each item uses the same optional completed_on date or defaults to today.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "event_ids": item_id_array,
                    "completed_on": {"type": "string", "description": "Optional YYYY-MM-DD; defaults to today."},
                },
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_start_next_round",
            "description": "Start the next round for multiple completed items and sync their future reminders.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_sync_calendar",
            "description": "Sync Apple Calendar reminders for multiple items.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "sync_all_calendars",
            "description": "Sync all active items and clear paused/deleted items using tracker backend rules.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        {
            "name": "bulk_delete_items",
            "description": "Soft-delete multiple items into Trash.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_clear_calendar",
            "description": "Clear all Apple Calendar events for multiple items.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_restore_items",
            "description": "Restore multiple items from Trash.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bulk_delete_permanently",
            "description": "Permanently delete multiple items from Trash and purge their history/sync state.",
            "inputSchema": {
                "type": "object",
                "properties": {"event_ids": item_id_array},
                "required": ["event_ids"],
                "additionalProperties": False,
            },
        },
    ]


def _bulk_result(operation: str, successes: list[dict[str, Any]], failures: list[dict[str, Any]]) -> dict[str, Any]:
    return _tool_success(
        {
            "ok": not failures,
            "message": f"{operation}: {len(successes)} succeeded, {len(failures)} failed.",
            "successes": successes,
            "failures": failures,
            "count": len(successes),
            "failure_count": len(failures),
        }
    )


def _handle_tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "list_items":
        items = [_serialize_event(event) for event in tracker.load_events() if event["status"] != tracker.LIFECYCLE_DELETED]
        return _tool_success(_ok(items=items, count=len(items)))

    if name == "get_item":
        event = tracker.find_event(arguments["event_id"])
        return _tool_success(_ok(item=_serialize_event(event)))

    if name == "create_item":
        payload = _build_payload(arguments)
        event = tracker.create_event(payload)
        return _tool_success(_ok(message=f"Created {event['title']}.", item=_serialize_event(event)))

    if name == "parse_import":
        values = tracker.parse_import_block(arguments["text"])
        return _tool_success(_ok(fields=values))

    if name == "update_item":
        event_id = arguments["event_id"]
        payload = _build_payload({key: value for key, value in arguments.items() if key != "event_id"}, update_event_id=event_id)
        event = tracker.update_event(event_id, payload)
        return _tool_success(_ok(message=f"Updated {event['title']}.", item=_serialize_event(event)))

    if name == "complete_item":
        event_id = arguments["event_id"]
        completed_on = arguments.get("completed_on")
        event, message = tracker.complete_event(event_id, completed_on)
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "start_next_round":
        event, message = tracker.start_next_round(arguments["event_id"])
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "delete_item":
        event, message = tracker.delete_event(arguments["event_id"])
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "sync_calendar":
        event = tracker.find_event(arguments["event_id"])
        message = tracker.sync_selected_event(event["id"])
        event = tracker.find_event(event["id"])
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "clear_calendar":
        event = tracker.find_event(arguments["event_id"])
        message = tracker.clear_selected_event(event["id"])
        event = tracker.find_event(event["id"])
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "list_trash":
        items = [_serialize_event(event) for event in tracker.load_events() if event["status"] == tracker.LIFECYCLE_DELETED]
        return _tool_success(_ok(items=items, count=len(items)))

    if name == "restore_item":
        event, message = tracker.restore_deleted_event(arguments["event_id"])
        return _tool_success(_ok(message=message, item=_serialize_event(event)))

    if name == "delete_permanently":
        message = tracker.permanently_delete_event(arguments["event_id"])
        return _tool_success(_ok(message=message))

    if name == "empty_trash":
        message = tracker.empty_trash()
        return _tool_success(_ok(message=message))

    if name == "list_history":
        limit = int(arguments.get("limit", 50))
        entries = tracker.read_json(tracker.history_path()).get("entries", [])
        history = [_serialize_history(entry) for entry in list(reversed(entries[-limit:]))]
        return _tool_success(_ok(history=history, count=len(history)))

    if name == "bulk_create_items":
        successes: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        for index, item_args in enumerate(arguments["items"]):
            try:
                payload = _build_payload(item_args)
                event = tracker.create_event(payload)
                successes.append({"index": index, "item": _serialize_event(event), "message": f"Created {event['title']}."})
            except Exception as exc:
                failures.append({"index": index, "error": str(exc)})
        return _bulk_result("bulk_create_items", successes, failures)

    if name == "bulk_complete_items":
        completed_on = arguments.get("completed_on")
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                event, message = tracker.complete_event(event_id, completed_on)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_complete_items", successes, failures)

    if name == "bulk_start_next_round":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                event, message = tracker.start_next_round(event_id)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_start_next_round", successes, failures)

    if name == "bulk_sync_calendar":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                message = tracker.sync_selected_event(event_id)
                event = tracker.find_event(event_id)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_sync_calendar", successes, failures)

    if name == "sync_all_calendars":
        message = tracker.sync_all_events()
        items = [_serialize_event(event) for event in tracker.load_events()]
        return _tool_success(_ok(message=message, items=items, count=len(items)))

    if name == "bulk_delete_items":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                event, message = tracker.delete_event(event_id)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_delete_items", successes, failures)

    if name == "bulk_clear_calendar":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                message = tracker.clear_selected_event(event_id)
                event = tracker.find_event(event_id)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_clear_calendar", successes, failures)

    if name == "bulk_restore_items":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                event, message = tracker.restore_deleted_event(event_id)
                successes.append({"event_id": event_id, "item": _serialize_event(event), "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_restore_items", successes, failures)

    if name == "bulk_delete_permanently":
        successes = []
        failures = []
        for event_id in arguments["event_ids"]:
            try:
                message = tracker.permanently_delete_event(event_id)
                successes.append({"event_id": event_id, "message": message})
            except Exception as exc:
                failures.append({"event_id": event_id, "error": str(exc)})
        return _bulk_result("bulk_delete_permanently", successes, failures)

    return _tool_error(f"Unknown tool: {name}")


def _read_message() -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        decoded = line.decode("utf-8").strip()
        if ":" not in decoded:
            continue
        key, value = decoded.split(":", 1)
        headers[key.lower()] = value.strip()

    content_length = int(headers.get("content-length", "0"))
    if content_length <= 0:
        return None
    body = sys.stdin.buffer.read(content_length)
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def _write_message(payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False, default=_json_default).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(body)
    sys.stdout.buffer.flush()


def _response(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method", "")
    msg_id = message.get("id")
    params = message.get("params", {}) or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        requested = params.get("protocolVersion") or "2024-11-05"
        protocol_version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else "2024-11-05"
        return _response(
            msg_id,
            {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
    if method == "ping":
        return _response(msg_id, {})
    if method == "tools/list":
        return _response(msg_id, {"tools": _tool_definitions()})
    if method == "tools/call":
        try:
            name = params["name"]
            arguments = params.get("arguments", {}) or {}
            return _response(msg_id, _handle_tool_call(name, arguments))
        except Exception as exc:
            return _response(msg_id, _tool_error(str(exc)))
    if method.startswith("notifications/") or method.startswith("$/"):
        return None
    return _error(msg_id, -32601, f"Method not found: {method}")


def main() -> int:
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    while True:
        message = _read_message()
        if message is None:
            return 0
        try:
            response = _handle_request(message)
        except Exception as exc:
            response = _error(message.get("id"), -32000, str(exc))
        if response is not None:
            _write_message(response)


if __name__ == "__main__":
    raise SystemExit(main())
