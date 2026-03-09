from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

try:
    from . import tracker
except ImportError:
    import tracker  # type: ignore


PAGE_MARKER_RE = re.compile(r"^\d+\s*/\s*\d+$")
ROW_NUMBER_RE = re.compile(r"^\d+$")
ROW_INLINE_RE = re.compile(r"^(?P<row>\d{1,2})\s+(?P<body>.+)$")
DATE_RANGE_RE = re.compile(
    r"(?P<month>\d{1,2})\s*月\s*(?P<day1>\d{1,2})\s*日"
    r"(?:\s*至\s*(?:(?P<month2>\d{1,2})\s*月\s*)?(?P<day2>\d{1,2})\s*日?)?"
    r"(?:（[^）]*）)?"
    r"(?:\s*(?P<period>上午|下午))?"
    r"(?:\s*(?P<time>\d{1,2}:\d{2}))?"
    r"(?:\s*(?P<deadline>前))?"
)
AMBIGUOUS_TIME_RE = re.compile(
    r"(?:\d{1,2}\s*月\s*(?:上旬|中旬|下旬))|待定|另行通知|审毕业后|审学位前|上旬|中旬|下旬"
)
FOOTNOTE_MARKER_RE = re.compile(r"[①②③④⑤⑥⑦⑧⑨]")


def _normalize_line(line: str) -> str:
    line = line.replace("\u3000", " ")
    line = re.sub(r"\s+", " ", line)
    return line.strip()


def _is_heading_line(line: str) -> bool:
    compact = line.replace(" ", "")
    return compact in {"序", "号", "序号项目时间节点备注", "项目时间节点备注", "时间节点备注", "项目信息"}


def _find_document_title(lines: list[str]) -> str:
    for line in lines:
        if PAGE_MARKER_RE.match(line):
            continue
        if line.startswith("【"):
            continue
        if _is_heading_line(line):
            continue
        if ROW_NUMBER_RE.match(line):
            continue
        return line
    return "Document Import"


def suggest_calendar_name(raw: str) -> str:
    lines = [_normalize_line(line) for line in raw.splitlines()]
    title = _find_document_title([line for line in lines if line])
    title = title.strip("｜|")

    year_month_match = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月", raw)
    if year_month_match:
        year = year_month_match.group(1)
        month = int(year_month_match.group(2))
        base_title = re.sub(r"（[^）]*\d{4}\s*年[^）]*）", "", title).strip()
        base_title = re.sub(r"\s+", "", base_title)
        if base_title:
            return f"{year}年{month}月{base_title}"

    cleaned = re.sub(r"[（(].*?[）)]", "", title)
    cleaned = re.sub(r"\s+", "", cleaned).strip("｜|")
    return cleaned or tracker.DEFAULT_CALENDAR_NAME


def _infer_year(raw: str, *, today: date) -> int:
    match = re.search(r"(\d{4})\s*年", raw)
    if match:
        return int(match.group(1))
    return today.year


def _clean_title(parts: list[str]) -> str:
    title = " ".join(part for part in parts if part).strip()
    title = FOOTNOTE_MARKER_RE.sub("", title)
    title = re.sub(r"\s+", " ", title)
    title = re.sub(r"\s*[；;]+\s*", "；", title)
    title = title.strip("；;，,。 ")
    return title


def _split_line_around_time(line: str) -> tuple[str, str, str]:
    exact_match = DATE_RANGE_RE.search(line)
    if exact_match:
        return line[: exact_match.start()].strip(), exact_match.group(0).strip(), line[exact_match.end() :].strip()

    ambiguous_match = AMBIGUOUS_TIME_RE.search(line)
    if ambiguous_match:
        return line[: ambiguous_match.start()].strip(), line[ambiguous_match.start() :].strip(), ""

    return line.strip(), "", ""


def _parse_rows(raw: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    in_table = False

    def finalize_current() -> None:
        nonlocal current
        if not current:
            return
        current["title"] = _clean_title(current["title_parts"])
        current["remarks"] = " ".join(part for part in current["remark_parts"] if part).strip()
        rows.append(current)
        current = None

    for raw_line in raw.splitlines():
        line = _normalize_line(raw_line)
        if not line or PAGE_MARKER_RE.match(line):
            continue
        if line.startswith("【说明】") or line.startswith("【注意】"):
            break
        if _is_heading_line(line):
            in_table = True
            continue
        if not in_table:
            continue

        if ROW_NUMBER_RE.match(line):
            finalize_current()
            current = {
                "row_number": line,
                "title_parts": [],
                "time_text": "",
                "remark_parts": [],
            }
            continue

        inline_match = ROW_INLINE_RE.match(line)
        if inline_match and not PAGE_MARKER_RE.match(line):
            body = inline_match.group("body").strip()
            if body.startswith("月"):
                inline_match = None
            else:
                finalize_current()
                current = {
                    "row_number": inline_match.group("row"),
                    "title_parts": [],
                    "time_text": "",
                    "remark_parts": [],
                }
                line = body

        if current is None:
            continue

        before, time_text, after = _split_line_around_time(line)
        if time_text and not current["time_text"]:
            if before:
                current["title_parts"].append(before)
            current["time_text"] = time_text
            if after:
                current["remark_parts"].append(after)
            continue

        target = "remark_parts" if current["time_text"] else "title_parts"
        current[target].append(line)

    finalize_current()
    return rows


def _parse_due_fields(time_text: str, *, year: int) -> dict[str, Any]:
    time_text = time_text.strip()
    exact_match = DATE_RANGE_RE.search(time_text)
    if exact_match:
        month = int(exact_match.group("month"))
        end_month = int(exact_match.group("month2") or month)
        end_day = int(exact_match.group("day2") or exact_match.group("day1"))
        due_date = f"{year:04d}-{end_month:02d}-{end_day:02d}"
        event_time = exact_match.group("time") or ""
        notes: list[str] = []
        if exact_match.group("period") and not event_time:
            notes.append(f"时间说明：{exact_match.group('period')}")
        if exact_match.group("deadline"):
            notes.append("文档中表述为截止前完成。")
        return {
            "due_date": due_date,
            "all_day": not bool(event_time),
            "event_time": event_time,
            "source_time_text": time_text,
            "review_status": "ready",
            "review_note": " ".join(notes).strip(),
        }

    if time_text:
        return {
            "due_date": "",
            "all_day": True,
            "event_time": "",
            "source_time_text": time_text,
            "review_status": "ambiguous",
            "review_note": "Time node is not specific enough for automatic calendar import.",
        }

    return {
        "due_date": "",
        "all_day": True,
        "event_time": "",
        "source_time_text": "",
        "review_status": "missing",
        "review_note": "No time node detected.",
    }


def extract_document_plan(raw: str, *, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    rows = _parse_rows(raw)
    document_title = _find_document_title([_normalize_line(line) for line in raw.splitlines() if _normalize_line(line)])
    calendar_name = suggest_calendar_name(raw)
    year = _infer_year(raw, today=today)

    items: list[dict[str, Any]] = []
    for row in rows:
        due_fields = _parse_due_fields(row.get("time_text", ""), year=year)
        review_status = due_fields["review_status"]
        if due_fields["due_date"]:
            due_value = tracker.parse_iso_date(due_fields["due_date"])
            if due_value < today:
                review_status = "past"

        notes_parts = []
        if row.get("remarks"):
            notes_parts.append(row["remarks"])
        if due_fields["review_note"]:
            notes_parts.append(due_fields["review_note"])

        items.append(
            {
                "row_number": row.get("row_number", ""),
                "title": row.get("title", ""),
                "due_date": due_fields["due_date"],
                "all_day": due_fields["all_day"],
                "event_time": due_fields["event_time"],
                "source_time_text": due_fields["source_time_text"],
                "notes": " ".join(part for part in notes_parts if part).strip(),
                "review_status": review_status,
                "import_enabled": review_status == "ready",
            }
        )

    return {
        "document_title": document_title,
        "calendar_name": calendar_name,
        "timezone": "Asia/Shanghai",
        "workflow": "review_before_import",
        "items": items,
    }


def _find_existing_item(title: str, due_date: str, calendar_name: str) -> dict[str, Any] | None:
    for event in tracker.load_events():
        if event["title"] != title:
            continue
        if event["next_due_date"] != due_date:
            continue
        if event["calendar_name"] != calendar_name:
            continue
        if event["status"] == tracker.LIFECYCLE_DELETED:
            continue
        return event
    return None


def import_document_plan(plan: dict[str, Any], *, sync_calendar: bool = True) -> dict[str, Any]:
    calendar_name = str(plan.get("calendar_name", "")).strip() or tracker.DEFAULT_CALENDAR_NAME
    timezone = str(plan.get("timezone", "Asia/Shanghai")).strip() or "Asia/Shanghai"
    document_title = str(plan.get("document_title", "Document Import")).strip() or "Document Import"

    successes: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for item in plan.get("items", []):
        title = str(item.get("title", "")).strip()
        if not item.get("import_enabled", False):
            skipped.append({"title": title, "reason": "import_enabled is false"})
            continue
        due_date = str(item.get("due_date", "")).strip()
        if not due_date:
            skipped.append({"title": title, "reason": "due_date is missing"})
            continue

        try:
            payload = tracker.validate_payload(
                title=title,
                category="Document Import",
                notes="\n".join(
                    part
                    for part in (
                        str(item.get("notes", "")).strip(),
                        f"Source document: {document_title}",
                        f"Source time text: {str(item.get('source_time_text', '')).strip()}",
                    )
                    if part
                ),
                timezone=timezone,
                mode="fixed",
                schedule_type="yearly",
                schedule_interval=1,
                start_date=due_date,
                next_due_date=due_date,
                manual_due_override=True,
                all_day=bool(item.get("all_day", True)),
                event_time=str(item.get("event_time", "")).strip(),
                reminder_offsets=str(item.get("reminder_offsets", "-7,-3,-1,0")),
                calendar_enabled=bool(item.get("calendar_enabled", True)),
                calendar_name=str(item.get("calendar_name", calendar_name)).strip() or calendar_name,
                status=tracker.LIFECYCLE_IN_PROGRESS,
            )
            existing = _find_existing_item(payload["title"], payload["next_due_date"], payload["calendar_name"])
            if existing:
                event = tracker.update_event(existing["id"], payload)
                action = "updated"
            else:
                event = tracker.create_event(payload)
                action = "created"

            sync_message = ""
            if sync_calendar and payload["calendar_enabled"]:
                sync_message = tracker.sync_selected_event(event["id"])

            successes.append(
                {
                    "title": event["title"],
                    "event_id": event["id"],
                    "action": action,
                    "calendar_name": event["calendar_name"],
                    "sync_message": sync_message,
                }
            )
        except Exception as exc:
            failures.append({"title": title, "error": str(exc)})

    return {
        "ok": not failures,
        "calendar_name": calendar_name,
        "successes": successes,
        "skipped": skipped,
        "failures": failures,
    }


def plan_to_json(plan: dict[str, Any]) -> str:
    return json.dumps(plan, ensure_ascii=False, indent=2) + "\n"
