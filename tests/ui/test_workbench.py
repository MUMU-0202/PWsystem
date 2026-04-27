import unittest

from app.ui.workbench import (
    build_case_sections,
    build_case_view_sections,
    build_empty_state_copy,
    build_queue_items,
    build_tracking_card_summary,
)


class BuildQueueItemsTests(unittest.TestCase):
    def test_build_queue_items_keeps_compact_fields(self) -> None:
        rows = [
            {
                "sku": "HLV-025",
                "sales_code": "1947",
                "detail_key": "1947",
                "title": "HLV-025",
                "meta": "销售编码 1947",
                "action": "manual_review",
                "status": "low_price_pressure",
                "signal": "daily_ops",
                "owner": "Ava",
                "current_price": 19.99,
            }
        ]

        self.assertEqual(
            build_queue_items(rows),
            [
                {
                    "detail_key": "1947",
                    "title": "HLV-025",
                    "meta": "销售编码 1947",
                    "action": "manual_review",
                    "status": "low_price_pressure",
                    "signal": "daily_ops",
                    "selected": False,
                }
            ],
        )

    def test_build_queue_items_marks_selected_row(self) -> None:
        rows = [
            {
                "detail_key": "1947",
                "title": "HLV-025",
                "meta": "sales_code 1947",
                "action": "manual_review",
                "status": "low_price_pressure",
                "signal": "daily_ops",
            },
            {
                "detail_key": "3021",
                "title": "TDM-302",
                "meta": "sales_code 3021",
                "action": "follow_up",
                "status": "watch",
                "signal": "inventory",
            },
        ]

        self.assertEqual(
            build_queue_items(rows, selected_key="3021"),
            [
                {
                    "detail_key": "1947",
                    "title": "HLV-025",
                    "meta": "sales_code 1947",
                    "action": "manual_review",
                    "status": "low_price_pressure",
                    "signal": "daily_ops",
                    "selected": False,
                },
                {
                    "detail_key": "3021",
                    "title": "TDM-302",
                    "meta": "sales_code 3021",
                    "action": "follow_up",
                    "status": "watch",
                    "signal": "inventory",
                    "selected": True,
                },
            ],
        )


class BuildCaseSectionsTests(unittest.TestCase):
    def test_build_case_sections_returns_expected_order(self) -> None:
        sections = build_case_sections(has_history=True, has_charts=True)

        self.assertEqual(
            [section["key"] for section in sections],
            ["summary", "judgment", "evidence", "action"],
        )
        self.assertEqual(
            [section["title"] for section in sections],
            ["摘要层", "判断层", "证据层", "动作层"],
        )

    def test_build_case_sections_keeps_same_task1_skeleton_without_history_or_charts(self) -> None:
        sections = build_case_sections(has_history=False, has_charts=False)

        self.assertEqual(
            sections,
            [
                {"key": "summary", "title": "摘要层"},
                {"key": "judgment", "title": "判断层"},
                {"key": "evidence", "title": "证据层"},
                {"key": "action", "title": "动作层"},
            ],
        )
        self.assertIsNotNone(build_case_sections.__doc__)
        self.assertIn("Task 1", build_case_sections.__doc__)


class BuildCaseViewSectionsTests(unittest.TestCase):
    def test_build_case_view_sections_uses_four_layer_plan_for_single_case(self) -> None:
        sections = build_case_view_sections(
            detail_mode="单SKU详情",
            has_history=True,
            has_charts=True,
        )

        self.assertEqual(
            sections,
            [
                {
                    "key": "summary",
                    "title": "摘要层",
                    "blocks": ["status_overview", "price_overview", "sku_overview", "tag_overview"],
                },
                {
                    "key": "judgment",
                    "title": "判断层",
                    "blocks": ["recommendation", "score", "trend_summary"],
                },
                {
                    "key": "evidence",
                    "title": "证据层",
                    "blocks": ["competitors", "charts"],
                },
                {
                    "key": "action",
                    "title": "动作层",
                    "blocks": ["tracking_history", "tracking_form"],
                },
            ],
        )

    def test_build_case_view_sections_skips_four_layer_plan_for_overview_mode(self) -> None:
        self.assertEqual(
            build_case_view_sections(
                detail_mode="筛选结果总览",
                has_history=True,
                has_charts=True,
            ),
            [],
        )


class BuildTrackingCardSummaryTests(unittest.TestCase):
    def test_falls_back_to_link_analysis_summary_when_sku_analysis_missing(self) -> None:
        record = {
            "sales_code": "1947",
            "sku": "HLV-025",
            "sku_analysis": "",
            "link_analysis_summary": "Link view says competitor undercut is stable.",
            "issue_tags": ["low_price_threat", "daily_ops"],
        }

        self.assertEqual(
            build_tracking_card_summary(record),
            {
                "summary": "Link view says competitor undercut is stable.",
                "tags": ["low_price_threat", "daily_ops"],
            },
        )


class BuildEmptyStateCopyTests(unittest.TestCase):
    def test_returns_copy_for_missing_tracking_history(self) -> None:
        self.assertEqual(
            build_empty_state_copy("tracking_history"),
            "当前 SKU 暂无导入的历史运营跟踪记录。",
        )

    def test_returns_copy_for_missing_competitors(self) -> None:
        self.assertEqual(
            build_empty_state_copy("competitors"),
            "暂无直接竞品信息。",
        )

    def test_returns_copy_for_missing_item_id_rows(self) -> None:
        self.assertEqual(
            build_empty_state_copy("item_id_rows"),
            "当前没有可编辑的 item id 行，请先补充链接信息。",
        )


if __name__ == "__main__":
    unittest.main()
