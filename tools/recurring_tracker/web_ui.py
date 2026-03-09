#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from datetime import date, timedelta
from typing import Any

import gradio as gr

from tracker import (
    COMPLETION_DONE,
    DEFAULT_CALENDAR_NAME,
    LIFECYCLE_DELETED,
    LIFECYCLE_IN_PROGRESS,
    LIFECYCLE_PAUSED,
    clear_selected_event,
    complete_event,
    create_event,
    default_form_values,
    delete_event,
    display_state,
    empty_trash,
    event_sort_key,
    event_to_form,
    find_event,
    format_date,
    load_events,
    load_history,
    parse_import_block,
    parse_iso_date,
    permanently_delete_event,
    restore_deleted_event,
    start_next_round,
    sync_selected_event,
    update_event,
    validate_payload,
)


SECTIONS = ["事项", "历史", "垃圾箱"]
ITEM_TABLE_HEADERS = ["Title", "Category", "State", "Mode", "Schedule", "Next Due", "Due In Days", "Calendar", "Last Completed"]
HISTORY_TABLE_HEADERS = ["Timestamp", "Action", "Title", "Event ID", "Next Due"]
ITEM_ACTIONS = ["Edit", "Complete", "Start Next Round", "Delete", "Sync to Calendar", "Clear Calendar"]


def _item_schedule_label(event: dict[str, Any]) -> str:
    return f"{event['schedule']['type']} / {event['schedule']['interval']}"


def _item_calendar_label(event: dict[str, Any]) -> str:
    return "On" if event["calendar_enabled"] else "Off"


def _item_row(event: dict[str, Any], today: date | None = None) -> list[str]:
    today = today or date.today()
    due = parse_iso_date(event["next_due_date"])
    return [
        event["title"],
        event["category"],
        display_state(event),
        event["mode"],
        _item_schedule_label(event),
        event["next_due_date"],
        str((due - today).days),
        _item_calendar_label(event),
        event["last_completed_at"] or "—",
    ]


def _item_rows_and_ids() -> tuple[list[list[str]], list[str]]:
    rows: list[list[str]] = []
    row_ids: list[str] = []
    for event in sorted(load_events(), key=event_sort_key):
        if event["status"] == LIFECYCLE_DELETED:
            continue
        rows.append(_item_row(event))
        row_ids.append(event["id"])
    return rows, row_ids


def _trash_rows_and_ids() -> tuple[list[list[str]], list[str]]:
    rows: list[list[str]] = []
    row_ids: list[str] = []
    for event in sorted(load_events(), key=event_sort_key):
        if event["status"] != LIFECYCLE_DELETED:
            continue
        rows.append(_item_row(event))
        row_ids.append(event["id"])
    return rows, row_ids


def _history_rows_and_entries() -> tuple[list[list[str]], list[dict[str, str]]]:
    event_titles = {event["id"]: event["title"] for event in load_events()}
    rows: list[list[str]] = []
    entries: list[dict[str, str]] = []
    for ts, action, event_id, next_due in load_history(limit=300):
        if action == "calendar_scheduled_clear":
            continue
        title = event_titles.get(event_id, "—") if event_id else "—"
        rows.append([ts, action, title, event_id or "—", next_due or "—"])
        entries.append(
            {
                "ts": ts,
                "action": action,
                "title": title,
                "event_id": event_id,
                "next_due_date": next_due,
            }
        )
    return rows, entries


def _auto_due_value(start_date: str, schedule_type: str, schedule_interval: int) -> str:
    try:
        schedule_interval = int(schedule_interval)
        base_date = parse_iso_date(start_date)
    except Exception:
        return ""

    if schedule_type == "every_n_days":
        next_due = base_date + timedelta(days=schedule_interval)
    elif schedule_type == "monthly":
        from tracker import add_months

        next_due = add_months(base_date, schedule_interval)
    elif schedule_type == "yearly":
        from tracker import add_years

        next_due = add_years(base_date, schedule_interval)
    else:
        return ""

    return format_date(next_due)


def _due_hint_text(due_value: str, manual_due_override: bool) -> str:
    if due_value:
        suffix = " (manual override)" if manual_due_override else ""
        return f"**Next due:** `{due_value}`{suffix}"
    return "**Next due:** `—`"


def _calendar_target_text(calendar_enabled: bool, calendar_name: str) -> str:
    if not calendar_enabled:
        return "**Calendar sync:** off"
    target = (calendar_name or DEFAULT_CALENDAR_NAME).strip() or DEFAULT_CALENDAR_NAME
    return f"**Calendar target:** `{target}`"


def _item_action_choices(event: dict[str, Any] | None) -> list[str]:
    if not event:
        return []
    choices: list[str] = ["Edit", "Delete", "Sync to Calendar", "Clear Calendar"]
    if event["completion_state"] == COMPLETION_DONE:
        choices.insert(1, "Start Next Round")
    elif event["status"] in {LIFECYCLE_IN_PROGRESS, LIFECYCLE_PAUSED}:
        choices.insert(1, "Complete")
    return choices


def _item_meta(event: dict[str, Any] | None, mode: str) -> str:
    if mode == "create":
        return "Create a new recurring item."
    if not event:
        return "Select an item from the table, or click `New Item`."
    return (
        f"- ID: `{event['id']}`\n"
        f"- State: `{display_state(event)}`\n"
        f"- Next due: `{event['next_due_date']}`\n"
        f"- Last completed: `{event['last_completed_at'] or '—'}`\n"
        f"- Calendar: `{_item_calendar_label(event)}`\n"
        f"- Target: `{event['calendar_name']}`"
    )


def _selected_table_row(rows: Any, evt: gr.SelectData, ids: list[str]) -> str:
    if evt is None or evt.index is None:
        return ""
    row_index = evt.index[0] if isinstance(evt.index, (list, tuple)) else evt.index
    if row_index is None or row_index < 0 or row_index >= len(ids):
        return ""
    return ids[row_index]


def _section_visibility_updates(section: str):
    return (
        gr.update(visible=section == "事项"),
        gr.update(visible=section == "历史"),
        gr.update(visible=section == "垃圾箱"),
        gr.update(visible=section == "事项"),
        gr.update(visible=section == "历史"),
        gr.update(visible=section == "垃圾箱"),
    )


def _item_detail_updates(selected_item_id: str, mode: str, import_enabled_value: bool = False, import_text_value: str = ""):
    editing = mode in {"edit", "create"}
    event = None if mode == "create" or not selected_item_id else find_event(selected_item_id)
    values = default_form_values() if mode == "create" or not event else event_to_form(event)
    action_choices = _item_action_choices(event) if not editing else []
    action_label = "More Actions" if event else "No actions"
    title_text = "New Item" if mode == "create" else (event["title"] if event else "Item Detail")

    return (
        gr.update(value=f"### {title_text}"),
        gr.update(value=_item_meta(event, mode)),
        gr.update(choices=action_choices, value=None, interactive=bool(action_choices), label=action_label),
        gr.update(interactive=bool(action_choices)),
        gr.update(value=import_enabled_value, visible=editing),
        gr.update(visible=editing and import_enabled_value),
        gr.update(value=import_text_value),
        gr.update(value=values["title"], interactive=editing),
        gr.update(value=values["category"], interactive=editing),
        gr.update(value=values["notes"], interactive=editing),
        gr.update(value=values["timezone"], interactive=editing),
        gr.update(value=values["mode"], interactive=editing),
        gr.update(value=values["schedule_type"], interactive=editing),
        gr.update(value=int(values["schedule_interval"]), interactive=editing),
        gr.update(value=values["start_date"], interactive=editing),
        gr.update(value=bool(values["manual_due_override"]), interactive=editing),
        gr.update(value=_due_hint_text(str(values["next_due_date"]), bool(values["manual_due_override"]))),
        gr.update(value=values["next_due_date"], visible=bool(values["manual_due_override"]), interactive=editing and bool(values["manual_due_override"])),
        gr.update(value=values["all_day"], interactive=editing),
        gr.update(value=values["event_time"], visible=not bool(values["all_day"]), interactive=editing and not bool(values["all_day"])),
        gr.update(value=values["reminder_offsets"], interactive=editing),
        gr.update(value=values["calendar_enabled"], interactive=editing),
        gr.update(value=values["calendar_name"], visible=bool(values["calendar_enabled"]), interactive=editing and bool(values["calendar_enabled"])),
        gr.update(value=_calendar_target_text(bool(values["calendar_enabled"]), str(values["calendar_name"]))),
        gr.update(value=values["status"], interactive=editing),
        gr.update(value=values["last_completed_at"], interactive=False),
        gr.update(visible=editing),
        gr.update(visible=editing),
    )


def _history_detail_updates(selected_history_index: int, history_entries: list[dict[str, str]]):
    if selected_history_index < 0 or selected_history_index >= len(history_entries):
        return (
            gr.update(value="### History Detail"),
            gr.update(value="Select a log row from the table."),
        )
    entry = history_entries[selected_history_index]
    body = (
        f"- Timestamp: `{entry['ts']}`\n"
        f"- Action: `{entry['action']}`\n"
        f"- Title: `{entry['title']}`\n"
        f"- Event ID: `{entry['event_id'] or '—'}`\n"
        f"- Next due: `{entry['next_due_date'] or '—'}`"
    )
    return gr.update(value="### History Detail"), gr.update(value=body)


def _trash_detail_updates(selected_trash_id: str):
    if not selected_trash_id:
        return (
            gr.update(value="### Trash Detail"),
            gr.update(value="Select a deleted item from the table."),
            gr.update(interactive=False),
            gr.update(interactive=False),
        )
    event = find_event(selected_trash_id)
    body = (
        f"- Title: `{event['title']}`\n"
        f"- Category: `{event['category']}`\n"
        f"- Deleted-from state: `{event.get('deleted_from_status') or 'paused'}`\n"
        f"- Next due: `{event['next_due_date']}`\n"
        f"- Last completed: `{event['last_completed_at'] or '—'}`"
    )
    return (
        gr.update(value=f"### {event['title']}"),
        gr.update(value=body),
        gr.update(interactive=True),
        gr.update(interactive=True),
    )


def _table_refresh_outputs():
    item_rows, item_row_ids = _item_rows_and_ids()
    history_rows, history_entries = _history_rows_and_entries()
    trash_rows, trash_row_ids = _trash_rows_and_ids()
    return (
        item_rows,
        item_row_ids,
        history_rows,
        history_entries,
        trash_rows,
        trash_row_ids,
        gr.update(interactive=bool(trash_rows)),
    )


def _status_message(message: str) -> gr.Update:
    return gr.update(value=message)


def _handle_item_table_select(rows, evt: gr.SelectData, item_row_ids: list[str]):
    selected_item_id = _selected_table_row(rows, evt, item_row_ids)
    return (
        selected_item_id,
        "view",
        *_item_detail_updates(selected_item_id, "view"),
        _status_message(f"Selected `{selected_item_id}`." if selected_item_id else "No item selected."),
    )


def _handle_history_table_select(rows, evt: gr.SelectData, history_entries: list[dict[str, str]]):
    if evt is None or evt.index is None:
        return -1, *_history_detail_updates(-1, history_entries), _status_message("No history row selected.")
    row_index = evt.index[0] if isinstance(evt.index, (list, tuple)) else evt.index
    if row_index is None or row_index < 0 or row_index >= len(history_entries):
        return -1, *_history_detail_updates(-1, history_entries), _status_message("No history row selected.")
    return row_index, *_history_detail_updates(row_index, history_entries), _status_message("Selected a history row.")


def _handle_trash_table_select(rows, evt: gr.SelectData, trash_row_ids: list[str]):
    selected_trash_id = _selected_table_row(rows, evt, trash_row_ids)
    return (
        selected_trash_id,
        *_trash_detail_updates(selected_trash_id),
        _status_message(f"Selected trash item `{selected_trash_id}`." if selected_trash_id else "No trash item selected."),
    )


def _start_create_item():
    return (
        "",
        "create",
        *_item_detail_updates("", "create"),
        _status_message("Ready to create a new item."),
    )


def _load_selected_item(selected_item_id: str):
    if not selected_item_id:
        raise gr.Error("Select an item first.")
    return (
        selected_item_id,
        "view",
        *_item_detail_updates(selected_item_id, "view"),
        _status_message(f"Loaded `{selected_item_id}`."),
    )


def _cancel_item_edit(selected_item_id: str, mode: str):
    if mode == "create":
        return (
            "",
            "view",
            *_item_detail_updates("", "view"),
            _status_message("Canceled new item."),
        )
    return (
        selected_item_id,
        "view",
        *_item_detail_updates(selected_item_id, "view"),
        _status_message("Canceled editing."),
    )


def _parse_import_into_form(raw: str, selected_item_id: str, mode: str):
    values = parse_import_block(raw)
    editing_mode = mode if mode in {"edit", "create"} else "create"
    return (
        selected_item_id if editing_mode == "edit" else "",
        editing_mode,
        *_item_detail_updates(selected_item_id if editing_mode == "edit" else "", editing_mode, True, raw),
        gr.update(value=values["title"], interactive=True),
        gr.update(value=values["category"], interactive=True),
        gr.update(value=values["notes"], interactive=True),
        gr.update(value=values["timezone"], interactive=True),
        gr.update(value=values["mode"], interactive=True),
        gr.update(value=values["schedule_type"], interactive=True),
        gr.update(value=int(values["schedule_interval"]), interactive=True),
        gr.update(value=values["start_date"], interactive=True),
        gr.update(value=bool(values["manual_due_override"]), interactive=True),
        gr.update(value=_due_hint_text(str(values["next_due_date"]), bool(values["manual_due_override"]))),
        gr.update(value=values["next_due_date"], visible=bool(values["manual_due_override"]), interactive=bool(values["manual_due_override"])),
        gr.update(value=values["all_day"], interactive=True),
        gr.update(value=values["event_time"], visible=not bool(values["all_day"]), interactive=not bool(values["all_day"])),
        gr.update(value=values["reminder_offsets"], interactive=True),
        gr.update(value=values["calendar_enabled"], interactive=True),
        gr.update(value=values["calendar_name"], visible=bool(values["calendar_enabled"]), interactive=bool(values["calendar_enabled"])),
        gr.update(value=_calendar_target_text(bool(values["calendar_enabled"]), str(values["calendar_name"]))),
        gr.update(value=values["status"], interactive=True),
        _status_message("Parsed import block into the detail form."),
    )


def _save_item(
    selected_item_id: str,
    mode: str,
    title: str,
    category: str,
    notes: str,
    timezone: str,
    mode_value: str,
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
):
    payload = validate_payload(
        title=title,
        category=category,
        notes=notes,
        timezone=timezone,
        mode=mode_value,
        schedule_type=schedule_type,
        schedule_interval=int(schedule_interval),
        start_date=start_date,
        next_due_date=next_due_date,
        manual_due_override=manual_due_override,
        all_day=all_day,
        event_time=event_time,
        reminder_offsets=reminder_offsets,
        calendar_enabled=calendar_enabled,
        calendar_name=calendar_name,
        status=status,
    )
    if mode == "create" or not selected_item_id:
        event = create_event(payload)
        message = f"Created `{event['title']}`."
    else:
        event = update_event(selected_item_id, payload)
        message = f"Updated `{event['title']}`."
    table_updates = _table_refresh_outputs()
    return (
        event["id"],
        "view",
        *table_updates,
        *_item_detail_updates(event["id"], "view"),
        _status_message(message),
    )


def _handle_item_action(action: str, selected_item_id: str):
    if not selected_item_id:
        raise gr.Error("Select an item first.")
    if not action:
        raise gr.Error("Pick an action first.")

    if action == "Edit":
        return (
            selected_item_id,
            "edit",
            *_table_refresh_outputs(),
            *_item_detail_updates(selected_item_id, "edit"),
            _status_message("Editing selected item."),
        )

    if action == "Complete":
        event, message = complete_event(selected_item_id)
        next_selected = event["id"]
    elif action == "Start Next Round":
        event, message = start_next_round(selected_item_id)
        next_selected = event["id"]
    elif action == "Delete":
        _, message = delete_event(selected_item_id)
        next_selected = ""
    elif action == "Sync to Calendar":
        message = sync_selected_event(selected_item_id)
        next_selected = selected_item_id
    elif action == "Clear Calendar":
        message = clear_selected_event(selected_item_id)
        next_selected = selected_item_id
    else:
        raise gr.Error(f"Unsupported action: {action}")

    table_updates = _table_refresh_outputs()
    return (
        next_selected,
        "view",
        *table_updates,
        *_item_detail_updates(next_selected, "view"),
        _status_message(message),
    )


def _restore_from_trash(selected_trash_id: str):
    if not selected_trash_id:
        raise gr.Error("Select a deleted item first.")
    event, message = restore_deleted_event(selected_trash_id)
    table_updates = _table_refresh_outputs()
    return (
        "事项",
        event["id"],
        "view",
        "",
        *table_updates,
        *_section_visibility_updates("事项"),
        *_item_detail_updates(event["id"], "view"),
        *_history_detail_updates(-1, table_updates[3]),
        *_trash_detail_updates(""),
        _status_message(message),
    )


def _delete_from_trash(selected_trash_id: str):
    if not selected_trash_id:
        raise gr.Error("Select a deleted item first.")
    message = permanently_delete_event(selected_trash_id)
    table_updates = _table_refresh_outputs()
    return (
        "",
        *table_updates,
        *_trash_detail_updates(""),
        _status_message(message),
    )


def _empty_trash_action():
    message = empty_trash()
    table_updates = _table_refresh_outputs()
    return (
        "",
        *table_updates,
        *_trash_detail_updates(""),
        _status_message(message),
    )


def _switch_section(section: str, selected_item_id: str, item_mode: str, selected_history_index: int, history_entries, selected_trash_id: str):
    return (
        *_section_visibility_updates(section),
        *_item_detail_updates(selected_item_id, item_mode),
        *_history_detail_updates(selected_history_index, history_entries),
        *_trash_detail_updates(selected_trash_id),
        _status_message(f"Viewing {section}."),
    )


def build_app() -> gr.Blocks:
    item_rows, item_row_ids = _item_rows_and_ids()
    history_rows, history_entries = _history_rows_and_entries()
    trash_rows, trash_row_ids = _trash_rows_and_ids()

    with gr.Blocks(title="Recurring Tracker", theme=gr.themes.Soft()) as app:
        selected_item_id = gr.State("")
        selected_history_index = gr.State(-1)
        selected_trash_id = gr.State("")
        item_mode = gr.State("view")
        item_row_ids_state = gr.State(item_row_ids)
        history_entries_state = gr.State(history_entries)
        trash_row_ids_state = gr.State(trash_row_ids)

        gr.Markdown("# Recurring Tracker")
        status_banner = gr.Markdown("Ready.")

        with gr.Row(equal_height=False):
            with gr.Column(scale=1, min_width=180):
                section_nav = gr.Radio(SECTIONS, value="事项", label="Sections")

            with gr.Column(scale=3, min_width=520):
                with gr.Column(visible=True) as items_table_group:
                    with gr.Row():
                        new_item_button = gr.Button("New Item", variant="primary")
                        load_item_button = gr.Button("Load Selected", interactive=False)
                    items_table = gr.Dataframe(
                        label="事项",
                        headers=ITEM_TABLE_HEADERS,
                        value=item_rows,
                        wrap=True,
                        interactive=False,
                    )

                with gr.Column(visible=False) as history_table_group:
                    history_table = gr.Dataframe(
                        label="历史",
                        headers=HISTORY_TABLE_HEADERS,
                        value=history_rows,
                        wrap=True,
                        interactive=False,
                    )

                with gr.Column(visible=False) as trash_table_group:
                    with gr.Row():
                        empty_trash_button = gr.Button("Empty Trash", variant="stop", interactive=bool(trash_rows))
                    trash_table = gr.Dataframe(
                        label="垃圾箱",
                        headers=ITEM_TABLE_HEADERS,
                        value=trash_rows,
                        wrap=True,
                        interactive=False,
                    )

            with gr.Column(scale=2, min_width=420):
                with gr.Column(visible=True) as item_detail_group:
                    item_detail_title = gr.Markdown("### Item Detail")
                    item_detail_meta = gr.Markdown("Select an item from the table, or click `New Item`.")
                    with gr.Row():
                        more_actions = gr.Dropdown(label="No actions", choices=[], value=None, interactive=False)
                        apply_action_button = gr.Button("Apply", interactive=False)
                    import_enabled = gr.Checkbox(label="启用粘贴导入", value=False, visible=False)
                    with gr.Group(visible=False) as import_group:
                        import_text = gr.Textbox(label="Paste Import Block", lines=8)
                        parse_import_button = gr.Button("Parse and Fill Form")
                    with gr.Accordion("基本信息", open=True):
                        title = gr.Textbox(label="Title", interactive=False)
                        category = gr.Textbox(label="Category", interactive=False)
                        notes = gr.Textbox(label="Notes", lines=4, interactive=False)
                        timezone = gr.Textbox(label="Timezone", interactive=False)
                    with gr.Accordion("周期规则", open=False):
                        mode_value = gr.Dropdown(label="Mode", choices=["rolling", "fixed"], interactive=False)
                        schedule_type = gr.Dropdown(label="Schedule Type", choices=["every_n_days", "monthly", "yearly"], interactive=False)
                        schedule_interval = gr.Number(label="Schedule Interval", precision=0, interactive=False)
                        start_date = gr.Textbox(label="Start Date", interactive=False)
                        manual_due_override = gr.Checkbox(label="Manual Next Due Override", interactive=False)
                        next_due_hint = gr.Markdown(_due_hint_text(default_form_values()["next_due_date"], False))
                        next_due_date = gr.Textbox(label="Next Due Date", visible=False, interactive=False)
                    with gr.Accordion("提醒设置", open=False):
                        reminder_offsets = gr.Textbox(label="Reminder Offsets (days)", interactive=False)
                        all_day = gr.Checkbox(label="All-day event", interactive=False)
                        event_time = gr.Textbox(label="Time (HH:MM)", visible=False, interactive=False)
                    with gr.Accordion("同步设置", open=False):
                        calendar_enabled = gr.Checkbox(label="Sync to Calendar", interactive=False)
                        calendar_name = gr.Textbox(label="Calendar Name", interactive=False)
                        calendar_target = gr.Markdown(_calendar_target_text(True, DEFAULT_CALENDAR_NAME))
                        status = gr.Dropdown(label="Status", choices=[LIFECYCLE_IN_PROGRESS, LIFECYCLE_PAUSED], interactive=False)
                        last_completed_at = gr.Textbox(label="Last Completed At", interactive=False)
                    with gr.Row():
                        save_button = gr.Button("Save", visible=False, variant="primary")
                        cancel_button = gr.Button("Cancel", visible=False)

                with gr.Column(visible=False) as history_detail_group:
                    history_detail_title = gr.Markdown("### History Detail")
                    history_detail_body = gr.Markdown("Select a log row from the table.")

                with gr.Column(visible=False) as trash_detail_group:
                    trash_detail_title = gr.Markdown("### Trash Detail")
                    trash_detail_body = gr.Markdown("Select a deleted item from the table.")
                    with gr.Row():
                        restore_trash_button = gr.Button("Restore", interactive=False)
                        delete_trash_button = gr.Button("Delete Permanently", interactive=False, variant="stop")

        item_detail_outputs = [
            item_detail_title,
            item_detail_meta,
            more_actions,
            apply_action_button,
            import_enabled,
            import_group,
            import_text,
            title,
            category,
            notes,
            timezone,
            mode_value,
            schedule_type,
            schedule_interval,
            start_date,
            manual_due_override,
            next_due_hint,
            next_due_date,
            all_day,
            event_time,
            reminder_offsets,
            calendar_enabled,
            calendar_name,
            calendar_target,
            status,
            last_completed_at,
            save_button,
            cancel_button,
        ]

        table_outputs = [
            items_table,
            item_row_ids_state,
            history_table,
            history_entries_state,
            trash_table,
            trash_row_ids_state,
            empty_trash_button,
        ]

        section_outputs = [
            items_table_group,
            history_table_group,
            trash_table_group,
            item_detail_group,
            history_detail_group,
            trash_detail_group,
        ]

        section_nav.change(
            fn=_switch_section,
            inputs=[section_nav, selected_item_id, item_mode, selected_history_index, history_entries_state, selected_trash_id],
            outputs=[
                *section_outputs,
                *item_detail_outputs,
                history_detail_title,
                history_detail_body,
                trash_detail_title,
                trash_detail_body,
                restore_trash_button,
                delete_trash_button,
                status_banner,
            ],
        )

        items_table.select(
            fn=_handle_item_table_select,
            inputs=[items_table, item_row_ids_state],
            outputs=[selected_item_id, item_mode, *item_detail_outputs, status_banner],
        )

        history_table.select(
            fn=_handle_history_table_select,
            inputs=[history_table, history_entries_state],
            outputs=[selected_history_index, history_detail_title, history_detail_body, status_banner],
        )

        trash_table.select(
            fn=_handle_trash_table_select,
            inputs=[trash_table, trash_row_ids_state],
            outputs=[selected_trash_id, trash_detail_title, trash_detail_body, restore_trash_button, delete_trash_button, status_banner],
        )

        new_item_button.click(
            fn=_start_create_item,
            outputs=[selected_item_id, item_mode, *item_detail_outputs, status_banner],
        )

        load_item_button.click(
            fn=_load_selected_item,
            inputs=[selected_item_id],
            outputs=[selected_item_id, item_mode, *item_detail_outputs, status_banner],
        )

        apply_action_button.click(
            fn=_handle_item_action,
            inputs=[more_actions, selected_item_id],
            outputs=[selected_item_id, item_mode, *table_outputs, *item_detail_outputs, status_banner],
        )

        parse_import_button.click(
            fn=_parse_import_into_form,
            inputs=[import_text, selected_item_id, item_mode],
            outputs=[
                selected_item_id,
                item_mode,
                *item_detail_outputs[:7],
                title,
                category,
                notes,
                timezone,
                mode_value,
                schedule_type,
                schedule_interval,
                start_date,
                manual_due_override,
                next_due_hint,
                next_due_date,
                all_day,
                event_time,
                reminder_offsets,
                calendar_enabled,
                calendar_name,
                calendar_target,
                status,
                status_banner,
            ],
        )

        save_button.click(
            fn=_save_item,
            inputs=[
                selected_item_id,
                item_mode,
                title,
                category,
                notes,
                timezone,
                mode_value,
                schedule_type,
                schedule_interval,
                start_date,
                next_due_date,
                manual_due_override,
                all_day,
                event_time,
                reminder_offsets,
                calendar_enabled,
                calendar_name,
                status,
            ],
            outputs=[selected_item_id, item_mode, *table_outputs, *item_detail_outputs, status_banner],
        )

        cancel_button.click(
            fn=_cancel_item_edit,
            inputs=[selected_item_id, item_mode],
            outputs=[selected_item_id, item_mode, *item_detail_outputs, status_banner],
        )

        restore_trash_button.click(
            fn=_restore_from_trash,
            inputs=[selected_trash_id],
            outputs=[
                section_nav,
                selected_item_id,
                item_mode,
                selected_trash_id,
                *table_outputs,
                *section_outputs,
                *item_detail_outputs,
                history_detail_title,
                history_detail_body,
                trash_detail_title,
                trash_detail_body,
                restore_trash_button,
                delete_trash_button,
                status_banner,
            ],
        )

        delete_trash_button.click(
            fn=_delete_from_trash,
            inputs=[selected_trash_id],
            outputs=[selected_trash_id, *table_outputs, trash_detail_title, trash_detail_body, restore_trash_button, delete_trash_button, status_banner],
        )

        empty_trash_button.click(
            fn=_empty_trash_action,
            outputs=[selected_trash_id, *table_outputs, trash_detail_title, trash_detail_body, restore_trash_button, delete_trash_button, status_banner],
        )

        import_enabled.change(
            fn=_import_section_update,
            inputs=[import_enabled],
            outputs=[import_group],
        )

        start_date.change(
            fn=_refresh_due_controls,
            inputs=[start_date, schedule_type, schedule_interval, manual_due_override, next_due_date],
            outputs=[next_due_hint, next_due_date],
        )
        schedule_type.change(
            fn=_refresh_due_controls,
            inputs=[start_date, schedule_type, schedule_interval, manual_due_override, next_due_date],
            outputs=[next_due_hint, next_due_date],
        )
        schedule_interval.change(
            fn=_refresh_due_controls,
            inputs=[start_date, schedule_type, schedule_interval, manual_due_override, next_due_date],
            outputs=[next_due_hint, next_due_date],
        )
        manual_due_override.change(
            fn=_toggle_manual_due_controls,
            inputs=[start_date, schedule_type, schedule_interval, manual_due_override, next_due_date],
            outputs=[next_due_hint, next_due_date],
        )
        next_due_date.change(
            fn=lambda due, manual: _due_hint_text(due, manual),
            inputs=[next_due_date, manual_due_override],
            outputs=[next_due_hint],
        )
        all_day.change(
            fn=lambda flag, value: gr.update(value="" if flag else value, visible=not flag, interactive=not flag),
            inputs=[all_day, event_time],
            outputs=[event_time],
        )
        calendar_enabled.change(
            fn=_refresh_calendar_controls,
            inputs=[calendar_enabled, calendar_name],
            outputs=[calendar_name, calendar_target, calendar_target],
        )

    return app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run recurring tracker web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7861)
    return parser.parse_args()


def main() -> int:
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    args = parse_args()
    app = build_app()
    app.launch(server_name=args.host, server_port=args.port, share=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
