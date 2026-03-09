#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import document_workflow
import tracker


def read_stdin_text() -> str:
    return sys.stdin.read()


def read_stdin_json() -> dict:
    raw = read_stdin_text().strip()
    if not raw:
        return {}
    return json.loads(raw)


def validate_cli_payload(payload: dict) -> dict:
    return tracker.validate_payload(
        title=payload.get("title", ""),
        category=payload.get("category", ""),
        notes=payload.get("notes", ""),
        timezone=payload.get("timezone", ""),
        mode=payload.get("mode", "rolling"),
        schedule_type=payload.get("schedule_type", "every_n_days"),
        schedule_interval=int(payload.get("schedule_interval", 1)),
        start_date=payload.get("start_date", ""),
        next_due_date=payload.get("next_due_date", ""),
        manual_due_override=bool(payload.get("manual_due_override", False)),
        all_day=bool(payload.get("all_day", True)),
        event_time=payload.get("event_time", ""),
        reminder_offsets=payload.get("reminder_offsets", ""),
        calendar_enabled=bool(payload.get("calendar_enabled", True)),
        calendar_name=payload.get("calendar_name", tracker.DEFAULT_CALENDAR_NAME),
        status=payload.get("status", tracker.LIFECYCLE_IN_PROGRESS),
    )


def print_json(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return 0


def export_state() -> int:
    return print_json(
        {
            "events": tracker.load_events(),
            "history": tracker.read_json(tracker.history_path()).get("entries", []),
            "sync": tracker.load_sync(),
            "defaults": tracker.default_form_values(),
        }
    )


def parse_import() -> int:
    return print_json(tracker.parse_import_block(read_stdin_text()))


def extract_document_plan() -> int:
    return print_json(document_workflow.extract_document_plan(read_stdin_text()))


def import_document_plan() -> int:
    result = document_workflow.import_document_plan(read_stdin_json())
    return print_json(result)


def create_item() -> int:
    event = tracker.create_event(validate_cli_payload(read_stdin_json()))
    return print_json({"message": f"Created {event['title']}.", "event_id": event["id"]})


def update_item(event_id: str) -> int:
    event = tracker.update_event(event_id, validate_cli_payload(read_stdin_json()))
    return print_json({"message": f"Updated {event['title']}.", "event_id": event["id"]})


def complete_item(event_id: str) -> int:
    event, message = tracker.complete_event(event_id)
    return print_json({"message": message, "event_id": event["id"]})


def start_next_round(event_id: str) -> int:
    event, message = tracker.start_next_round(event_id)
    return print_json({"message": message, "event_id": event["id"]})


def delete_item(event_id: str) -> int:
    event, message = tracker.delete_event(event_id)
    return print_json({"message": message, "event_id": event["id"]})


def sync_item(event_id: str) -> int:
    return print_json({"message": tracker.sync_selected_event(event_id), "event_id": event_id})


def clear_calendar(event_id: str) -> int:
    return print_json({"message": tracker.clear_selected_event(event_id), "event_id": event_id})


def restore_trash(event_id: str) -> int:
    event, message = tracker.restore_deleted_event(event_id)
    return print_json({"message": message, "event_id": event["id"]})


def purge_item(event_id: str) -> int:
    message = tracker.permanently_delete_event(event_id)
    return print_json({"message": message})


def empty_trash() -> int:
    return print_json({"message": tracker.empty_trash()})


def main() -> int:
    parser = argparse.ArgumentParser(description="Recurring tracker JSON CLI.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("export-state")
    subparsers.add_parser("parse-import")
    subparsers.add_parser("extract-document-plan")
    subparsers.add_parser("import-document-plan")
    subparsers.add_parser("create")

    for name in ("update", "complete", "start-next-round", "delete", "sync", "clear-calendar", "restore-trash", "purge"):
        cmd = subparsers.add_parser(name)
        cmd.add_argument("--event-id", required=True)

    subparsers.add_parser("empty-trash")

    args = parser.parse_args()

    try:
        if args.command == "export-state":
            return export_state()
        if args.command == "parse-import":
            return parse_import()
        if args.command == "extract-document-plan":
            return extract_document_plan()
        if args.command == "import-document-plan":
            return import_document_plan()
        if args.command == "create":
            return create_item()
        if args.command == "update":
            return update_item(args.event_id)
        if args.command == "complete":
            return complete_item(args.event_id)
        if args.command == "start-next-round":
            return start_next_round(args.event_id)
        if args.command == "delete":
            return delete_item(args.event_id)
        if args.command == "sync":
            return sync_item(args.event_id)
        if args.command == "clear-calendar":
            return clear_calendar(args.event_id)
        if args.command == "restore-trash":
            return restore_trash(args.event_id)
        if args.command == "purge":
            return purge_item(args.event_id)
        if args.command == "empty-trash":
            return empty_trash()
        raise ValueError(f"Unsupported command: {args.command}")
    except Exception as exc:
        return print_json({"error": str(exc)})


if __name__ == "__main__":
    raise SystemExit(main())
