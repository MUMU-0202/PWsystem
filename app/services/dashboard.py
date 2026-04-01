from __future__ import annotations

from statistics import mean

from sqlmodel import Session, select

from app.db.models import PWSnapshot, SKURestriction, SKUScope
from app.db.session import engine


DIRECT_COMPETITOR = "直接竞品"


def format_int(value: float | int | None) -> int | None:
    if value is None:
        return None
    return int(round(value))


def format_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{value * 100:.2f}%"


def _latest_direct_snapshots(session: Session) -> dict[str, PWSnapshot]:
    snapshots = session.exec(
        select(PWSnapshot)
        .where(PWSnapshot.competitor_type == DIRECT_COMPETITOR)
        .order_by(PWSnapshot.stat_date.desc(), PWSnapshot.id.desc())
    ).all()
    latest_by_sku: dict[str, PWSnapshot] = {}
    for snapshot in snapshots:
        latest_by_sku.setdefault(snapshot.sku, snapshot)
    return latest_by_sku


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
            "action": "建议观察",
            "label": "未发现直接对手",
            "reason": "当前市场未识别到明确直接对手，可继续观察我方价格、市占与销量变化。",
            "suggested_price": None,
        }

    if restricted:
        return {
            "action": "人工判断",
            "label": "禁止跟价",
            "reason": "SKU 命中禁止跟价名单，不能走自动跟价流程。",
            "suggested_price": latest.my_price,
        }

    if latest.is_loss:
        return {
            "action": "人工判断",
            "label": "亏本审核",
            "reason": "当前 SKU 处于亏本状态，建议人工审核后再决定是否调价。",
            "suggested_price": latest.my_price,
        }

    if latest.stock_week_us is not None and latest.stock_week_us <= 3 and latest.my_price is not None:
        suggested = round(latest.my_price * 1.05, 2)
        return {
            "action": "建议涨价",
            "label": "库存保护",
            "reason": f"美国库存周数 {latest.stock_week_us:.2f}，低于等于 3 周，优先保护利润与库存节奏。",
            "suggested_price": suggested,
        }

    if (
        latest.low_price is not None
        and latest.my_price is not None
        and latest.low_price < latest.my_price
        and latest.my_share_7d is not None
        and latest.my_share_7d <= 0.2
    ):
        suggested = round(max(latest.low_price - 0.01, 0), 2)
        return {
            "action": "建议跟价",
            "label": "低市占保份额",
            "reason": "对手价格更低，且当前市占已低于等于 20%，优先考虑保住份额。",
            "suggested_price": suggested,
        }

    if latest.low_price is not None and latest.my_price is not None and latest.low_price < latest.my_price:
        suggested = round(max(latest.low_price - 0.01, 0), 2)
        return {
            "action": "建议观察",
            "label": "低价威胁",
            "reason": "出现更低对手价格，但还需要结合销量与趋势继续观察。",
            "suggested_price": suggested,
        }

    return {
        "action": "暂不调价",
        "label": "竞争平稳",
        "reason": "当前没有明显低价威胁，也没有库存紧张信号。",
        "suggested_price": latest.my_price,
    }


def get_dashboard_rows(limit: int = 500) -> list[dict]:
    with Session(engine) as session:
        scope_rows = session.exec(
            select(SKUScope).where(SKUScope.is_active.is_(True)).order_by(SKUScope.sku)
        ).all()
        restricted_skus = {
            row.sku
            for row in session.exec(
                select(SKURestriction).where(SKURestriction.is_active.is_(True))
            ).all()
        }
        latest_by_sku = _latest_direct_snapshots(session)

        rows: list[dict] = []
        for scope in scope_rows[:limit]:
            snapshot = latest_by_sku.get(scope.sku)
            restricted = scope.sku in restricted_skus
            recommendation = build_recommendation(snapshot, restricted)
            rows.append(
                {
                    "规则状态": get_rule_status(snapshot, restricted),
                    "市场状态": get_market_status(snapshot),
                    "库存状态": get_inventory_status(snapshot),
                    "建议动作": recommendation["action"],
                    "销售编号": scope.sales_code,
                    "SKU": scope.sku,
                    "中文名称": scope.product_name,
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
        lines.append(f"最近 {len(price_values)} 次快照中，我方价格整体{direction}，变化 {delta:.2f}。")

    share_values = [row["市占比7d"] for row in history_rows if row["市占比7d"] is not None]
    if len(share_values) >= 2:
        delta_pct = (share_values[-1] - share_values[0]) * 100
        direction = "提升" if delta_pct > 0 else "回落" if delta_pct < 0 else "持平"
        lines.append(f"市占比整体{direction}，变化 {delta_pct:.2f} 个百分点。")

    my_sales = [row["自店销量7d"] for row in history_rows if row["自店销量7d"] is not None]
    if my_sales:
        lines.append(f"近阶段自店销量均值约为 {int(round(mean(my_sales)))}。")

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
            lines.append(f"出单最好对手销量比我方高 {int(round(sales_gap))}，值得重点盯防。")
        elif sales_gap < 0:
            lines.append(f"我方销量领先出单最好对手 {int(round(abs(sales_gap)))}。")

    if latest.stock_week_us is not None:
        lines.append(f"当前美国库存周数为 {latest.stock_week_us:.2f}。")

    return lines[:6]


def get_sku_detail(sku: str, history_limit: int = 14) -> dict | None:
    with Session(engine) as session:
        scope = session.exec(select(SKUScope).where(SKUScope.sku == sku)).first()
        if scope is None:
            return None

        restricted = (
            session.exec(
                select(SKURestriction).where(
                    SKURestriction.sku == sku,
                    SKURestriction.is_active.is_(True),
                )
            ).first()
            is not None
        )

        history = session.exec(
            select(PWSnapshot)
            .where(
                PWSnapshot.sku == sku,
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

        recommendation = build_recommendation(latest, restricted)
        trend_summary = build_trend_summary(history_rows, latest, restricted)

        return {
            "scope": scope,
            "latest": latest,
            "restricted": restricted,
            "history_rows": history_rows,
            "recommendation": recommendation,
            "trend_summary": trend_summary,
            "rule_status": get_rule_status(latest, restricted),
            "market_status": get_market_status(latest),
            "inventory_status": get_inventory_status(latest),
        }
