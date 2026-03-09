# RecurringTrackerMac

Native macOS front-end for the recurring tracker backend in `tools/recurring_tracker/`.

## Requirements

- macOS 14+
- Swift 5.9+
- The Python backend bootstrapped via `tools/recurring_tracker/bootstrap.sh`

## Run

```bash
cd apps/RecurringTrackerMac
./run.sh
```

## Architecture

- SwiftUI desktop UI with `NavigationSplitView`
- Invokes `tools/recurring_tracker/tracker_cli.py` for backend mutations and state export
- Reads and writes local state under `local/recurring_tracker/`

## Current Scope

- Items, history, and trash workspaces
- Search, status filters, due-date filters, and sorting
- Complete, start-next-round, edit, delete, restore, and purge flows
- Calendar sync and clear-calendar actions
- Paste-import for structured recurring items
