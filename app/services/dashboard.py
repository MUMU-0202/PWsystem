from __future__ import annotations

from statistics import mean

from sqlmodel import Session, select

from app.db.models import PWSnapshot, SKURestriction, SKUScope
from app.db.session import engine


DIRECT_COMPETITOR = "直接竞品"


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


def _status_of(scope: SKUScope, snapshot: PWSnapshot | None, restricted_skus: set[str]) -> str:
    if scope.sku in restricted_skus:
        return "禁止跟价"
    if snapshot is None:
        return "缺直接竞品"
    return "可分析"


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
            status = _status_of(scope, snapshot, restricted_skus)
            rows.append(
                {
                    "状态": status,
                    "销售编号": scope.sales_code,
                    "SKU": scope.sku,
                    "中文名称": scope.product_name,
                    "负责人": scope.owner,
                    "当前价格": None if snapshot is None else snapshot.my_price,
                    "库存周数(美国)": None if snapshot is None else snapshot.stock_week_us,
                    "自店销量7d": None if snapshot is None else snapshot.my_sales_7d,
                    "市占比7d": None if snapshot is None else snapshot.my_share_7d,
                    "问题标签": None if snapshot is None else snapshot.issue_tag,
                    "出单最低价": None if snapshot is None else snapshot.low_price,
                    "出单最低销量": None if snapshot is None else snapshot.low_sales,
                    "出单最低ItemID": None if snapshot is None else snapshot.low_item_id,
                    "出单最低名称": None if snapshot is None else snapshot.low_name,
                    "出单最好价": None if snapshot is None else snapshot.best_price,
                    "出单最好销量": None if snapshot is None else snapshot.best_sales,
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
        "restriction_count": sum(1 for row in rows if row["状态"] == "禁止跟价"),
        "missing_count": sum(1 for row in rows if row["状态"] == "缺直接竞品"),
        "ready_count": sum(1 for row in rows if row["状态"] == "可分析"),
    }


def build_recommendation(latest: PWSnapshot | None, restricted: bool) -> dict[str, str | float | None]:
    if latest is None:
        return {
            "action": "观察",
            "label": "缺数据",
            "reason": "当前没有直接竞品快照，先补数再判断。",
            "suggested_price": None,
        }

    if restricted:
        return {
            "action": "人工判断",
            "label": "禁止跟价",
            "reason": "SKU 命中禁止跟价名单，不能走自动跟价流程。",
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

    if (
        latest.low_price is not None
        and latest.my_price is not None
        and latest.low_price < latest.my_price
    ):
        suggested = round(max(latest.low_price - 0.01, 0), 2)
        return {
            "action": "建议观察",
            "label": "低价威胁",
            "reason": "出现更低对手价格，但还需要结合销量与趋势继续观察。",
            "suggested_price": suggested,
        }

    return {
        "action": "保持观察",
        "label": "暂不调价",
        "reason": "当前没有明显低价威胁，也没有库存紧张信号。",
        "suggested_price": latest.my_price,
    }


def build_trend_summary(history_rows: list[dict], latest: PWSnapshot | None, restricted: bool) -> list[str]:
    if latest is None:
        return ["暂无直接竞品历史，先确保该 SKU 在近一月导出中有直接竞品数据。"]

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
        lines.append(f"近阶段自店销量均值约为 {mean(my_sales):.2f}。")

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
            lines.append(f"出单最好对手销量比我方高 {sales_gap:.2f}，值得重点盯防。")
        elif sales_gap < 0:
            lines.append(f"我方销量领先出单最好对手 {abs(sales_gap):.2f}。")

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
        }
