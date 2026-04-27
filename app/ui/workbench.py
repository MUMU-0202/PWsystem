from __future__ import annotations


QUEUE_ITEM_FIELDS = (
    "detail_key",
    "title",
    "meta",
    "action",
    "status",
    "signal",
)


def build_queue_items(rows: list[dict], selected_key: str | None = None) -> list[dict]:
    items: list[dict] = []
    for row in rows:
        item = {field: row.get(field) for field in QUEUE_ITEM_FIELDS}
        item["selected"] = item["detail_key"] == selected_key
        items.append(item)
    return items


def build_case_sections(*, has_history: bool, has_charts: bool) -> list[dict]:
    """Return the stable four-section workbench skeleton for Task 1.

    Task 1 only establishes the fixed summary, judgment, evidence, and action
    sections. ``has_history`` and ``has_charts`` stay in the public signature so
    later tasks can wire real conditional UI state through the same entry point,
    but they do not change the returned skeleton yet.
    """
    return [
        {"key": "summary", "title": "摘要层"},
        {"key": "judgment", "title": "判断层"},
        {"key": "evidence", "title": "证据层"},
        {"key": "action", "title": "动作层"},
    ]


def build_case_view_sections(
    *,
    detail_mode: str,
    has_history: bool,
    has_charts: bool,
) -> list[dict]:
    if detail_mode != "单SKU详情":
        return []

    block_map = {
        "summary": ["status_overview", "price_overview", "sku_overview", "tag_overview"],
        "judgment": ["recommendation", "score", "trend_summary"],
        "evidence": ["competitors", "charts"],
        "action": ["tracking_history", "tracking_form"],
    }
    return [
        {**section, "blocks": block_map[section["key"]]}
        for section in build_case_sections(has_history=has_history, has_charts=has_charts)
    ]


def build_tracking_card_summary(record: dict) -> dict:
    summary = record.get("sku_analysis") or record.get("link_analysis_summary")
    return {
        "summary": summary,
        "tags": list(record.get("issue_tags") or []),
    }


def build_empty_state_copy(state_key: str) -> str:
    empty_states = {
        "tracking_history": "当前 SKU 暂无导入的历史运营跟踪记录。",
        "competitors": "暂无直接竞品信息。",
        "item_id_rows": "当前没有可编辑的 item id 行，请先补充链接信息。",
    }
    return empty_states[state_key]
