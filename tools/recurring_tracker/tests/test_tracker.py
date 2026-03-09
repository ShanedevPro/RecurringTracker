import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.recurring_tracker import document_workflow
from tools.recurring_tracker import tracker


class TrackerManualDueOverrideTests(unittest.TestCase):
    def test_complete_clears_manual_due_override_for_next_round(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_root = Path(tmpdir)
            with patch.object(tracker, "repo_root", return_value=temp_root):
                payload = tracker.validate_payload(
                    title="Manual Override Item",
                    category="QA",
                    notes="",
                    timezone="Asia/Shanghai",
                    mode="rolling",
                    schedule_type="every_n_days",
                    schedule_interval=45,
                    start_date="2026-03-08",
                    next_due_date="2026-05-01",
                    manual_due_override=True,
                    all_day=True,
                    event_time="",
                    reminder_offsets="-7,0",
                    calendar_enabled=False,
                    calendar_name=tracker.DEFAULT_CALENDAR_NAME,
                    status=tracker.LIFECYCLE_IN_PROGRESS,
                )

                event = tracker.create_event(payload)
                completed_event, _ = tracker.complete_event(event["id"], "2026-03-08")

                self.assertFalse(completed_event["manual_due_override"])
                self.assertEqual(completed_event["completion_state"], tracker.COMPLETION_DONE)
                self.assertEqual(completed_event["next_due_date"], "2026-04-22")

    def test_calendar_markers_use_public_scheme(self) -> None:
        payload = tracker.validate_payload(
            title="Filter Replacement",
            category="QA",
            notes="",
            timezone="Asia/Shanghai",
            mode="rolling",
            schedule_type="every_n_days",
            schedule_interval=45,
            start_date="2026-03-08",
            next_due_date="2026-05-01",
            manual_due_override=False,
            all_day=True,
            event_time="",
            reminder_offsets="-7,0",
            calendar_enabled=True,
            calendar_name=tracker.DEFAULT_CALENDAR_NAME,
            status=tracker.LIFECYCLE_IN_PROGRESS,
        )

        entries = tracker.scheduled_entries({"id": "evt-123", **payload})
        completed = tracker.completion_entry({"id": "evt-123", **payload}, tracker.parse_iso_date("2026-03-08"))

        self.assertTrue(all(entry["url"].startswith("recurringtracker://") for entry in entries))
        self.assertTrue(completed["url"].startswith("recurringtracker://"))


class DocumentWorkflowTests(unittest.TestCase):
    def test_extract_document_plan_marks_ready_and_ambiguous_items(self) -> None:
        raw = """
1 / 2
设施维护计划（2026 年 6 月执行）
序
号
项 目 时间节点 备注
9
提交空调滤芯更换申请
5 月 6 日至 8 日 17:00 前 路径：内部门户-设施-维护申请
11
设备巡检窗口
5 月中旬 由运营团队安排，具体时间待定
【说明】
"""
        plan = document_workflow.extract_document_plan(raw, today=tracker.parse_iso_date("2026-03-09"))

        self.assertEqual(plan["calendar_name"], "2026年6月设施维护计划")
        self.assertEqual(len(plan["items"]), 2)

        ready_item = plan["items"][0]
        self.assertEqual(ready_item["title"], "提交空调滤芯更换申请")
        self.assertEqual(ready_item["due_date"], "2026-05-08")
        self.assertEqual(ready_item["event_time"], "17:00")
        self.assertTrue(ready_item["import_enabled"])

        ambiguous_item = plan["items"][1]
        self.assertEqual(ambiguous_item["review_status"], "ambiguous")
        self.assertFalse(ambiguous_item["import_enabled"])

    def test_import_document_plan_uses_suggested_calendar_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_root = Path(tmpdir)
            plan = {
                "document_title": "设施维护计划（2026 年 6 月执行）",
                "calendar_name": "2026年6月设施维护计划",
                "timezone": "Asia/Shanghai",
                "items": [
                    {
                        "title": "提交空调滤芯更换申请",
                        "due_date": "2026-05-08",
                        "all_day": False,
                        "event_time": "17:00",
                        "source_time_text": "5 月 6 日至 8 日 17:00 前",
                        "notes": "路径：内部门户-设施-维护申请",
                        "import_enabled": True,
                    }
                ],
            }

            with patch.object(tracker, "repo_root", return_value=temp_root):
                result = document_workflow.import_document_plan(plan, sync_calendar=False)
                event = tracker.load_events()[0]

                self.assertTrue(result["ok"])
                self.assertEqual(event["calendar_name"], "2026年6月设施维护计划")
                self.assertEqual(event["next_due_date"], "2026-05-08")
                self.assertEqual(event["time"], "17:00")


if __name__ == "__main__":
    unittest.main()
