# Recurring Tracker MCP Server

Local stdio MCP server for `RecurringTracker`.

It exposes the recurring tracker backend as MCP tools for local agent workflows. The SwiftUI app is not required to run the server.

## Setup

```bash
tools/recurring_tracker_mcp/bootstrap.sh
```

## Run

```bash
.tools/recurring_tracker_mcp/.venv/bin/python tools/recurring_tracker_mcp/server.py
```

## Transport

- stdio only
- no HTTP or SSE transport
- no auth layer in v1

## Exposed Tools

- `list_items`
- `get_item`
- `create_item`
- `update_item`
- `parse_import`
- `complete_item`
- `start_next_round`
- `delete_item`
- `sync_calendar`
- `clear_calendar`
- `list_trash`
- `restore_item`
- `delete_permanently`
- `empty_trash`
- `list_history`
- bulk item operations for create, complete, sync, clear, restore, and delete flows

## Notes

- The server imports `tools/recurring_tracker/tracker.py` directly.
- The SwiftUI app is not involved in MCP calls.
- Calendar behavior follows the backend exactly.
