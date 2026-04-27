from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime
from statistics import mean, median

from sqlmodel import Session, select

from app.db.models import (
    MarketMonthSnapshot,
    OperationTrackingLink,
    OperationTrackingRawRow,
    OperationTrackingRecord,
    PWSnapshot,
    SKUListing,
    SKUOperationLog,
    SKURestriction,
    SKUScope,
    SKUTag,
)
from app.db.session import engine
from app.decision.pricing import build_pricing_metrics, build_pricing_score_result, decide_pricing_action


DIRECT_COMPETITOR = "直接竞品"


def format_int(value: float | int | None) -> int | None:
    if value is None:
        return None
    return int(round(value))


def format_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{value * 100:.2f}%"


def _scope_key(sales_code: str | None, sku: str | None) -> str | None:
    if sales_code:
        return f"sales_code::{sales_code}"
    if sku:
        return f"sku::{sku}"
    return None


def _direct_snapshots(session: Session) -> list[PWSnapshot]:
    return session.exec(
        select(PWSnapshot)
        .where(PWSnapshot.competitor_type == DIRECT_COMPETITOR)
        .order_by(PWSnapshot.stat_date.asc(), PWSnapshot.id.asc())
    ).all()


def _latest_direct_snapshots_by_key(snapshots: list[PWSnapshot]) -> dict[str, PWSnapshot]:
    latest_by_key: dict[str, PWSnapshot] = {}
    for snapshot in reversed(snapshots):
        key = _scope_key(snapshot.sales_code, snapshot.sku)
        if key is not None:
            latest_by_key.setdefault(key, snapshot)
    return latest_by_key


def _latest_direct_snapshots_by_sku(snapshots: list[PWSnapshot]) -> dict[str, PWSnapshot]:
    latest_by_sku: dict[str, PWSnapshot] = {}
    for snapshot in reversed(snapshots):
        latest_by_sku.setdefault(snapshot.sku, snapshot)
    return latest_by_sku


def _trend_series_by_key(snapshots: list[PWSnapshot], points: int = 7) -> dict[str, dict[str, list[float | int | None]]]:
    grouped: dict[str, list[PWSnapshot]] = defaultdict(list)
    for snapshot in snapshots:
        key = _scope_key(snapshot.sales_code, snapshot.sku)
        if key is not None:
            grouped[key].append(snapshot)

    trends: dict[str, dict[str, list[float | int | None]]] = {}
    for key, items in grouped.items():
        recent = items[-points:]
        trends[key] = {
            "近七天我方价格趋势": [item.my_price for item in recent],
            "近七天我方销量趋势": [format_int(item.my_sales_7d) for item in recent],
            "近七天对手销量趋势": [format_int(item.competitor_sales_7d) for item in recent],
            "近七天出单最好价趋势": [item.best_price for item in recent],
        }
    return trends


def _history_by_key(snapshots: list[PWSnapshot]) -> dict[str, list[PWSnapshot]]:
    grouped: dict[str, list[PWSnapshot]] = defaultdict(list)
    for snapshot in snapshots:
        key = _scope_key(snapshot.sales_code, snapshot.sku)
        if key is not None:
            grouped[key].append(snapshot)
    return grouped


def _history_by_sku(snapshots: list[PWSnapshot]) -> dict[str, list[PWSnapshot]]:
    grouped: dict[str, list[PWSnapshot]] = defaultdict(list)
    for snapshot in snapshots:
        grouped[snapshot.sku].append(snapshot)
    return grouped


def _trend_series_by_sku(snapshots: list[PWSnapshot], points: int = 7) -> dict[str, dict[str, list[float | int | None]]]:
    grouped: dict[str, list[PWSnapshot]] = defaultdict(list)
    for snapshot in snapshots:
        grouped[snapshot.sku].append(snapshot)

    trends: dict[str, dict[str, list[float | int | None]]] = {}
    for sku, items in grouped.items():
        recent = items[-points:]
        trends[sku] = {
            "近七天我方价格趋势": [item.my_price for item in recent],
            "近七天我方销量趋势": [format_int(item.my_sales_7d) for item in recent],
            "近七天对手销量趋势": [format_int(item.competitor_sales_7d) for item in recent],
            "近七天出单最好价趋势": [item.best_price for item in recent],
        }
    return trends


def get_rule_status(latest: PWSnapshot | None, restricted: bool) -> str:
    if restricted:
        return "亏本涨价"
    return "正常"


def get_market_status(latest: PWSnapshot | None) -> str:
    if latest is None:
        return "未发现直接对手"
    if (
        latest.low_price is not None
        and latest.my_price is not None
        and latest.low_price < latest.my_price
        and latest.my_share_7d is not None
        and latest.my_share_7d <= 0.2
    ):
        return "低价受压"
    if latest.low_price is not None and latest.my_price is not None and latest.low_price < latest.my_price:
        return "低价威胁"
    if latest.my_share_7d is not None and latest.my_share_7d >= 0.7:
        return "高市占稳定"
    return "竞争平稳"


def get_inventory_status(latest: PWSnapshot | None) -> str:
    if latest is not None and latest.stock_week_us is not None and latest.stock_week_us < 3:
        return "库存紧张"
    return "库存正常"


def build_recommendation(latest: PWSnapshot | None, restricted: bool) -> dict[str, str | float | None]:
    if latest is None:
        return {
            "action": "观察",
            "label": "未发现直接对手",
            "reason": "当前市场未识别到明确直接对手，可继续观察我方价格、市占与销量变化。",
            "suggested_price": None,
        }

    metrics = build_pricing_metrics(
        [latest],
        latest=latest,
        restricted=restricted,
        recent_action_labels=[],
    )
    decision = decide_pricing_action(metrics)
    return {
        "action": decision.action,
        "label": decision.label,
        "reason": decision.reason,
        "suggested_price": latest.my_price,
    }


def build_recommendation_from_history(
    history: list[PWSnapshot],
    *,
    restricted: bool,
    recent_action_labels: list[str] | None = None,
) -> dict[str, str | float | None]:
    latest = history[-1] if history else None
    if latest is None:
        return {
            "action": "观察",
            "label": "未发现直接对手",
            "reason": "当前市场未识别到明确直接对手，可继续观察我方价格、市占与销量变化。",
            "suggested_price": None,
        }

    metrics = build_pricing_metrics(
        history,
        latest=latest,
        restricted=restricted,
        recent_action_labels=recent_action_labels or [],
    )
    decision = decide_pricing_action(metrics)
    return {
        "action": decision.action,
        "label": decision.label,
        "reason": decision.reason,
        "suggested_price": latest.my_price,
    }


def get_dashboard_rows(limit: int = 500) -> list[dict]:
    with Session(engine) as session:
        scope_rows = session.exec(
            select(SKUScope).where(SKUScope.is_active.is_(True)).order_by(SKUScope.sales_code, SKUScope.sku)
        ).all()
        restriction_rows = session.exec(
            select(SKURestriction).where(SKURestriction.is_active.is_(True))
        ).all()
        restricted_sales_codes = {row.sales_code for row in restriction_rows if row.sales_code}
        restricted_skus = {
            row.sku for row in restriction_rows
        }
        snapshots = _direct_snapshots(session)
        latest_by_key = _latest_direct_snapshots_by_key(snapshots)
        latest_by_sku = _latest_direct_snapshots_by_sku(snapshots)
        history_by_key = _history_by_key(snapshots)
        history_by_sku = _history_by_sku(snapshots)
        trends_by_key = _trend_series_by_key(snapshots, points=7)
        trends_by_sku = _trend_series_by_sku(snapshots, points=7)

        rows: list[dict] = []
        for scope in scope_rows[:limit]:
            scope_key = _scope_key(scope.sales_code, scope.sku)
            snapshot = (
                latest_by_key.get(scope_key) if scope_key is not None else None
            ) or latest_by_sku.get(scope.sku)
            matched_history = (history_by_key.get(scope_key) if scope_key is not None else None) or history_by_sku.get(scope.sku, [])
            restricted = (scope.sales_code in restricted_sales_codes if scope.sales_code else False) or (
                scope.sku in restricted_skus
            )
            recommendation = build_recommendation_from_history(matched_history, restricted=restricted)
            trend = (
                trends_by_key.get(scope_key) if scope_key is not None else None
            ) or trends_by_sku.get(
                scope.sku,
                {
                    "近七天我方价格趋势": [],
                    "近七天我方销量趋势": [],
                    "近七天对手销量趋势": [],
                    "近七天出单最好价趋势": [],
                },
            )
            display_sku = snapshot.sku if snapshot is not None and snapshot.sku else scope.sku
            display_name = (
                snapshot.product_name
                if snapshot is not None and snapshot.product_name
                else scope.product_name
            )
            rows.append(
                {
                    "规则状态": get_rule_status(snapshot, restricted),
                    "市场状态": get_market_status(snapshot),
                    "库存状态": get_inventory_status(snapshot),
                    "建议动作": recommendation["action"],
                    "建议标签": recommendation["label"],
                    "销售编号": scope.sales_code,
                    "SKU": display_sku,
                    "中文名称": display_name,
                    "负责人": scope.owner,
                    "当前是否亏本": None if snapshot is None or snapshot.is_loss is None else ("是" if snapshot.is_loss else "否"),
                    "当前价格": None if snapshot is None else snapshot.my_price,
                    "库存周数(美国)": None if snapshot is None else snapshot.stock_week_us,
                    "自店销量7d": None if snapshot is None else format_int(snapshot.my_sales_7d),
                    "近七日对手销量": None if snapshot is None else format_int(snapshot.competitor_sales_7d),
                    "市占比7d": None if snapshot is None else format_percent(snapshot.my_share_7d),
                    "问题标签": None if snapshot is None else snapshot.issue_tag,
                    "出单最低价": None if snapshot is None else snapshot.low_price,
                    "出单最低销量": None if snapshot is None else format_int(snapshot.low_sales),
                    "出单最低ItemID": None if snapshot is None else snapshot.low_item_id,
                    "出单最低名称": None if snapshot is None else snapshot.low_name,
                    "出单最好价": None if snapshot is None else snapshot.best_price,
                    "出单最好销量": None if snapshot is None else format_int(snapshot.best_sales),
                    "出单最好ItemID": None if snapshot is None else snapshot.best_item_id,
                    "出单最好名称": None if snapshot is None else snapshot.best_name,
                    "统计日期": None if snapshot is None else snapshot.stat_date.isoformat(),
                    "近七天我方价格趋势": trend["近七天我方价格趋势"],
                    "近七天我方销量趋势": trend["近七天我方销量趋势"],
                    "近七天对手销量趋势": trend["近七天对手销量趋势"],
                    "近七天出单最好价趋势": trend["近七天出单最好价趋势"],
                    "_scope_sku": scope.sku,
                    "_detail_sales_code": scope.sales_code,
                    "_detail_key": scope.sales_code or scope.sku,
                }
            )
        return rows


def get_dashboard_metrics() -> dict[str, int]:
    rows = get_dashboard_rows(limit=5000)
    return {
        "scope_count": len(rows),
        "restriction_count": sum(1 for row in rows if row["规则状态"] == "亏本涨价"),
        "missing_count": sum(1 for row in rows if row["市场状态"] == "未发现直接对手"),
        "ready_count": sum(1 for row in rows if row["规则状态"] == "正常"),
    }


def build_trend_summary(history_rows: list[dict], latest: PWSnapshot | None, restricted: bool) -> list[str]:
    if latest is None:
        return ["当前市场未识别到明确直接对手，可继续观察我方价格、市占和销量变化。"]

    lines: list[str] = []
    if restricted:
        lines.append("该 SKU 命中禁止跟价名单，后续判断应以人工审核为主。")

    price_values = [row["当前价格"] for row in history_rows if row["当前价格"] is not None]
    if len(price_values) >= 2:
        delta = price_values[-1] - price_values[0]
        direction = "上升" if delta > 0 else "下降" if delta < 0 else "持平"
        base_price = price_values[0]
        delta_pct = None if base_price in (None, 0) else (delta / base_price) * 100
        if delta_pct is None:
            lines.append(f"最近 {len(price_values)} 次快照中，我方价格整体{direction}，变化 {delta:.2f} 美金。")
        else:
            lines.append(
                f"最近 {len(price_values)} 次快照中，我方价格整体{direction}，变化 {delta:.2f} 美金，环比{direction} {abs(delta_pct):.2f}%。"
            )

    share_values = [row["市占比7d"] for row in history_rows if row["市占比7d"] is not None]
    if len(share_values) >= 2:
        start_share = share_values[0] * 100
        end_share = share_values[-1] * 100
        delta_pct = end_share - start_share
        direction = "提升" if delta_pct > 0 else "回落" if delta_pct < 0 else "持平"
        lines.append(
            f"市占比整体{direction}，从 {start_share:.2f}% 变为 {end_share:.2f}%，变化 {abs(delta_pct):.2f} 个百分点。"
        )

    my_sales = [row["自店销量7d"] for row in history_rows if row["自店销量7d"] is not None]
    if my_sales:
        lines.append(f"近阶段自店销量均值约为 {int(round(mean(my_sales)))} 单。")

    if latest.low_price is not None and latest.my_price is not None:
        gap = latest.my_price - latest.low_price
        if gap > 0:
            lines.append(f"当前我方价格比出单最低价对手高 {gap:.2f}。")
        elif gap < 0:
            lines.append(f"当前我方价格比出单最低价对手低 {abs(gap):.2f}。")
        else:
            lines.append("当前我方价格与出单最低价对手持平。")

    if latest.best_sales is not None and latest.my_sales_7d is not None:
        sales_gap = latest.best_sales - latest.my_sales_7d
        if sales_gap > 0:
            lines.append(f"出单最好对手销量比我方高 {int(round(sales_gap))} 单，值得重点盯防。")
        elif sales_gap < 0:
            lines.append(f"我方销量领先出单最好对手 {int(round(abs(sales_gap)))} 单。")

    if latest.stock_week_us is not None:
        lines.append(f"当前美国库存周数为 {latest.stock_week_us:.2f}。")

    return lines[:6]


def calculate_weighted_share_months(
    session: Session,
    *,
    sales_code: str | None,
    sku: str,
    months: int = 4,
) -> dict[str, float | int | None]:
    query = select(MarketMonthSnapshot)
    if sales_code:
        query = query.where(MarketMonthSnapshot.sales_code == sales_code)
    else:
        query = query.where(MarketMonthSnapshot.sku == sku)

    rows = session.exec(
        query.order_by(MarketMonthSnapshot.stat_month.desc()).limit(months)
    ).all()

    total_market_volume = 0
    total_my_volume = 0.0
    valid_month_count = 0

    for row in rows:
        market_volume = row.market_volume_month
        if market_volume is None or market_volume <= 0:
            continue

        my_volume = row.my_volume_month
        if my_volume is None and row.my_share_month is not None:
            my_volume = row.my_share_month * market_volume
        if my_volume is None:
            continue

        total_market_volume += market_volume
        total_my_volume += my_volume
        valid_month_count += 1

    weighted_share = None
    if total_market_volume > 0:
        weighted_share = total_my_volume / total_market_volume

    return {
        "weighted_share_4m": weighted_share,
        "weighted_share_month_count": valid_month_count,
    }


def _format_datetime(value) -> str | None:
    if value is None:
        return None
    return value.strftime("%Y-%m-%d") if value.hour == 0 and value.minute == 0 and value.second == 0 else value.strftime("%Y-%m-%d %H:%M:%S")


def get_operation_tracking_records(
    session: Session,
    *,
    sales_code: str | None,
    sku: str | None,
    limit: int = 20,
) -> list[dict]:
    if sales_code:
        records = session.exec(
            select(OperationTrackingRecord)
            .where(OperationTrackingRecord.sales_code == sales_code)
            .order_by(OperationTrackingRecord.submitted_date_key.desc(), OperationTrackingRecord.id.desc())
        ).all()
    elif sku:
        records = session.exec(
            select(OperationTrackingRecord)
            .where(OperationTrackingRecord.active_sku == sku)
            .order_by(OperationTrackingRecord.submitted_date_key.desc(), OperationTrackingRecord.id.desc())
        ).all()
    else:
        records = []

    result: list[dict] = []
    for record in records[:limit]:
        links = session.exec(
            select(OperationTrackingLink)
            .where(OperationTrackingLink.record_id == record.id)
            .order_by(OperationTrackingLink.source_row_number.asc(), OperationTrackingLink.id.asc())
        ).all()
        raw_rows = session.exec(
            select(OperationTrackingRawRow)
            .where(OperationTrackingRawRow.record_id == record.id)
            .order_by(OperationTrackingRawRow.source_row_number.asc(), OperationTrackingRawRow.id.asc())
        ).all()

        link_rows = [
            {
                "Excel行号": item.source_row_number,
                "item id": item.item_id,
                "账号": item.account,
                "链接具体分析": item.link_analysis,
                "价格调整原因": item.price_adjust_reason,
                "价格": item.price_action,
                "促销": item.promotion_action,
                "标题": item.title_action,
                "测试确认": item.test_confirm,
                "PLS": item.pls_action,
                "PLA": item.pla_action,
                "上架": item.listing_action,
                "下架": item.delisting_action,
                "图片": item.image_action,
                "图片等级": item.image_level,
                "SEND OFFER": item.send_offer_action,
                "类目": item.category_action,
                "政策相关": item.policy_action,
                "适配表-itemid": item.fitment_item_id_action,
                "Item specifics": item.item_specifics_action,
                "描述": item.description_action,
            }
            for item in links
        ]
        raw_payload_rows: list[dict] = []
        for item in raw_rows:
            try:
                payload = json.loads(item.raw_payload_json)
            except json.JSONDecodeError:
                payload = {"raw_payload_json": item.raw_payload_json}
            payload = {"Excel行号": item.source_row_number, **payload}
            raw_payload_rows.append(payload)

        primary_analysis = record.sku_analysis or record.link_analysis_summary
        result.append(
            {
                "record_id": record.id,
                "销售编号": record.sales_code,
                "在售SKU-匹配": record.active_sku,
                "分析人": record.analyst,
                "提交问题日期": _format_datetime(record.submitted_at) or record.submitted_text or record.submitted_date_key,
                "完成分析日期": _format_datetime(record.completed_at) or record.completed_text,
                "问题分类": record.issue_category,
                "产品问题标签1": record.tags,
                "SKU具体分析": primary_analysis,
                "SKU具体分析原字段": record.sku_analysis,
                "链接具体分析汇总": record.link_analysis_summary,
                "产品特殊备注": record.special_note,
                "分析中心下次关注日期": record.next_followup_text,
                "调研中心下次关注日期": record.research_followup_text,
                "涉及链接数": record.link_count,
                "source_file": record.source_file,
                "source_sheet": record.source_sheet,
                "link_rows": link_rows,
                "raw_rows": raw_payload_rows,
            }
        )
    return result


def get_current_listing_rows(
    session: Session,
    *,
    sku_values: list[str],
) -> list[dict]:
    skus = [sku for sku in sku_values if sku]
    if not skus:
        return []

    listings = session.exec(
        select(SKUListing)
        .where(SKUListing.sku.in_(skus), SKUListing.is_current.is_(True))
        .order_by(SKUListing.store_name.asc(), SKUListing.item_id.asc())
    ).all()

    rows: list[dict] = []
    seen: set[str] = set()
    for item in listings:
        if not item.item_id or item.item_id in seen:
            continue
        seen.add(item.item_id)
        rows.append(
            {
                "itemid-匹配": item.item_id,
                "账号-匹配": item.store_name or "",
                "链接具体分析": "",
                "价格调整原因": "",
                "价格": "",
                "促销": "",
                "标题": "",
                "测试确认（对比不同的确认时间）": "",
                "PLS": "",
                "PLA": "",
                "上架\n（特殊需求需要注明）": "",
                "下架\n（特殊需求需要注明）": "",
                "图片": "",
                "图片等级": "",
                "SEND OFFER": "",
                "类目": "",
                "政策相关（包括原货运政策/物品所在地/处理时间）": "",
                "适配表-itemid": "",
                "Item specifics-item id/具体": "",
                "描述": "",
            }
        )
    return rows


def _as_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    return None


def _date_key(value) -> str:
    parsed = _as_datetime(value)
    if parsed is not None:
        return parsed.date().isoformat()
    return datetime.now().date().isoformat()


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _manual_raw_payload(fields: dict) -> str:
    headers = [
        "运营组",
        "销售编码",
        "原始SKU",
        "在售SKU-匹配",
        "itemid-匹配",
        "账号-匹配",
        "分析人-统一安排",
        "提交问题日期",
        "完成分析日期",
        "问题分类-匹配数据中心",
        "产品问题标签1",
        "产品问题标签2",
        "产品问题标签3",
        "SKU具体分析",
        "链接具体分析",
        "产品特殊备注",
        "分析中心下次关注日期",
        "调研中心下次关注日期",
        "价格调整原因",
        "价格",
        "促销",
        "标题",
        "测试确认（对比不同的确认时间）",
        "PLS",
        "PLA",
        "上架\n（特殊需求需要注明）",
        "下架\n（特殊需求需要注明）",
        "图片",
        "图片等级",
        "SEND OFFER",
        "类目",
        "政策相关（包括原货运政策/物品所在地/处理时间）",
        "适配表-itemid",
        "Item specifics-item id/具体",
        "描述",
    ]
    payload = {header: fields.get(header) for header in headers}
    return json.dumps(payload, ensure_ascii=False, default=str)


def create_operation_tracking_entry(**fields) -> OperationTrackingRecord:
    now = datetime.now()
    sales_code = _clean_text(fields.get("销售编码"))
    active_sku = _clean_text(fields.get("在售SKU-匹配"))
    if not sales_code:
        raise ValueError("销售编码不能为空")
    if not active_sku:
        raise ValueError("在售SKU-匹配不能为空")

    submitted_at = _as_datetime(fields.get("提交问题日期"))
    completed_at = _as_datetime(fields.get("完成分析日期"))
    submitted_key = _date_key(fields.get("提交问题日期"))
    tag_values = [
        _clean_text(fields.get("产品问题标签1")),
        _clean_text(fields.get("产品问题标签2")),
        _clean_text(fields.get("产品问题标签3")),
    ]
    tags = " / ".join(tag for tag in tag_values if tag)
    raw_link_rows = fields.get("link_rows") or [
        {
            "itemid-匹配": fields.get("itemid-匹配"),
            "账号-匹配": fields.get("账号-匹配"),
            "链接具体分析": fields.get("链接具体分析"),
            "价格调整原因": fields.get("价格调整原因"),
            "价格": fields.get("价格"),
            "促销": fields.get("促销"),
            "标题": fields.get("标题"),
            "测试确认（对比不同的确认时间）": fields.get("测试确认（对比不同的确认时间）"),
            "PLS": fields.get("PLS"),
            "PLA": fields.get("PLA"),
            "上架\n（特殊需求需要注明）": fields.get("上架\n（特殊需求需要注明）"),
            "下架\n（特殊需求需要注明）": fields.get("下架\n（特殊需求需要注明）"),
            "图片": fields.get("图片"),
            "图片等级": fields.get("图片等级"),
            "SEND OFFER": fields.get("SEND OFFER"),
            "类目": fields.get("类目"),
            "政策相关（包括原货运政策/物品所在地/处理时间）": fields.get("政策相关（包括原货运政策/物品所在地/处理时间）"),
            "适配表-itemid": fields.get("适配表-itemid"),
            "Item specifics-item id/具体": fields.get("Item specifics-item id/具体"),
            "描述": fields.get("描述"),
        }
    ]
    link_rows = [
        row
        for row in raw_link_rows
        if any(_clean_text(value) for value in row.values())
    ]

    with Session(engine) as session:
        record = OperationTrackingRecord(
            sales_code=sales_code,
            submitted_date_key=submitted_key,
            operator_group=_clean_text(fields.get("运营组")),
            original_sku=_clean_text(fields.get("原始SKU")),
            active_sku=active_sku,
            analyst=_clean_text(fields.get("分析人-统一安排")),
            submitted_at=submitted_at,
            submitted_text=submitted_key,
            completed_at=completed_at,
            completed_text=None if completed_at is None else completed_at.date().isoformat(),
            issue_category=_clean_text(fields.get("问题分类-匹配数据中心")),
            tags=tags or None,
            sku_analysis=_clean_text(fields.get("SKU具体分析")),
            link_analysis_summary=_clean_text(fields.get("链接具体分析")),
            special_note=_clean_text(fields.get("产品特殊备注")),
            next_followup_text=_clean_text(fields.get("分析中心下次关注日期")),
            research_followup_text=_clean_text(fields.get("调研中心下次关注日期")),
            link_count=len(link_rows),
            source_file="工作台手动新增",
            source_sheet="工作台",
            source_type="manual",
            source_key=f"manual::{sales_code}::{submitted_key}::{now.strftime('%Y%m%d%H%M%S%f')}",
            created_at=now,
            updated_at=now,
        )
        session.add(record)
        session.flush()

        for index, link_row in enumerate(link_rows, start=1):
            session.add(
                OperationTrackingLink(
                    record_id=record.id,
                    sales_code=sales_code,
                    active_sku=active_sku,
                    item_id=_clean_text(link_row.get("itemid-匹配")),
                    account=_clean_text(link_row.get("账号-匹配")),
                    link_analysis=_clean_text(link_row.get("链接具体分析")),
                    price_adjust_reason=_clean_text(link_row.get("价格调整原因")),
                    price_action=_clean_text(link_row.get("价格")),
                    promotion_action=_clean_text(link_row.get("促销")),
                    title_action=_clean_text(link_row.get("标题")),
                    test_confirm=_clean_text(link_row.get("测试确认（对比不同的确认时间）")),
                    pls_action=_clean_text(link_row.get("PLS")),
                    pla_action=_clean_text(link_row.get("PLA")),
                    listing_action=_clean_text(link_row.get("上架\n（特殊需求需要注明）")),
                    delisting_action=_clean_text(link_row.get("下架\n（特殊需求需要注明）")),
                    image_action=_clean_text(link_row.get("图片")),
                    image_level=_clean_text(link_row.get("图片等级")),
                    send_offer_action=_clean_text(link_row.get("SEND OFFER")),
                    category_action=_clean_text(link_row.get("类目")),
                    policy_action=_clean_text(link_row.get("政策相关（包括原货运政策/物品所在地/处理时间）")),
                    fitment_item_id_action=_clean_text(link_row.get("适配表-itemid")),
                    item_specifics_action=_clean_text(link_row.get("Item specifics-item id/具体")),
                    description_action=_clean_text(link_row.get("描述")),
                    source_row_number=index,
                    source_type="manual",
                )
            )
            payload_fields = {**fields, **link_row}
            payload_fields.pop("link_rows", None)
            session.add(
                OperationTrackingRawRow(
                    record_id=record.id,
                    sales_code=sales_code,
                    active_sku=active_sku,
                    submitted_date_key=submitted_key,
                    source_file="工作台手动新增",
                    source_sheet="工作台",
                    source_type="manual",
                    source_row_number=index,
                    raw_payload_json=_manual_raw_payload(payload_fields),
                )
            )
        session.commit()
        session.refresh(record)
        return record


def get_sku_detail(*, sales_code: str | None = None, sku: str | None = None, history_limit: int = 14) -> dict | None:
    if not sales_code and not sku:
        return None

    with Session(engine) as session:
        if sales_code:
            scope = session.exec(select(SKUScope).where(SKUScope.sales_code == sales_code)).first()
        else:
            scope = session.exec(select(SKUScope).where(SKUScope.sku == sku)).first()
        if scope is None:
            return None

        if scope.sales_code:
            restricted = (
                session.exec(
                    select(SKURestriction).where(
                        SKURestriction.sales_code == scope.sales_code,
                        SKURestriction.is_active.is_(True),
                    )
                ).first()
                is not None
            ) or (
                session.exec(
                    select(SKURestriction).where(
                        SKURestriction.sku == scope.sku,
                        SKURestriction.is_active.is_(True),
                    )
                ).first()
                is not None
            )
            history = session.exec(
                select(PWSnapshot)
                .where(
                    PWSnapshot.sales_code == scope.sales_code,
                    PWSnapshot.competitor_type == DIRECT_COMPETITOR,
                )
                .order_by(PWSnapshot.stat_date.asc(), PWSnapshot.id.asc())
            ).all()
        else:
            restricted = (
                session.exec(
                    select(SKURestriction).where(
                        SKURestriction.sku == scope.sku,
                        SKURestriction.is_active.is_(True),
                    )
                ).first()
                is not None
            )
            history = session.exec(
                select(PWSnapshot)
                .where(
                    PWSnapshot.sku == scope.sku,
                    PWSnapshot.competitor_type == DIRECT_COMPETITOR,
                )
                .order_by(PWSnapshot.stat_date.asc(), PWSnapshot.id.asc())
            ).all()

        latest = history[-1] if history else None
        history_rows = [
            {
                "统计日期": item.stat_date.isoformat(),
                "当前价格": item.my_price,
                "库存周数(美国)": item.stock_week_us,
                "自店销量7d": item.my_sales_7d,
                "市占比7d": item.my_share_7d,
                "出单最低价": item.low_price,
                "出单最低销量": item.low_sales,
                "出单最低ItemID": item.low_item_id,
                "出单最低名称": item.low_name,
                "出单最好价": item.best_price,
                "出单最好销量": item.best_sales,
                "出单最好ItemID": item.best_item_id,
                "出单最好名称": item.best_name,
                "问题标签": item.issue_tag,
            }
            for item in history[-history_limit:]
        ]

        recommendation = build_recommendation_from_history(history, restricted=restricted)
        weighted_share = calculate_weighted_share_months(
            session,
            sales_code=scope.sales_code,
            sku=scope.sku,
            months=4,
        )
        score_metrics = build_pricing_metrics(
            history,
            latest=latest,
            restricted=restricted,
            recent_action_labels=[],
        )
        score_result = build_pricing_score_result(score_metrics, latest=latest)
        trend_summary = build_trend_summary(history_rows, latest, restricted)
        operation_tracking_records = get_operation_tracking_records(
            session,
            sales_code=scope.sales_code,
            sku=scope.sku,
            limit=20,
        )
        listing_skus = [scope.sku]
        if latest is not None and latest.sku and latest.sku != scope.sku:
            listing_skus.append(latest.sku)
        operation_tracking_link_rows = get_current_listing_rows(session, sku_values=listing_skus)

        return {
            "scope": scope,
            "latest": latest,
            "restricted": restricted,
            "history_rows": history_rows,
            "recommendation": recommendation,
            "weighted_share_4m": weighted_share["weighted_share_4m"],
            "weighted_share_month_count": weighted_share["weighted_share_month_count"],
            "score_result": {
                "raw_raise_score": score_result.raw_raise_score,
                "raw_drop_score": score_result.raw_drop_score,
                "raise_score": score_result.raise_score,
                "drop_score": score_result.drop_score,
                "hold_score": score_result.hold_score,
                "risk_score": score_result.risk_score,
                "risk_level": score_result.risk_level,
                "primary_direction": score_result.primary_direction,
                "summary": score_result.summary,
                "arbitration_notes": score_result.arbitration_notes,
                "dimensions": [
                    {
                        "维度": item.name,
                        "涨价分": item.raise_score,
                        "降价分": item.drop_score,
                        "不动分": item.hold_score,
                        "风险分": item.risk_score,
                        "摘要": item.summary,
                    }
                    for item in score_result.dimensions
                ],
            },
            "trend_summary": trend_summary,
            "operation_tracking_records": operation_tracking_records,
            "operation_tracking_link_rows": operation_tracking_link_rows,
            "rule_status": get_rule_status(latest, restricted),
            "market_status": get_market_status(latest),
            "inventory_status": get_inventory_status(latest),
            "display_sku": latest.sku if latest is not None and latest.sku else scope.sku,
        }


def get_filtered_overview(scope_refs: list[dict[str, str | None]], history_limit: int = 14) -> dict | None:
    if not scope_refs:
        return None

    with Session(engine) as session:
        all_snapshots = _direct_snapshots(session)

    sales_codes = {ref["sales_code"] for ref in scope_refs if ref.get("sales_code")}
    fallback_skus = {ref["scope_sku"] for ref in scope_refs if not ref.get("sales_code") and ref.get("scope_sku")}
    snapshots = [
        snapshot
        for snapshot in all_snapshots
        if (snapshot.sales_code in sales_codes if snapshot.sales_code else False)
        or snapshot.sku in fallback_skus
    ]

    if not snapshots:
        return {
            "summary": {
                "sku_count": len(scope_refs),
                "avg_price": None,
                "median_price": None,
                "total_my_sales": 0,
                "total_competitor_sales": 0,
                "overall_share": None,
                "loss_count": 0,
                "inventory_tight_count": 0,
            },
            "history_rows": [],
        }

    latest_by_key = _latest_direct_snapshots_by_key(snapshots)
    latest_by_sku = _latest_direct_snapshots_by_sku(snapshots)
    latest_items: list[PWSnapshot] = []
    for ref in scope_refs:
        key = _scope_key(ref.get("sales_code"), ref.get("scope_sku"))
        latest = (latest_by_key.get(key) if key is not None else None) or latest_by_sku.get(ref.get("scope_sku"))
        if latest is not None:
            latest_items.append(latest)

    latest_prices = [item.my_price for item in latest_items if item.my_price is not None]
    latest_my_sales = [item.my_sales_7d for item in latest_items if item.my_sales_7d is not None]
    latest_competitor_sales = [item.competitor_sales_7d for item in latest_items if item.competitor_sales_7d is not None]

    total_my_sales = sum(latest_my_sales)
    total_competitor_sales = sum(latest_competitor_sales)
    total_market_sales = total_my_sales + total_competitor_sales

    grouped_by_date: dict = defaultdict(list)
    for snapshot in snapshots:
        grouped_by_date[snapshot.stat_date].append(snapshot)

    history_rows: list[dict] = []
    for stat_date in sorted(grouped_by_date.keys())[-history_limit:]:
        items = grouped_by_date[stat_date]
        price_values = [item.my_price for item in items if item.my_price is not None]
        best_price_values = [item.best_price for item in items if item.best_price is not None]
        inventory_values = [item.stock_week_us for item in items if item.stock_week_us is not None]
        my_sales_values = [item.my_sales_7d for item in items if item.my_sales_7d is not None]
        competitor_sales_values = [item.competitor_sales_7d for item in items if item.competitor_sales_7d is not None]

        day_my_sales = sum(my_sales_values)
        day_competitor_sales = sum(competitor_sales_values)
        denominator = day_my_sales + day_competitor_sales

        history_rows.append(
            {
                "统计日期": stat_date.isoformat(),
                "平均价格": None if not price_values else round(mean(price_values), 2),
                "中位价格": None if not price_values else round(median(price_values), 2),
                "我方总销量7d": int(round(day_my_sales)),
                "对手总销量7d": int(round(day_competitor_sales)),
                "整体市占比": None if denominator == 0 else day_my_sales / denominator,
                "平均库存周数(美国)": None if not inventory_values else round(mean(inventory_values), 2),
                "出单最好均价": None if not best_price_values else round(mean(best_price_values), 2),
            }
        )

    return {
        "summary": {
            "sku_count": len(scope_refs),
            "avg_price": None if not latest_prices else round(mean(latest_prices), 2),
            "median_price": None if not latest_prices else round(median(latest_prices), 2),
            "total_my_sales": int(round(total_my_sales)),
            "total_competitor_sales": int(round(total_competitor_sales)),
            "overall_share": None if total_market_sales == 0 else total_my_sales / total_market_sales,
            "loss_count": sum(1 for item in latest_items if item.is_loss),
            "inventory_tight_count": sum(
                1
                for item in latest_items
                if item.stock_week_us is not None and item.stock_week_us < 3
            ),
        },
        "history_rows": history_rows,
    }


def create_operation_log(
    *,
    sku: str,
    sales_code: str | None,
    stat_date,
    operation_type: str,
    operation_result: str,
    operator: str | None,
    note: str | None,
    current_price: float | None,
    suggested_price: float | None,
    is_loss: bool | None,
    rule_status: str | None,
    market_status: str | None,
    inventory_status: str | None,
    recommendation_action: str | None,
) -> SKUOperationLog:
    with Session(engine) as session:
        log = SKUOperationLog(
            sku=sku,
            sales_code=sales_code,
            stat_date=stat_date,
            operation_type=operation_type,
            operation_result=operation_result,
            operator=operator,
            note=note,
            current_price=current_price,
            suggested_price=suggested_price,
            is_loss=is_loss,
            rule_status=rule_status,
            market_status=market_status,
            inventory_status=inventory_status,
            recommendation_action=recommendation_action,
        )
        session.add(log)
        session.commit()
        session.refresh(log)
        return log


def get_operation_logs(sku: str, limit: int = 10) -> list[dict]:
    with Session(engine) as session:
        logs = session.exec(
            select(SKUOperationLog)
            .where(SKUOperationLog.sku == sku)
            .order_by(SKUOperationLog.created_at.desc(), SKUOperationLog.id.desc())
        ).all()

    result: list[dict] = []
    for item in logs[:limit]:
        result.append(
            {
                "记录时间": item.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "操作类型": item.operation_type,
                "操作结果": item.operation_result,
                "操作人": item.operator or "-",
                "建议动作": item.recommendation_action or "-",
                "规则状态": item.rule_status or "-",
                "市场状态": item.market_status or "-",
                "库存状态": item.inventory_status or "-",
                "当前价格": item.current_price,
                "建议价格": item.suggested_price,
                "是否亏本": "-" if item.is_loss is None else ("是" if item.is_loss else "否"),
                "备注": item.note or "",
            }
        )
    return result


def get_sku_tags(sku: str) -> list[SKUTag]:
    with Session(engine) as session:
        return session.exec(
            select(SKUTag)
            .where(SKUTag.sku == sku)
            .order_by(SKUTag.created_at.asc(), SKUTag.id.asc())
        ).all()


def add_sku_tag(sku: str, tag_name: str) -> SKUTag | None:
    normalized = tag_name.strip()
    if not normalized:
        return None

    with Session(engine) as session:
        existing = session.exec(
            select(SKUTag).where(SKUTag.sku == sku, SKUTag.tag_name == normalized)
        ).first()
        if existing is not None:
            return existing

        tag = SKUTag(sku=sku, tag_name=normalized)
        session.add(tag)
        session.commit()
        session.refresh(tag)
        return tag


def delete_sku_tag(tag_id: int) -> bool:
    with Session(engine) as session:
        tag = session.get(SKUTag, tag_id)
        if tag is None:
            return False
        session.delete(tag)
        session.commit()
        return True
