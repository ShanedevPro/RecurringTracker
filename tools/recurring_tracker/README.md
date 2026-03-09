# Recurring Tracker

Python backend and storage layer for the native macOS recurring task manager.

## Typical Uses

- home maintenance reminders
- subscription renewals
- document renewal windows
- periodic compliance or operations checklists

## Setup

From the repository root:

```bash
tools/recurring_tracker/bootstrap.sh
```

This installs a virtual environment at `.tools/recurring_tracker/.venv/`.

## Native App

Launch the desktop client with:

```bash
cd apps/RecurringTrackerMac
./run.sh
```

## UI Model

The active SwiftUI app includes:

- `Items` for live recurring entries
- `History` for lifecycle logs
- `Trash` for deleted entries that can be restored or purged
- detail-panel actions for `Edit`, `Complete`, `Start Next Round`, `Delete`, `Sync to Calendar`, and `Clear Calendar`
- paste-import inside the create/edit workflow

## Storage

Local-only runtime data is written under:

- `local/recurring_tracker/events.json`
- `local/recurring_tracker/calendar_sync.json`
- `local/recurring_tracker/history.json`

These files are gitignored and excluded from the public repository.

## Event Model

Each item supports:

- `rolling` mode, where the next due date is computed from the completion date
- `fixed` mode, where the next due date advances from the current due date
- lifecycle statuses:
  - `in_progress`
  - `paused`
  - `deleted`
- completion states:
  - `open`
  - `completed_pending_reset`
- schedule types:
  - `every_n_days`
  - `monthly`
  - `yearly`
- all-day or timed events
- custom reminder offsets such as `-14,-7,-3,0`

## Paste Import

The app supports a structured paste-import flow. Example:

```text
Title: Air Filter Replacement Window
Category: Home Ops
Timezone: Asia/Shanghai
Notes: Replace the HVAC air filter every 90 days.
Mode: rolling
Schedule Type: every_n_days
Schedule Interval: 90
Start Date: 2026-03-07
Manual Next Due Override: false
Next Due Date: auto
All-day event: true
Time:
Reminder Offsets (days): -30,-14,-7,-3,0
Sync to Calendar: true
Calendar Name: Task Loop Calendar
Status: in_progress
```

Supported boolean values include:

- `true` / `false`
- `yes` / `no`
- `勾上` / `不勾`

If `Manual Next Due Override` is false, `Next Due Date` is recalculated from the start date and schedule.
If it is true, the override applies only to the current round; after `Complete`, the next round returns to automatic scheduling.

## Document Workflow

For document-driven imports, use a two-step review flow.

1. Extract a review plan from raw text:

```bash
.tools/recurring_tracker/.venv/bin/python \
  tools/recurring_tracker/tracker_cli.py \
  extract-document-plan < examples/document-source.txt
```

This returns:

- a suggested `calendar_name`
- candidate items with `review_status`
- `import_enabled=true` only for future items with exact dates

2. Import the reviewed JSON plan:

```bash
.tools/recurring_tracker/.venv/bin/python \
  tools/recurring_tracker/tracker_cli.py \
  import-document-plan < examples/reviewed-plan.json
```

Only items marked with `import_enabled=true` are created or updated.

## Calendar Sync

Calendar sync uses a native macOS EventKit bridge, not AppleScript.

- The first sync triggers the standard Calendar permission prompt.
- If access is denied, re-enable it in `System Settings > Privacy & Security > Calendars`.
- The default target calendar is `Task Loop Calendar`.

Sync behavior:

- one due event per item
- one extra reminder event per negative offset
- `Complete` adds a permanent `<title> (Completed)` event and clears the old future reminders
- future reminders are recreated only when you explicitly sync the item again
- `Clear Calendar` removes synced entries for that item

The bridge tags created events with internal metadata so they can be updated without duplication.
