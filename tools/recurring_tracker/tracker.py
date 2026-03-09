#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any


DEFAULT_CALENDAR_NAME = "Task Loop Calendar"
MARKER_SCHEME = "recurringtracker"
DATE_FMT = "%Y-%m-%d"
TIME_FMT = "%H:%M"

LIFECYCLE_IN_PROGRESS = "in_progress"
LIFECYCLE_PAUSED = "paused"
LIFECYCLE_DELETED = "deleted"
LIFECYCLE_STATUSES = {LIFECYCLE_IN_PROGRESS, LIFECYCLE_PAUSED, LIFECYCLE_DELETED}

COMPLETION_OPEN = "open"
COMPLETION_DONE = "completed_pending_reset"
COMPLETION_STATES = {COMPLETION_OPEN, COMPLETION_DONE}

LEGACY_STATUS_MAP = {
    "active": LIFECYCLE_IN_PROGRESS,
    "paused": LIFECYCLE_PAUSED,
    "archived": LIFECYCLE_DELETED,
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def local_root() -> Path:
    return repo_root() / "local" / "recurring_tracker"


def events_path() -> Path:
    return local_root() / "events.json"


def sync_path() -> Path:
    return local_root() / "calendar_sync.json"


def history_path() -> Path:
    return local_root() / "history.json"


def ensure_storage() -> None:
    local_root().mkdir(parents=True, exist_ok=True)
    for path, default in (
        (events_path(), {"events": []}),
        (sync_path(), {"items": {}}),
        (history_path(), {"entries": []}),
    ):
        if not path.exists():
            path.write_text(json.dumps(default, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    ensure_storage()
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    ensure_storage()
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_history(entry: dict[str, Any]) -> None:
    payload = read_json(history_path())
    payload["entries"].append(entry)
    write_json(history_path(), payload)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse_iso_date(value: str) -> date:
    return datetime.strptime(value, DATE_FMT).date()


def parse_optional_time(value: str) -> time | None:
    value = value.strip()
    if not value:
        return None
    return datetime.strptime(value, TIME_FMT).time()


def extract_first_date(value: str) -> str:
    match = re.search(r"\d{4}-\d{2}-\d{2}", value)
    if not match:
        raise ValueError(f"No YYYY-MM-DD date found in: {value}")
    return match.group(0)


def format_date(value: date) -> str:
    return value.strftime(DATE_FMT)


def format_time(value: time | None) -> str:
    return value.strftime(TIME_FMT) if value else ""


def normalize_status(value: str | None) -> str:
    raw = (value or "").strip()
    if raw in LEGACY_STATUS_MAP:
        return LEGACY_STATUS_MAP[raw]
    if raw in LIFECYCLE_STATUSES:
        return raw
    return LIFECYCLE_IN_PROGRESS


def normalize_completion_state(value: str | None) -> str:
    raw = (value or "").strip()
    if raw in COMPLETION_STATES:
        return raw
    return COMPLETION_OPEN


def normalize_sync_entry(entry: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    normalized = dict(entry)
    changed = False

    if "event_ids" in normalized and "scheduled_event_ids" not in normalized:
        normalized["scheduled_event_ids"] = list(normalized.pop("event_ids", []))
        changed = True

    if "scheduled_event_ids" not in normalized:
        normalized["scheduled_event_ids"] = []
        changed = True
    if "completion_event_ids" not in normalized:
        normalized["completion_event_ids"] = []
        changed = True
    if "calendar_name" not in normalized:
        normalized["calendar_name"] = DEFAULT_CALENDAR_NAME
        changed = True
    if "updated_at" not in normalized:
        normalized["updated_at"] = ""
        changed = True

    return normalized, changed


def normalize_event(event: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    normalized = json.loads(json.dumps(event))
    changed = False

    status = normalize_status(normalized.get("status"))
    if status != normalized.get("status"):
        normalized["status"] = status
        changed = True

    completion_state = normalize_completion_state(normalized.get("completion_state"))
    if completion_state != normalized.get("completion_state"):
        normalized["completion_state"] = completion_state
        changed = True

    if "manual_due_override" not in normalized:
        normalized["manual_due_override"] = False
        changed = True

    if "calendar_enabled" not in normalized:
        normalized["calendar_enabled"] = True
        changed = True

    if "calendar_name" not in normalized or not str(normalized["calendar_name"]).strip():
        normalized["calendar_name"] = DEFAULT_CALENDAR_NAME
        changed = True

    if "calendar_event_ids" not in normalized:
        normalized["calendar_event_ids"] = []
        changed = True

    if "deleted_from_status" not in normalized:
        normalized["deleted_from_status"] = ""
        changed = True

    if "last_completed_at" not in normalized:
        normalized["last_completed_at"] = ""
        changed = True

    if "created_at" not in normalized:
        normalized["created_at"] = now_iso()
        changed = True

    if "updated_at" not in normalized:
        normalized["updated_at"] = normalized["created_at"]
        changed = True

    schedule = dict(normalized.get("schedule", {}))
    schedule_type = schedule.get("type") or "every_n_days"
    schedule_interval = int(schedule.get("interval", 1))
    if schedule_type != schedule.get("type") or schedule_interval != schedule.get("interval"):
        normalized["schedule"] = {"type": schedule_type, "interval": schedule_interval}
        changed = True

    if not normalized.get("next_due_date"):
        normalized["next_due_date"] = compute_initial_due(
            normalized["start_date"],
            normalized["schedule"]["type"],
            int(normalized["schedule"]["interval"]),
        )
        changed = True

    return normalized, changed


def load_events() -> list[dict[str, Any]]:
    payload = read_json(events_path())
    events = payload.get("events", [])
    normalized_events = []
    changed = False
    for event in events:
        normalized, event_changed = normalize_event(event)
        normalized_events.append(normalized)
        changed = changed or event_changed
    normalized_events.sort(key=event_sort_key)
    if changed:
        write_json(events_path(), {"events": normalized_events})
    return normalized_events


def save_events(events: list[dict[str, Any]]) -> None:
    write_json(events_path(), {"events": events})


def load_sync() -> dict[str, Any]:
    payload = read_json(sync_path())
    items = payload.get("items", {})
    normalized_items: dict[str, Any] = {}
    changed = False
    for event_id, entry in items.items():
        normalized_entry, entry_changed = normalize_sync_entry(entry)
        normalized_items[event_id] = normalized_entry
        changed = changed or entry_changed
    if changed:
        write_json(sync_path(), {"items": normalized_items})
    return normalized_items


def save_sync(items: dict[str, Any]) -> None:
    write_json(sync_path(), {"items": items})


def purge_history_for_event(event_id: str) -> None:
    payload = read_json(history_path())
    payload["entries"] = [entry for entry in payload.get("entries", []) if entry.get("event_id") != event_id]
    write_json(history_path(), payload)


def end_of_month(year: int, month: int) -> int:
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    return (next_month - timedelta(days=1)).day


def add_months(base: date, months: int) -> date:
    total_month = (base.month - 1) + months
    year = base.year + total_month // 12
    month = (total_month % 12) + 1
    day = min(base.day, end_of_month(year, month))
    return date(year, month, day)


def add_years(base: date, years: int) -> date:
    year = base.year + years
    day = min(base.day, end_of_month(year, base.month))
    return date(year, base.month, day)


def compute_next_due_from(base_due: date, schedule_type: str, interval: int) -> date:
    if schedule_type == "every_n_days":
        return base_due + timedelta(days=interval)
    if schedule_type == "monthly":
        return add_months(base_due, interval)
    if schedule_type == "yearly":
        return add_years(base_due, interval)
    raise ValueError(f"Unsupported schedule_type: {schedule_type}")


def compute_initial_due(start_date: str, schedule_type: str, interval: int) -> str:
    return format_date(compute_next_due_from(parse_iso_date(start_date), schedule_type, interval))


def compute_next_due(event: dict[str, Any], completed_on: date | None = None) -> date:
    interval = int(event["schedule"]["interval"])
    schedule_type = event["schedule"]["type"]

    if event["mode"] == "rolling":
        anchor = completed_on or parse_iso_date(event["next_due_date"])
        return compute_next_due_from(anchor, schedule_type, interval)

    current_due = parse_iso_date(event["next_due_date"])
    return compute_next_due_from(current_due, schedule_type, interval)


def parse_offsets(raw: str) -> list[int]:
    if not raw.strip():
        return []
    values = []
    for item in raw.split(","):
        values.append(int(item.strip()))
    return sorted(set(values))


def parse_boolish(raw: str) -> bool:
    value = raw.strip().lower()
    if value in {"true", "yes", "y", "1", "checked", "on", "勾上", "是", "开启"}:
        return True
    if value in {"false", "no", "n", "0", "unchecked", "off", "不勾", "否", "关闭"}:
        return False
    raise ValueError(f"Unsupported boolean value: {raw}")


def offsets_to_string(offsets: list[int]) -> str:
    return ",".join(str(item) for item in offsets)


def event_sort_key(event: dict[str, Any]) -> tuple[int, str, str]:
    deleted_rank = 1 if event["status"] == LIFECYCLE_DELETED else 0
    return (deleted_rank, event["next_due_date"], event["title"].lower())


def display_state(event: dict[str, Any]) -> str:
    if event["status"] == LIFECYCLE_DELETED:
        return "已删除"
    if event["status"] == LIFECYCLE_PAUSED:
        if event["completion_state"] == COMPLETION_DONE:
            return "暂停 / 本轮已完成"
        return "暂停"
    if event["completion_state"] == COMPLETION_DONE:
        return "进行中 / 本轮已完成"
    return "进行中"


def event_to_row(event: dict[str, Any], today: date | None = None) -> list[str]:
    today = today or date.today()
    due = parse_iso_date(event["next_due_date"])
    due_in_days = (due - today).days
    return [
        event["id"],
        event["title"],
        event["category"],
        display_state(event),
        event["mode"],
        event["schedule"]["type"],
        str(event["schedule"]["interval"]),
        event["next_due_date"],
        str(due_in_days),
        "all-day" if event["all_day"] else event["time"],
        offsets_to_string(event["reminder_offsets"]),
        "yes" if event["calendar_enabled"] else "no",
    ]


def upcoming_rows(days: int) -> list[list[str]]:
    today = date.today()
    rows = []
    for event in sorted(load_events(), key=event_sort_key):
        if event["status"] != LIFECYCLE_IN_PROGRESS:
            continue
        due = parse_iso_date(event["next_due_date"])
        if due <= today + timedelta(days=days):
            rows.append(event_to_row(event, today=today))
    return rows


def find_event(event_id: str) -> dict[str, Any]:
    for event in load_events():
        if event["id"] == event_id:
            return event
    raise KeyError(f"Unknown event id: {event_id}")


def save_event(updated_event: dict[str, Any]) -> None:
    updated_event, _ = normalize_event(updated_event)
    events = load_events()
    replaced = False
    for idx, event in enumerate(events):
        if event["id"] == updated_event["id"]:
            events[idx] = updated_event
            replaced = True
            break
    if not replaced:
        events.append(updated_event)
    events.sort(key=event_sort_key)
    save_events(events)


def create_event(payload: dict[str, Any]) -> dict[str, Any]:
    ts = now_iso()
    event = {
        "id": uuid.uuid4().hex[:12],
        "title": payload["title"],
        "category": payload["category"],
        "notes": payload["notes"],
        "timezone": payload["timezone"],
        "mode": payload["mode"],
        "schedule": payload["schedule"],
        "start_date": payload["start_date"],
        "next_due_date": payload["next_due_date"],
        "manual_due_override": payload["manual_due_override"],
        "all_day": payload["all_day"],
        "time": payload["time"],
        "reminder_offsets": payload["reminder_offsets"],
        "calendar_enabled": payload["calendar_enabled"],
        "calendar_name": payload["calendar_name"],
        "calendar_event_ids": [],
        "last_completed_at": "",
        "status": payload["status"],
        "completion_state": COMPLETION_OPEN,
        "created_at": ts,
        "updated_at": ts,
    }
    save_event(event)
    append_history({"ts": ts, "action": "created", "event_id": event["id"]})
    return event


def update_event(event_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    event = find_event(event_id)
    event.update(
        {
            "title": payload["title"],
            "category": payload["category"],
            "notes": payload["notes"],
            "timezone": payload["timezone"],
            "mode": payload["mode"],
            "schedule": payload["schedule"],
            "start_date": payload["start_date"],
            "next_due_date": payload["next_due_date"],
            "manual_due_override": payload["manual_due_override"],
            "all_day": payload["all_day"],
            "time": payload["time"],
            "reminder_offsets": payload["reminder_offsets"],
            "calendar_enabled": payload["calendar_enabled"],
            "calendar_name": payload["calendar_name"],
            "status": payload["status"],
            "updated_at": now_iso(),
        }
    )
    save_event(event)
    append_history({"ts": now_iso(), "action": "updated", "event_id": event_id})
    return event


def restore_event_completion(event_id: str) -> dict[str, Any]:
    event = find_event(event_id)
    if event["status"] == LIFECYCLE_DELETED:
        raise ValueError("Deleted items cannot be restored for a new round.")
    if event["completion_state"] != COMPLETION_DONE:
        raise ValueError("This item is not waiting for a restore.")
    event["completion_state"] = COMPLETION_OPEN
    event["updated_at"] = now_iso()
    save_event(event)
    append_history({"ts": now_iso(), "action": "restored", "event_id": event_id, "next_due_date": event["next_due_date"]})
    return event


def start_next_round(event_id: str) -> tuple[dict[str, Any], str]:
    event = restore_event_completion(event_id)
    try:
        sync_message = sync_selected_event(event_id)
    except Exception as exc:
        append_history(
            {
                "ts": now_iso(),
                "action": "calendar_sync_failed",
                "event_id": event_id,
                "next_due_date": event["next_due_date"],
                "detail": str(exc),
            }
        )
        return event, f"Started next round locally, but Calendar sync failed: {exc}"
    return event, f"Started next round for {event['title']}. {sync_message}"


def set_event_status(event_id: str, status: str) -> dict[str, Any]:
    normalized = normalize_status(status)
    if normalized not in LIFECYCLE_STATUSES:
        raise ValueError(f"Unsupported status: {status}")
    event = find_event(event_id)
    event["status"] = normalized
    event["updated_at"] = now_iso()
    save_event(event)
    append_history({"ts": now_iso(), "action": f"status:{normalized}", "event_id": event_id})
    return event


def option_label(event: dict[str, Any]) -> str:
    return f"{event['title']} [{event['id']}] due {event['next_due_date']}"


def event_options() -> list[str]:
    return [option_label(event) for event in sorted(load_events(), key=event_sort_key) if event["status"] != LIFECYCLE_DELETED]


def extract_event_id(label: str) -> str:
    if "[" not in label or "]" not in label:
        raise ValueError("Invalid event label")
    return label.split("[", 1)[1].split("]", 1)[0]


def default_form_values() -> dict[str, Any]:
    today = format_date(date.today())
    return {
        "event_label": "",
        "title": "",
        "category": "SimCard",
        "notes": "",
        "timezone": "Asia/Shanghai",
        "mode": "rolling",
        "schedule_type": "every_n_days",
        "schedule_interval": 90,
        "start_date": today,
        "next_due_date": compute_initial_due(today, "every_n_days", 90),
        "manual_due_override": False,
        "all_day": True,
        "event_time": "",
        "reminder_offsets": "-14,-7,-3,0",
        "calendar_enabled": True,
        "calendar_name": DEFAULT_CALENDAR_NAME,
        "status": LIFECYCLE_IN_PROGRESS,
        "last_completed_at": "",
        "completion_state": COMPLETION_OPEN,
    }


IMPORT_FIELD_MAP = {
    "title": "title",
    "category": "category",
    "timezone": "timezone",
    "notes": "notes",
    "mode": "mode",
    "schedule type": "schedule_type",
    "schedule interval": "schedule_interval",
    "start date": "start_date",
    "manual next due override": "manual_due_override",
    "next due date": "next_due_date",
    "all-day event": "all_day",
    "time": "event_time",
    "reminder offsets (days)": "reminder_offsets",
    "sync to calendar": "calendar_enabled",
    "calendar name": "calendar_name",
    "status": "status",
}


def parse_import_block(raw: str) -> dict[str, Any]:
    values = default_form_values()
    for line in raw.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        mapped = IMPORT_FIELD_MAP.get(key)
        if not mapped:
            continue

        if mapped == "schedule_interval":
            values[mapped] = int(re.search(r"-?\d+", value).group(0))
        elif mapped in {"all_day", "calendar_enabled", "manual_due_override"}:
            values[mapped] = parse_boolish(value)
        elif mapped == "next_due_date":
            if re.search(r"\d{4}-\d{2}-\d{2}", value):
                values[mapped] = extract_first_date(value)
            else:
                values[mapped] = value
        elif mapped == "event_time":
            values[mapped] = "" if value in {"留空", "(blank)", "blank"} else value
        elif mapped == "status":
            values[mapped] = normalize_status(value)
        else:
            values[mapped] = value

    if not values["manual_due_override"]:
        values["next_due_date"] = compute_initial_due(
            values["start_date"],
            values["schedule_type"],
            int(values["schedule_interval"]),
        )
    elif values["next_due_date"]:
        values["next_due_date"] = extract_first_date(values["next_due_date"])

    return values


def event_to_form(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_label": option_label(event),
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
        "reminder_offsets": offsets_to_string(event["reminder_offsets"]),
        "calendar_enabled": bool(event["calendar_enabled"]),
        "calendar_name": event["calendar_name"],
        "status": event["status"],
        "last_completed_at": event["last_completed_at"],
        "completion_state": event["completion_state"],
    }


def validate_payload(
    title: str,
    category: str,
    notes: str,
    timezone: str,
    mode: str,
    schedule_type: str,
    schedule_interval: int,
    start_date: str,
    next_due_date: str,
    manual_due_override: bool,
    all_day: bool,
    event_time: str,
    reminder_offsets: str,
    calendar_enabled: bool,
    calendar_name: str,
    status: str,
) -> dict[str, Any]:
    title = title.strip()
    if not title:
        raise ValueError("Title is required.")
    if schedule_interval <= 0:
        raise ValueError("Schedule interval must be > 0.")
    parse_iso_date(start_date)
    if manual_due_override:
        parse_iso_date(next_due_date)
    else:
        next_due_date = (next_due_date or "").strip() or compute_initial_due(start_date, schedule_type, int(schedule_interval))
        parse_iso_date(next_due_date)
    if not all_day:
        parse_optional_time(event_time)

    normalized_status = normalize_status(status)
    if normalized_status not in LIFECYCLE_STATUSES:
        raise ValueError("Unsupported status.")

    return {
        "title": title,
        "category": category.strip() or "General",
        "notes": notes.strip(),
        "timezone": timezone.strip() or "Asia/Shanghai",
        "mode": mode,
        "schedule": {
            "type": schedule_type,
            "interval": int(schedule_interval),
        },
        "start_date": start_date,
        "next_due_date": next_due_date,
        "manual_due_override": bool(manual_due_override),
        "all_day": bool(all_day),
        "time": "" if all_day else event_time.strip(),
        "reminder_offsets": parse_offsets(reminder_offsets),
        "calendar_enabled": bool(calendar_enabled),
        "calendar_name": calendar_name.strip() or DEFAULT_CALENDAR_NAME,
        "status": normalized_status,
    }


def calendar_bridge_source() -> Path:
    return repo_root() / "tools" / "recurring_tracker" / "calendar_sync.swift"


def calendar_bridge_binary() -> Path:
    return repo_root() / ".tools" / "recurring_tracker" / "calendar_sync"


def calendar_bridge_cache_dir() -> Path:
    return repo_root() / ".tools" / "recurring_tracker" / "swift-cache"


def run_calendar_bridge(payload: dict[str, Any]) -> dict[str, Any]:
    bridge_bin = calendar_bridge_binary()
    bridge_src = calendar_bridge_source()
    cache_dir = calendar_bridge_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)

    if bridge_bin.exists():
        command = [str(bridge_bin)]
    else:
        command = ["xcrun", "swift", str(bridge_src)]

    env = {
        **os.environ,
        "CLANG_MODULE_CACHE_PATH": str(cache_dir),
        "SWIFTPM_MODULECACHE_OVERRIDE": str(cache_dir),
    }

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
        handle.write("\n")
        payload_path = handle.name

    try:
        result = subprocess.run(
            [*command, payload_path],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
    finally:
        Path(payload_path).unlink(missing_ok=True)

    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Calendar bridge failed.")

    try:
        return json.loads(result.stdout.strip() or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Calendar bridge returned invalid JSON: {exc}") from exc


def due_title(event: dict[str, Any]) -> str:
    return f"{event['title']} (Due)"


def reminder_title(event: dict[str, Any], offset: int) -> str:
    if offset == 0:
        return due_title(event)
    return f"{event['title']} ({abs(offset)}d reminder)"


def completion_title(event: dict[str, Any]) -> str:
    return f"{event['title']} (Completed)"


def scheduled_marker(event_id: str, kind: str, token: str) -> str:
    return f"{MARKER_SCHEME}://recurring/{event_id}/scheduled/{kind}/{token}"


def completion_marker(event_id: str, completed_on: str) -> str:
    return f"{MARKER_SCHEME}://recurring/{event_id}/completed/{completed_on}"


def calendar_notes(event: dict[str, Any], bucket: str, kind: str, token: str) -> str:
    metadata = f"[recurring_tracker:{event['id']}] | bucket={bucket} | kind={kind} | token={token}"
    if event["notes"]:
        return f"{metadata}\n\n{event['notes']}"
    return metadata


def scheduled_entries(event: dict[str, Any]) -> list[dict[str, Any]]:
    offsets = sorted(set(event["reminder_offsets"]))
    if 0 not in offsets:
        offsets.append(0)
        offsets.sort()

    due_date = parse_iso_date(event["next_due_date"])
    entries: list[dict[str, Any]] = []
    for offset in offsets:
        run_date = due_date + timedelta(days=offset)
        kind = "due" if offset == 0 else "reminder"
        token = "due" if kind == "due" else str(offset)
        entries.append(
            {
                "title": due_title(event) if kind == "due" else reminder_title(event, offset),
                "url": scheduled_marker(event["id"], kind, token),
                "notes": calendar_notes(event, "scheduled", kind, token),
                "date": format_date(run_date),
                "offset": offset,
                "kind": kind,
            }
        )
    return entries


def completion_entry(event: dict[str, Any], completed_on: date) -> dict[str, Any]:
    completed_str = format_date(completed_on)
    return {
        "title": completion_title(event),
        "url": completion_marker(event["id"], completed_str),
        "notes": calendar_notes(event, "completion", "completed", completed_str),
        "date": completed_str,
        "offset": 0,
        "kind": "completed",
    }


def calendar_payload(
    event: dict[str, Any],
    action: str,
    *,
    include_scheduled: bool,
    completion_on: date | None = None,
) -> dict[str, Any]:
    sync_items = load_sync()
    existing = sync_items.get(event["id"], {})
    scheduled_ids = existing.get("scheduled_event_ids", [])
    completion_ids = existing.get("completion_event_ids", [])
    next_due_date = event["next_due_date"]
    if completion_on:
        next_due_date = format_date(max(parse_iso_date(event["next_due_date"]), completion_on))

    return {
        "action": action,
        "eventId": event["id"],
        "calendarName": event["calendar_name"],
        "allDay": bool(event["all_day"]),
        "time": event["time"],
        "nextDueDate": next_due_date,
        "scheduledEntries": scheduled_entries(event) if include_scheduled else [],
        "completionEntry": completion_entry(event, completion_on) if completion_on else None,
        "existingScheduledEventIds": scheduled_ids,
        "existingCompletionEventIds": completion_ids,
    }


def sync_state_for(event_id: str) -> dict[str, Any]:
    return load_sync().get(event_id, {"scheduled_event_ids": [], "completion_event_ids": [], "calendar_name": DEFAULT_CALENDAR_NAME, "updated_at": ""})


def update_sync_state(event: dict[str, Any], scheduled_ids: list[str], completion_ids: list[str]) -> None:
    sync_items = load_sync()
    sync_items[event["id"]] = {
        "calendar_name": event["calendar_name"],
        "updated_at": now_iso(),
        "scheduled_event_ids": scheduled_ids,
        "completion_event_ids": completion_ids,
    }
    save_sync(sync_items)
    event["calendar_event_ids"] = scheduled_ids
    save_event(event)


def sync_event_to_calendar(
    event: dict[str, Any],
    *,
    include_scheduled: bool,
    completion_on: date | None = None,
) -> dict[str, Any]:
    action = "complete" if completion_on else "sync"
    result = run_calendar_bridge(
        calendar_payload(
            event,
            action,
            include_scheduled=include_scheduled,
            completion_on=completion_on,
        )
    )
    scheduled_ids = result.get("scheduledEventIds", [])
    completion_ids = result.get("completionEventIds", sync_state_for(event["id"]).get("completion_event_ids", []))
    update_sync_state(event, scheduled_ids, completion_ids)
    append_history(
        {
            "ts": now_iso(),
            "action": "calendar_complete_sync" if completion_on else "calendar_sync",
            "event_id": event["id"],
            "count": len(scheduled_ids) + (1 if completion_on else 0),
            "next_due_date": event["next_due_date"],
        }
    )
    return {"scheduled_ids": scheduled_ids, "completion_ids": completion_ids}


def clear_scheduled_calendar_entries(event: dict[str, Any]) -> None:
    state = sync_state_for(event["id"])
    if not state.get("scheduled_event_ids"):
        event["calendar_event_ids"] = []
        save_event(event)
        return
    result = run_calendar_bridge(calendar_payload(event, "sync", include_scheduled=False))
    scheduled_ids = result.get("scheduledEventIds", [])
    completion_ids = result.get("completionEventIds", state.get("completion_event_ids", []))
    update_sync_state(event, scheduled_ids, completion_ids)
    append_history(
        {
            "ts": now_iso(),
            "action": "calendar_scheduled_clear",
            "event_id": event["id"],
            "next_due_date": event["next_due_date"],
        }
    )


def clear_all_calendar_entries(event: dict[str, Any]) -> None:
    state = sync_state_for(event["id"])
    if not state.get("scheduled_event_ids") and not state.get("completion_event_ids"):
        event["calendar_event_ids"] = []
        save_event(event)
        return
    run_calendar_bridge(calendar_payload(event, "clear", include_scheduled=False))
    sync_items = load_sync()
    sync_items.pop(event["id"], None)
    save_sync(sync_items)
    event["calendar_event_ids"] = []
    save_event(event)


def complete_event(event_id: str, completed_on_str: str | None = None) -> tuple[dict[str, Any], str]:
    event = find_event(event_id)
    if event["status"] == LIFECYCLE_DELETED:
        raise ValueError("Deleted items cannot be completed.")
    if event["completion_state"] == COMPLETION_DONE:
        raise ValueError("Current round is already completed. Restore it before completing again.")

    completed_on = parse_iso_date((completed_on_str or format_date(date.today())).strip())
    event["last_completed_at"] = format_date(completed_on)
    event["next_due_date"] = format_date(compute_next_due(event, completed_on))
    # A manual due override applies to the current round only. Once completion
    # rolls the item forward, the tracker is back on an auto-computed schedule.
    event["manual_due_override"] = False
    event["completion_state"] = COMPLETION_DONE
    event["updated_at"] = now_iso()
    save_event(event)
    append_history(
        {
            "ts": now_iso(),
            "action": "completed",
            "event_id": event_id,
            "completed_on": format_date(completed_on),
            "next_due_date": event["next_due_date"],
        }
    )

    if not event["calendar_enabled"]:
        return event, "Completed locally. Calendar sync is disabled for this item."

    include_scheduled = False

    try:
        sync_event_to_calendar(event, include_scheduled=include_scheduled, completion_on=completed_on)
    except Exception as exc:
        append_history(
            {
                "ts": now_iso(),
                "action": "calendar_sync_failed",
                "event_id": event_id,
                "next_due_date": event["next_due_date"],
                "detail": str(exc),
            }
        )
        return event, f"Completed locally, but Calendar sync failed: {exc}"

    return event, (
        f"Completed {event['title']}. Scheduled Calendar reminders were cleared, "
        f"and a `(Completed)` record was added for today. Next due remains {event['next_due_date']}."
    )


def delete_event(event_id: str) -> tuple[dict[str, Any], str]:
    event = find_event(event_id)
    if event["status"] != LIFECYCLE_DELETED:
        event["deleted_from_status"] = event["status"]
    event["status"] = LIFECYCLE_DELETED
    event["updated_at"] = now_iso()
    save_event(event)
    append_history({"ts": now_iso(), "action": "deleted", "event_id": event_id, "next_due_date": event["next_due_date"]})

    try:
        clear_all_calendar_entries(event)
    except Exception as exc:
        append_history(
            {
                "ts": now_iso(),
                "action": "calendar_sync_failed",
                "event_id": event_id,
                "next_due_date": event["next_due_date"],
                "detail": str(exc),
            }
        )
        return event, f"Deleted locally, but Calendar cleanup failed: {exc}"

    return event, f"Deleted {event['title']} and cleared all of its Calendar events."


def restore_deleted_event(event_id: str) -> tuple[dict[str, Any], str]:
    event = find_event(event_id)
    if event["status"] != LIFECYCLE_DELETED:
        raise ValueError("Only deleted items can be restored from Trash.")

    restore_status = normalize_status(event.get("deleted_from_status") or LIFECYCLE_PAUSED)
    if restore_status == LIFECYCLE_DELETED:
        restore_status = LIFECYCLE_PAUSED
    event["status"] = restore_status
    event["updated_at"] = now_iso()
    save_event(event)
    append_history({"ts": now_iso(), "action": "trash_restored", "event_id": event_id, "next_due_date": event["next_due_date"]})
    return event, f"Restored {event['title']} from Trash as {restore_status}."


def permanently_delete_event(event_id: str) -> str:
    event = find_event(event_id)
    try:
        clear_all_calendar_entries(event)
    except Exception as exc:
        append_history(
            {
                "ts": now_iso(),
                "action": "calendar_sync_failed",
                "event_id": event_id,
                "next_due_date": event["next_due_date"],
                "detail": str(exc),
            }
        )
        raise

    remaining_events = [item for item in load_events() if item["id"] != event_id]
    save_events(sorted(remaining_events, key=event_sort_key))
    purge_history_for_event(event_id)
    append_history({"ts": now_iso(), "action": "purged", "event_id": "", "next_due_date": ""})
    return f"Permanently deleted {event['title']}."


def empty_trash() -> str:
    deleted_events = [event for event in load_events() if event["status"] == LIFECYCLE_DELETED]
    count = 0
    for event in deleted_events:
        try:
            clear_all_calendar_entries(event)
        except Exception as exc:
            append_history(
                {
                    "ts": now_iso(),
                    "action": "calendar_sync_failed",
                    "event_id": event["id"],
                    "next_due_date": event["next_due_date"],
                    "detail": str(exc),
                }
            )
            raise
        count += 1

    remaining_events = [event for event in load_events() if event["status"] != LIFECYCLE_DELETED]
    save_events(sorted(remaining_events, key=event_sort_key))

    deleted_ids = {event["id"] for event in deleted_events}
    payload = read_json(history_path())
    payload["entries"] = [entry for entry in payload.get("entries", []) if entry.get("event_id") not in deleted_ids]
    payload["entries"].append({"ts": now_iso(), "action": "trash_emptied", "event_id": "", "next_due_date": ""})
    write_json(history_path(), payload)
    return f"Emptied trash. Permanently removed {count} item(s)."


def sync_selected_event(event_id: str) -> str:
    event = find_event(event_id)

    if event["status"] == LIFECYCLE_DELETED:
        clear_all_calendar_entries(event)
        return "Deleted item is hidden from scheduling; all Calendar events were cleared."

    if not event["calendar_enabled"]:
        clear_scheduled_calendar_entries(event)
        return "Calendar sync is disabled, so scheduled Calendar events were cleared."

    if event["status"] != LIFECYCLE_IN_PROGRESS:
        clear_scheduled_calendar_entries(event)
        return f"{event['title']} is paused, so only future scheduled Calendar events were cleared."

    ids = sync_event_to_calendar(event, include_scheduled=True)["scheduled_ids"]
    return f"Synced {len(ids)} Calendar event(s) for {event['title']}."


def clear_selected_event(event_id: str) -> str:
    event = find_event(event_id)
    clear_all_calendar_entries(event)
    append_history({"ts": now_iso(), "action": "calendar_clear", "event_id": event_id, "next_due_date": event["next_due_date"]})
    return f"Cleared all Calendar event(s) for {event['title']}."


def sync_all_events() -> str:
    synced = 0
    cleared = 0
    cleared_deleted = 0
    for event in load_events():
        if event["status"] == LIFECYCLE_DELETED:
            clear_all_calendar_entries(event)
            cleared_deleted += 1
        elif event["calendar_enabled"] and event["status"] == LIFECYCLE_IN_PROGRESS:
            sync_event_to_calendar(event, include_scheduled=True)
            synced += 1
        else:
            clear_scheduled_calendar_entries(event)
            cleared += 1
    return f"Synced {synced} active item(s); cleared {cleared} paused/disabled item(s); cleared {cleared_deleted} deleted item(s)."


def load_history(limit: int = 100) -> list[list[str]]:
    payload = read_json(history_path())["entries"]
    rows = []
    for item in reversed(payload[-limit:]):
        rows.append([item.get("ts", ""), item.get("action", ""), item.get("event_id", ""), item.get("next_due_date", "")])
    return rows


@dataclass
class DashboardSnapshot:
    options: list[str]
    rows_7: list[list[str]]
    rows_30: list[list[str]]
    rows_90: list[list[str]]
    history: list[list[str]]


def dashboard_snapshot() -> DashboardSnapshot:
    ensure_storage()
    return DashboardSnapshot(
        options=event_options(),
        rows_7=upcoming_rows(7),
        rows_30=upcoming_rows(30),
        rows_90=upcoming_rows(90),
        history=load_history(),
    )
