from __future__ import annotations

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

        return {
            "scope": scope,
            "latest": latest,
            "restricted": restricted,
            "history_rows": history_rows,
        }
