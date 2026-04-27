from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook
from sqlmodel import Session, delete, select

from app.db.models import (
    MarketMonthSnapshot,
    OperationTrackingLink,
    OperationTrackingRawRow,
    OperationTrackingRecord,
    PWSnapshot,
    Recommendation,
    SalesOrderFact,
    SKUListing,
    SKURestriction,
    SKUScope,
    TrafficWeekFact,
)
from app.db.session import DB_PATH, create_db_and_tables, engine


BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "Data"
PW_DIR = DATA_DIR / "PW数据"
SALES_DIR = DATA_DIR / "销售数据"
TRAFFIC_DIR = DATA_DIR / "流量数据"
DEFAULT_PW_FILE = DATA_DIR / "EbayPW分析导出_近一月.xlsx"
SCOPE_FILE = DATA_DIR / "分配表.xlsx"
RESTRICTION_FILE = DATA_DIR / "亏本强制涨价.xlsx"
MARKET_MONTH_FILE = DATA_DIR / "市占比结果表.xlsx"
OPERATION_TRACKING_FILE = DATA_DIR / "总运营跟踪表.xlsx"
STATE_FILE = DATA_DIR / "import_state.json"

TRACKING_FILE_GLOB = "1-运营跟踪表*.xlsx"
SALES_FILE_GLOB = "*.xlsx"
TRAFFIC_FILE_GLOB = "*.xlsx"


@dataclass
class ImportStats:
    table: str
    rows: int


def normalize_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        value = value.strip().replace("%", "").replace(",", "")
        if not value:
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_ratio(value: Any) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, str) and value.strip().endswith("%"):
        number = normalize_float(value)
        return None if number is None else number / 100
    return normalize_float(value)


def normalize_int(value: Any) -> int | None:
    number = normalize_float(value)
    if number is None:
        return None
    return int(round(number))


def normalize_bool(value: Any) -> bool | None:
    text = normalize_str(value)
    if text is None:
        return None
    if text in {"是", "Y", "y", "yes", "true", "True", "1"}:
        return True
    if text in {"否", "N", "n", "no", "false", "False", "0"}:
        return False
    return None


def excel_serial_to_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    number = normalize_float(value)
    if number is None:
        raise ValueError(f"Invalid Excel date value: {value!r}")
    return (datetime(1899, 12, 30) + timedelta(days=number)).date()


def safe_excel_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return excel_serial_to_date(value)
    except ValueError:
        text = normalize_str(value)
        if text is None:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%m/%d/%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None


def safe_excel_datetime(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    number = normalize_float(value)
    if number is not None:
        return datetime(1899, 12, 30) + timedelta(days=number)
    text = normalize_str(value)
    if text is None:
        return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%m/%d/%Y",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def operation_date_key(value: Any) -> str | None:
    parsed = safe_excel_datetime(value)
    if parsed is not None:
        return parsed.date().isoformat()
    return normalize_str(value)


def join_unique_text(values: Iterable[Any], separator: str = "\n") -> str | None:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = normalize_str(value)
        if text is None or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return separator.join(result) if result else None


def json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def read_sheet_rows(
    path: Path,
    sheet_name: str,
    *,
    header_row: int = 1,
    data_start_row: int | None = None,
) -> Iterable[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)

        header_values: list[Any] | None = None
        for row_index, row in enumerate(rows, start=1):
            values = list(row)
            if row_index == header_row:
                header_values = values
                continue
            if header_values is None:
                continue
            if data_start_row is not None and row_index < data_start_row:
                continue
            if not any(cell not in (None, "") for cell in values):
                continue

            headers = [normalize_str(cell) or "" for cell in header_values]
            yield {
                headers[idx]: values[idx] if idx < len(values) else None
                for idx in range(len(headers))
            }
    finally:
        workbook.close()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {}
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def discover_latest_file(directory: Path, pattern: str) -> Path | None:
    if not directory.exists():
        return None
    candidates = list(directory.glob(pattern))
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def discover_latest_pw_file() -> Path:
    candidates: list[Path] = []
    latest_pw = discover_latest_file(PW_DIR, "*.xlsx")
    if latest_pw is not None:
        candidates.append(latest_pw)
    if DEFAULT_PW_FILE.exists():
        candidates.append(DEFAULT_PW_FILE)
    if not candidates:
        raise FileNotFoundError("未找到可导入的 PW Excel 文件。")
    return max(candidates, key=lambda path: path.stat().st_mtime)


def discover_latest_tracking_file() -> Path | None:
    return discover_latest_file(DATA_DIR, TRACKING_FILE_GLOB)


def discover_latest_sales_file() -> Path | None:
    return discover_latest_file(SALES_DIR, SALES_FILE_GLOB)


def discover_latest_traffic_file() -> Path | None:
    return discover_latest_file(TRAFFIC_DIR, TRAFFIC_FILE_GLOB)


def discover_operation_tracking_file() -> Path | None:
    if OPERATION_TRACKING_FILE.exists():
        return OPERATION_TRACKING_FILE
    candidates = [
        path
        for path in DATA_DIR.glob("*.xlsx")
        if not path.name.startswith("~$")
        and "总运营跟踪表" in path.name
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def find_preferred_sheet_name(path: Path, preferred: str) -> str:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if preferred in workbook.sheetnames:
            return preferred
        return workbook.sheetnames[0]
    finally:
        workbook.close()


def find_tracking_sheet_name(path: Path) -> str | None:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet_name in workbook.sheetnames:
            normalized = sheet_name.replace(" ", "").lower()
            if "dc记录" in normalized:
                return sheet_name
        return workbook.sheetnames[3] if len(workbook.sheetnames) >= 4 else None
    finally:
        workbook.close()


def iter_tracking_rows(path: Path, sheet_name: str) -> Iterable[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)
        next(rows, None)
        for row in rows:
            if row is None:
                continue
            values = list(row)
            if not any(cell not in (None, "") for cell in values):
                continue
            yield {
                "sku": normalize_str(values[5] if len(values) > 5 else None),
                "item_id": normalize_str(values[6] if len(values) > 6 else None),
                "store_name": normalize_str(values[7] if len(values) > 7 else None),
                "listing_stock": normalize_int(values[12] if len(values) > 12 else None),
                "historical_sold": normalize_int(values[13] if len(values) > 13 else None),
                "listing_price": normalize_float(values[14] if len(values) > 14 else None),
                "listing_title": normalize_str(values[15] if len(values) > 15 else None),
                "site": normalize_str(values[16] if len(values) > 16 else None),
            }
    finally:
        workbook.close()


def iter_operation_tracking_rows(path: Path) -> Iterable[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet_name = workbook.sheetnames[0]
        sheet = workbook[sheet_name]
        headers = [
            normalize_str(sheet.cell(row=2, column=column).value) or f"COL_{column}"
            for column in range(1, 36)
        ]

        for row_index, row in enumerate(sheet.iter_rows(min_row=3, max_col=35, values_only=True), start=3):
            values = list(row)
            if not any(cell not in (None, "") for cell in values):
                continue

            def cell(index: int) -> Any:
                return values[index] if len(values) > index else None

            raw_payload = {
                headers[index]: cell(index)
                for index in range(35)
            }

            submitted_raw = cell(7)
            yield {
                "source_sheet": sheet_name,
                "source_row_number": row_index,
                "operator_group": normalize_str(cell(0)),
                "sales_code": normalize_str(cell(1)),
                "original_sku": normalize_str(cell(2)),
                "active_sku": normalize_str(cell(3)),
                "item_id": normalize_str(cell(4)),
                "account": normalize_str(cell(5)),
                "analyst": normalize_str(cell(6)),
                "submitted_at": safe_excel_datetime(submitted_raw),
                "submitted_text": normalize_str(submitted_raw),
                "submitted_date_key": operation_date_key(submitted_raw),
                "completed_at": safe_excel_datetime(cell(8)),
                "completed_text": normalize_str(cell(8)),
                "issue_category": normalize_str(cell(9)),
                "tag1": normalize_str(cell(10)),
                "tag2": normalize_str(cell(11)),
                "tag3": normalize_str(cell(12)),
                "sku_analysis": normalize_str(cell(13)),
                "link_analysis": normalize_str(cell(14)),
                "special_note": normalize_str(cell(15)),
                "next_followup_text": normalize_str(cell(16)),
                "research_followup_text": normalize_str(cell(17)),
                "price_adjust_reason": normalize_str(cell(18)),
                "price_action": normalize_str(cell(19)),
                "promotion_action": normalize_str(cell(20)),
                "title_action": normalize_str(cell(21)),
                "test_confirm": normalize_str(cell(22)),
                "pls_action": normalize_str(cell(23)),
                "pla_action": normalize_str(cell(24)),
                "listing_action": normalize_str(cell(25)),
                "delisting_action": normalize_str(cell(26)),
                "image_action": normalize_str(cell(27)),
                "image_level": normalize_str(cell(28)),
                "send_offer_action": normalize_str(cell(29)),
                "category_action": normalize_str(cell(30)),
                "policy_action": normalize_str(cell(31)),
                "fitment_item_id_action": normalize_str(cell(32)),
                "item_specifics_action": normalize_str(cell(33)),
                "description_action": normalize_str(cell(34)),
                "raw_payload_json": json.dumps(raw_payload, ensure_ascii=False, default=json_default),
            }
    finally:
        workbook.close()


def iter_traffic_rows(path: Path, sheet_name: str) -> Iterable[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        for row_index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            if row_index < 4:
                continue
            if row is None:
                continue
            values = list(row)
            if not any(cell not in (None, "") for cell in values):
                continue
            yield {
                "week_label": normalize_str(values[0] if len(values) > 0 else None),
                "item_id": normalize_str(values[2] if len(values) > 2 else None),
                "sales_code": normalize_str(values[3] if len(values) > 3 else None),
                "sku": normalize_str(values[4] if len(values) > 4 else None),
                "account_name": normalize_str(values[5] if len(values) > 5 else None),
                "ebay_total_impressions": normalize_int(values[10] if len(values) > 10 else None),
                "quantity_sold": normalize_int(values[12] if len(values) > 12 else None),
                "top20_promoted_impressions": normalize_int(values[15] if len(values) > 15 else None),
                "top20_organic_impressions": normalize_int(values[17] if len(values) > 17 else None),
                "other_search_impressions": normalize_int(values[19] if len(values) > 19 else None),
                "total_search_impressions": normalize_int(values[20] if len(values) > 20 else None),
                "non_search_promoted_impressions": normalize_int(values[21] if len(values) > 21 else None),
                "non_search_organic_impressions": normalize_int(values[23] if len(values) > 23 else None),
                "promoted_onsite_impressions": normalize_int(values[25] if len(values) > 25 else None),
                "promoted_offsite_impressions": normalize_int(values[26] if len(values) > 26 else None),
                "organic_onsite_impressions": normalize_int(values[27] if len(values) > 27 else None),
                "total_page_views": normalize_int(values[28] if len(values) > 28 else None),
                "promoted_onsite_page_views": normalize_int(values[29] if len(values) > 29 else None),
                "promoted_offsite_page_views": normalize_int(values[30] if len(values) > 30 else None),
                "organic_onsite_page_views": normalize_int(values[31] if len(values) > 31 else None),
                "organic_offsite_page_views": normalize_int(values[32] if len(values) > 32 else None),
            }
    finally:
        workbook.close()


def active_scope_sets(session: Session) -> tuple[set[str], set[str]]:
    scope_rows = session.exec(
        select(SKUScope.sales_code, SKUScope.sku).where(SKUScope.is_active.is_(True))
    ).all()
    scope_sales_codes = {sales_code for sales_code, _ in scope_rows if sales_code}
    scope_skus = {sku for _, sku in scope_rows if sku}
    return scope_sales_codes, scope_skus


def import_scope(session: Session) -> int:
    session.exec(delete(SKUScope))
    count = 0
    for row in read_sheet_rows(SCOPE_FILE, "Sheet1"):
        sku = normalize_str(row.get("在售SKU"))
        if not sku:
            continue
        session.add(
            SKUScope(
                sales_code=normalize_str(row.get("销售编号")),
                sku=sku,
                category_detail=normalize_str(row.get("运营类目细分")),
                category_level_1_cn=normalize_str(row.get("一级类目中文名称")),
                category_rule_new=normalize_str(row.get("新规则运营类目")),
                category_level_2=normalize_str(row.get("二级类目")),
                product_name=normalize_str(row.get("中文名称")),
                owner=normalize_str(row.get("分析分配")),
                is_active=True,
            )
        )
        count += 1
    return count


def import_restrictions(session: Session) -> int:
    session.exec(delete(SKURestriction))
    count = 0
    for row in read_sheet_rows(RESTRICTION_FILE, "Sheet1"):
        sku = normalize_str(row.get("在售SKU"))
        if not sku:
            continue
        session.add(
            SKURestriction(
                sales_code=normalize_str(row.get("ebay编码")),
                sku=sku,
                restriction_type="no_follow_price",
                reason="亏本强制涨价名单",
                is_active=True,
            )
        )
        count += 1
    return count


def _existing_snapshots_by_key(session: Session) -> dict[tuple[str, str, str, str], PWSnapshot]:
    rows = session.exec(select(PWSnapshot)).all()
    return {
        (row.stat_date.isoformat(), row.sales_code, row.sku, row.competitor_type): row
        for row in rows
    }


def import_pw_snapshots(session: Session, pw_file: Path) -> int:
    existing_by_key = _existing_snapshots_by_key(session)
    count = 0
    sheet_name = find_preferred_sheet_name(pw_file, "EbayPW分析")

    for row in read_sheet_rows(pw_file, sheet_name):
        sku = normalize_str(row.get("在售SKU"))
        sales_code = normalize_str(row.get("销售编号"))
        competitor_type = normalize_str(row.get("竞品类型"))
        stat_raw = row.get("统计时间")
        if not sku or not sales_code or not competitor_type or stat_raw in (None, ""):
            continue

        stat_date = excel_serial_to_date(stat_raw)
        snapshot_key = (stat_date.isoformat(), sales_code, sku, competitor_type)
        snapshot = existing_by_key.get(snapshot_key)
        if snapshot is None:
            snapshot = PWSnapshot(
                stat_date=stat_date,
                stat_datetime_raw=normalize_str(stat_raw),
                sales_code=sales_code,
                sku=sku,
                competitor_type=competitor_type,
            )
            session.add(snapshot)
            existing_by_key[snapshot_key] = snapshot
            count += 1

        snapshot.stat_datetime_raw = normalize_str(stat_raw)
        snapshot.analyst = normalize_str(row.get("分析人"))
        snapshot.researcher = normalize_str(row.get("调研人"))
        snapshot.team = normalize_str(row.get("运营小组"))
        snapshot.product_name = normalize_str(row.get("中文名称"))
        snapshot.my_price = normalize_float(row.get("在售最低价（含运费）"))
        snapshot.my_price_max = normalize_float(row.get("在售最高价（含运费）"))
        snapshot.is_loss = normalize_bool(row.get("是否亏本"))
        snapshot.stock = normalize_float(row.get("可售库存"))
        snapshot.stock_week_us = normalize_float(row.get("美国库存可售周"))
        snapshot.stock_week_total = normalize_float(row.get("美国+海上库存可售周"))
        snapshot.my_sales_7d = normalize_float(row.get("近7日自店销量"))
        snapshot.competitor_sales_7d = normalize_float(row.get("近7日对手销量"))
        snapshot.my_share_7d = normalize_ratio(row.get("近7日自店市占比"))
        snapshot.is_top_sales = normalize_bool(row.get("是否销量第一"))
        snapshot.issue_tag = normalize_str(row.get("问题标签"))
        snapshot.market_low_price = normalize_float(row.get("近7天市场最低价-价格"))
        snapshot.market_low_sales = normalize_float(row.get("近7天市场最低价-销量"))
        snapshot.market_low_item_id = normalize_str(row.get("近7天市场最低价-链接"))
        snapshot.market_low_name = normalize_str(row.get("近7天市场最低价-店铺名"))
        snapshot.market_low_group = normalize_str(row.get("近7天市场最低价-对手统称"))
        snapshot.low_price = normalize_float(row.get("近7天出单最低价-价格"))
        snapshot.low_sales = normalize_float(row.get("近7天出单最低价-销量"))
        snapshot.low_item_id = normalize_str(row.get("近7天出单最低价-链接"))
        snapshot.low_name = normalize_str(row.get("近7天出单最低价-店铺名"))
        snapshot.low_group = normalize_str(row.get("近7天出单最低价-对手统称"))
        snapshot.best_price = normalize_float(row.get("近7天出单最好价-价格"))
        snapshot.best_sales = normalize_float(row.get("近7天出单最好价-销量"))
        snapshot.best_item_id = normalize_str(row.get("近7天出单最好价-链接"))
        snapshot.best_name = normalize_str(row.get("近7天出单最好价-店铺名"))
        snapshot.best_group = normalize_str(row.get("近7天出单最好-对手统称"))
        snapshot.top10_price_min = normalize_float(row.get("top10MinPrice"))
        snapshot.top10_price_max = normalize_float(row.get("top10MaxPrice"))

    return count


def import_listings(session: Session, tracking_file: Path) -> int:
    sheet_name = find_tracking_sheet_name(tracking_file)
    if sheet_name is None:
        return 0

    _, scope_skus = active_scope_sets(session)
    if not scope_skus:
        return 0

    source_date = datetime.fromtimestamp(tracking_file.stat().st_mtime).date()
    existing_rows = session.exec(
        select(SKUListing).where(SKUListing.sku.in_(scope_skus))
    ).all()
    existing_by_key = {(row.sku, row.item_id): row for row in existing_rows}

    for row in existing_rows:
        row.is_current = False
        row.updated_at = datetime.now()

    count = 0
    seen_keys: set[tuple[str, str]] = set()
    for row in iter_tracking_rows(tracking_file, sheet_name):
        sku = row["sku"]
        item_id = row["item_id"]
        if not sku or not item_id or sku not in scope_skus:
            continue

        row_key = (sku, item_id)
        if row_key in seen_keys:
            continue
        seen_keys.add(row_key)

        listing = existing_by_key.get(row_key)
        if listing is None:
            listing = SKUListing(
                sku=sku,
                item_id=item_id,
                created_at=datetime.now(),
            )
            session.add(listing)

        listing.store_name = row["store_name"]
        listing.listing_stock = row["listing_stock"]
        listing.historical_sold = row["historical_sold"]
        listing.listing_price = row["listing_price"]
        listing.listing_title = row["listing_title"]
        listing.site = row["site"]
        listing.source_file = tracking_file.name
        listing.source_sheet = sheet_name
        listing.source_date = source_date
        listing.is_current = True
        listing.updated_at = datetime.now()
        count += 1

    return count


def import_operation_tracking_records(session: Session, tracking_file: Path) -> int:
    imported_record_ids = session.exec(
        select(OperationTrackingRecord.id).where(OperationTrackingRecord.source_type != "manual")
    ).all()
    if imported_record_ids:
        session.exec(
            delete(OperationTrackingRawRow).where(
                OperationTrackingRawRow.record_id.in_(imported_record_ids)
            )
        )
        session.exec(
            delete(OperationTrackingLink).where(
                OperationTrackingLink.record_id.in_(imported_record_ids)
            )
        )
        session.exec(
            delete(OperationTrackingRecord).where(
                OperationTrackingRecord.id.in_(imported_record_ids)
            )
        )

    grouped_rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in iter_operation_tracking_rows(tracking_file):
        sales_code = row["sales_code"]
        submitted_key = row["submitted_date_key"]
        if not sales_code or not submitted_key:
            continue
        grouped_rows.setdefault((sales_code, submitted_key), []).append(row)

    count = 0
    now = datetime.now()
    for (sales_code, submitted_key), rows in sorted(grouped_rows.items(), key=lambda item: item[0]):
        submitted_values = [row["submitted_at"] for row in rows if row["submitted_at"] is not None]
        completed_values = [row["completed_at"] for row in rows if row["completed_at"] is not None]
        tag_values: list[str | None] = []
        for row in rows:
            tag_values.extend([row["tag1"], row["tag2"], row["tag3"]])

        item_ids = {row["item_id"] for row in rows if row["item_id"]}
        source_sheet = rows[0]["source_sheet"] if rows else None
        record = OperationTrackingRecord(
            sales_code=sales_code,
            submitted_date_key=submitted_key,
            operator_group=join_unique_text((row["operator_group"] for row in rows), " / "),
            original_sku=join_unique_text((row["original_sku"] for row in rows), " / "),
            active_sku=join_unique_text((row["active_sku"] for row in rows), " / "),
            analyst=join_unique_text((row["analyst"] for row in rows), " / "),
            submitted_at=min(submitted_values) if submitted_values else None,
            submitted_text=join_unique_text((row["submitted_text"] for row in rows), " / "),
            completed_at=max(completed_values) if completed_values else None,
            completed_text=join_unique_text((row["completed_text"] for row in rows), " / "),
            issue_category=join_unique_text((row["issue_category"] for row in rows), " / "),
            tags=join_unique_text(tag_values, " / "),
            sku_analysis=join_unique_text((row["sku_analysis"] for row in rows), "\n"),
            link_analysis_summary=join_unique_text((row["link_analysis"] for row in rows), "\n"),
            special_note=join_unique_text((row["special_note"] for row in rows), "\n"),
            next_followup_text=join_unique_text((row["next_followup_text"] for row in rows), " / "),
            research_followup_text=join_unique_text((row["research_followup_text"] for row in rows), " / "),
            link_count=len(item_ids) if item_ids else len(rows),
            source_file=tracking_file.name,
            source_sheet=source_sheet,
            source_type="excel",
            source_key=f"{sales_code}::{submitted_key}",
            created_at=now,
            updated_at=now,
        )
        session.add(record)
        session.flush()

        for row in rows:
            session.add(
                OperationTrackingLink(
                    record_id=record.id,
                    sales_code=sales_code,
                    active_sku=row["active_sku"],
                    item_id=row["item_id"],
                    account=row["account"],
                    link_analysis=row["link_analysis"],
                    price_adjust_reason=row["price_adjust_reason"],
                    price_action=row["price_action"],
                    promotion_action=row["promotion_action"],
                    title_action=row["title_action"],
                    test_confirm=row["test_confirm"],
                    pls_action=row["pls_action"],
                    pla_action=row["pla_action"],
                    listing_action=row["listing_action"],
                    delisting_action=row["delisting_action"],
                    image_action=row["image_action"],
                    image_level=row["image_level"],
                    send_offer_action=row["send_offer_action"],
                    category_action=row["category_action"],
                    policy_action=row["policy_action"],
                    fitment_item_id_action=row["fitment_item_id_action"],
                    item_specifics_action=row["item_specifics_action"],
                    description_action=row["description_action"],
                    source_row_number=row["source_row_number"],
                    source_type="excel",
                )
            )
            session.add(
                OperationTrackingRawRow(
                    record_id=record.id,
                    sales_code=sales_code,
                    active_sku=row["active_sku"],
                    submitted_date_key=submitted_key,
                    source_file=tracking_file.name,
                    source_sheet=row["source_sheet"],
                    source_type="excel",
                    source_row_number=row["source_row_number"],
                    raw_payload_json=row["raw_payload_json"],
                )
            )
        count += 1

    return count


def _existing_sales_order_keys(session: Session) -> set[tuple[str, str, str]]:
    rows = session.exec(
        select(
            SalesOrderFact.order_uid,
            SalesOrderFact.sku,
            SalesOrderFact.item_id,
        )
    ).all()
    return {(order_uid, sku, item_id or "") for order_uid, sku, item_id in rows}


def import_sales_orders(session: Session, sales_file: Path) -> int:
    _, scope_skus = active_scope_sets(session)
    if not scope_skus:
        return 0

    existing_keys = _existing_sales_order_keys(session)
    sheet_name = find_preferred_sheet_name(sales_file, "总表")
    count = 0

    for row in read_sheet_rows(sales_file, sheet_name):
        order_uid = normalize_str(row.get("Order UID"))
        sku = normalize_str(row.get("SKU"))
        item_id = normalize_str(row.get("Item Number"))
        if not order_uid or not sku or sku not in scope_skus:
            continue

        row_key = (order_uid, sku, item_id or "")
        if row_key in existing_keys:
            continue

        session.add(
            SalesOrderFact(
                order_uid=order_uid,
                buyer_id=normalize_str(row.get("buyer ID")),
                ship_to_state=normalize_str(row.get("Ship To State")),
                ship_to_zip=normalize_str(row.get("Ship To Zip")),
                item_id=item_id,
                sku=sku,
                sold_via_promoted_listings=normalize_bool(row.get("Sold Via Promoted Listings")),
                quantity=normalize_int(row.get("Quantity")),
                store_name=normalize_str(row.get("店铺")),
                actual_receipt=normalize_float(row.get("实际收款额")),
                sale_date=safe_excel_date(row.get("Sale Date")),
                order_status=normalize_str(row.get("订单状态")),
                source_file=sales_file.name,
                source_sheet=sheet_name,
            )
        )
        existing_keys.add(row_key)
        count += 1

    return count


def _existing_traffic_keys(session: Session) -> set[tuple[str, str, str]]:
    rows = session.exec(
        select(
            TrafficWeekFact.week_label,
            TrafficWeekFact.sales_code,
            TrafficWeekFact.item_id,
        )
    ).all()
    return {(week_label, sales_code or "", item_id) for week_label, sales_code, item_id in rows}


def import_traffic_rows(session: Session, traffic_file: Path) -> int:
    scope_sales_codes, scope_skus = active_scope_sets(session)
    if not scope_sales_codes and not scope_skus:
        return 0

    existing_keys = _existing_traffic_keys(session)
    sheet_name = find_preferred_sheet_name(traffic_file, "Sheet1")
    count = 0

    for row in iter_traffic_rows(traffic_file, sheet_name):
        week_label = row["week_label"]
        item_id = row["item_id"]
        sales_code = row["sales_code"]
        sku = row["sku"]
        if not week_label or not item_id:
            continue

        in_scope = False
        if sales_code and sales_code in scope_sales_codes:
            in_scope = True
        elif sku and sku in scope_skus:
            in_scope = True
        if not in_scope:
            continue

        row_key = (week_label, sales_code or "", item_id)
        if row_key in existing_keys:
            continue

        session.add(
            TrafficWeekFact(
                week_label=week_label,
                item_id=item_id,
                sales_code=sales_code,
                account_name=row["account_name"],
                ebay_total_impressions=row["ebay_total_impressions"],
                quantity_sold=row["quantity_sold"],
                top20_promoted_impressions=row["top20_promoted_impressions"],
                top20_organic_impressions=row["top20_organic_impressions"],
                other_search_impressions=row["other_search_impressions"],
                total_search_impressions=row["total_search_impressions"],
                non_search_promoted_impressions=row["non_search_promoted_impressions"],
                non_search_organic_impressions=row["non_search_organic_impressions"],
                promoted_onsite_impressions=row["promoted_onsite_impressions"],
                promoted_offsite_impressions=row["promoted_offsite_impressions"],
                organic_onsite_impressions=row["organic_onsite_impressions"],
                total_page_views=row["total_page_views"],
                promoted_onsite_page_views=row["promoted_onsite_page_views"],
                promoted_offsite_page_views=row["promoted_offsite_page_views"],
                organic_onsite_page_views=row["organic_onsite_page_views"],
                organic_offsite_page_views=row["organic_offsite_page_views"],
                source_file=traffic_file.name,
                source_sheet=sheet_name,
            )
        )
        existing_keys.add(row_key)
        count += 1

    return count


def parse_stat_month(sheet_name: str) -> date | None:
    match = re.search(r"(\d{2})\.(\d{1,2})月", sheet_name)
    if not match:
        return None
    year = 2000 + int(match.group(1))
    month = int(match.group(2))
    return date(year, month, 1)


def row_value_by_keywords(row: dict[str, Any], *keywords: str) -> Any:
    for header, value in row.items():
        if header and all(keyword in header for keyword in keywords):
            return value
    return None


def import_market_month_snapshots(session: Session, market_file: Path) -> int:
    scope_sales_codes, scope_skus = active_scope_sets(session)
    if not scope_sales_codes and not scope_skus:
        session.exec(delete(MarketMonthSnapshot))
        return 0

    workbook = load_workbook(market_file, read_only=True, data_only=True)
    try:
        sheet_names = [name for name in workbook.sheetnames if parse_stat_month(name) is not None]
    finally:
        workbook.close()

    session.exec(delete(MarketMonthSnapshot))

    count = 0
    for sheet_name in sheet_names:
        stat_month = parse_stat_month(sheet_name)
        if stat_month is None:
            continue

        for row in read_sheet_rows(market_file, sheet_name):
            sales_code = normalize_str(row.get("编号"))
            sku = normalize_str(row.get("SKU(复制价格匹配表)"))
            if not sku:
                continue

            in_scope = False
            if sales_code and sales_code in scope_sales_codes:
                in_scope = True
            elif sku in scope_skus:
                in_scope = True
            if not in_scope:
                continue

            share_raw = row_value_by_keywords(row, "我们", "市占比")
            share_text = normalize_str(share_raw)
            share_value = normalize_ratio(share_raw)
            market_status_month = share_text if share_value is None and share_text else "normal"

            session.add(
                MarketMonthSnapshot(
                    stat_month=stat_month,
                    sales_code=sales_code,
                    sku=sku,
                    listing_start_date=safe_excel_date(row.get("实际上架时间")),
                    market_volume_month=normalize_int(row.get("市场总销量")),
                    my_volume_month=normalize_int(row_value_by_keywords(row, "我们", "总销量")),
                    competitor_volume_month=normalize_int(row_value_by_keywords(row, "对手", "总销量")),
                    my_share_month=share_value,
                    market_status_month=market_status_month,
                    stockout_days_month=normalize_int(row.get("月断货天数")),
                    has_multi_variant_competitor=normalize_bool(row.get("是否有多属性对手")),
                    month_end_low_price=normalize_float(row_value_by_keywords(row, "最低价")),
                    avg_price_month=normalize_float(row_value_by_keywords(row, "月均价")),
                    competitor_revenue_month=normalize_float(row.get("对手预估销售额")),
                    source_file=market_file.name,
                    source_sheet=sheet_name,
                )
            )
            count += 1

    return count


def refresh_scope_if_changed(session: Session, state: dict[str, Any]) -> int:
    current_hash = file_hash(SCOPE_FILE)
    previous_hash = state.get("scope_file_hash")
    if current_hash == previous_hash:
        return 0
    rows = import_scope(session)
    state["scope_file_hash"] = current_hash
    state["scope_file_name"] = SCOPE_FILE.name
    state["scope_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_restrictions_if_changed(session: Session, state: dict[str, Any]) -> int:
    current_hash = file_hash(RESTRICTION_FILE)
    previous_hash = state.get("restriction_file_hash")
    if current_hash == previous_hash:
        return 0
    rows = import_restrictions(session)
    state["restriction_file_hash"] = current_hash
    state["restriction_file_name"] = RESTRICTION_FILE.name
    state["restriction_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_listings_if_changed(session: Session, state: dict[str, Any]) -> int:
    tracking_file = discover_latest_tracking_file()
    if tracking_file is None:
        return 0

    current_hash = file_hash(tracking_file)
    previous_hash = state.get("listing_file_hash")
    if current_hash == previous_hash:
        return 0

    rows = import_listings(session, tracking_file)
    state["listing_file_hash"] = current_hash
    state["listing_file_name"] = tracking_file.name
    state["listing_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_operation_tracking_if_changed(session: Session, state: dict[str, Any]) -> int:
    tracking_file = discover_operation_tracking_file()
    if tracking_file is None:
        return 0

    current_hash = file_hash(tracking_file)
    previous_hash = state.get("operation_tracking_file_hash")
    if current_hash == previous_hash:
        return 0

    rows = import_operation_tracking_records(session, tracking_file)
    state["operation_tracking_file_hash"] = current_hash
    state["operation_tracking_file_name"] = tracking_file.name
    state["operation_tracking_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_sales_if_changed(session: Session, state: dict[str, Any]) -> int:
    sales_file = discover_latest_sales_file()
    if sales_file is None:
        return 0

    current_hash = file_hash(sales_file)
    previous_hash = state.get("sales_file_hash")
    if current_hash == previous_hash:
        return 0

    rows = import_sales_orders(session, sales_file)
    state["sales_file_hash"] = current_hash
    state["sales_file_name"] = sales_file.name
    state["sales_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_traffic_if_changed(session: Session, state: dict[str, Any]) -> int:
    traffic_file = discover_latest_traffic_file()
    if traffic_file is None:
        return 0

    current_hash = file_hash(traffic_file)
    previous_hash = state.get("traffic_file_hash")
    if current_hash == previous_hash:
        return 0

    rows = import_traffic_rows(session, traffic_file)
    state["traffic_file_hash"] = current_hash
    state["traffic_file_name"] = traffic_file.name
    state["traffic_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def refresh_market_month_if_changed(session: Session, state: dict[str, Any]) -> int:
    if not MARKET_MONTH_FILE.exists():
        return 0

    current_hash = file_hash(MARKET_MONTH_FILE)
    current_scope_hash = state.get("scope_file_hash")
    previous_hash = state.get("market_month_file_hash")
    previous_scope_hash = state.get("market_month_scope_hash")

    if current_hash == previous_hash and current_scope_hash == previous_scope_hash:
        return 0

    rows = import_market_month_snapshots(session, MARKET_MONTH_FILE)
    state["market_month_file_hash"] = current_hash
    state["market_month_scope_hash"] = current_scope_hash
    state["market_month_file_name"] = MARKET_MONTH_FILE.name
    state["market_month_updated_at"] = datetime.now().isoformat(timespec="seconds")
    return rows


def reset_recommendations(session: Session) -> int:
    rows = session.exec(select(Recommendation)).all()
    count = len(rows)
    if count:
        session.exec(delete(Recommendation))
    return count


def run_import(pw_file: Path | None = None) -> tuple[list[ImportStats], Path]:
    create_db_and_tables()
    state = load_state()
    target_pw_file = pw_file or discover_latest_pw_file()

    with Session(engine) as session:
        recommendation_rows = reset_recommendations(session)
        scope_rows = refresh_scope_if_changed(session, state)
        restriction_rows = refresh_restrictions_if_changed(session, state)
        listing_rows = refresh_listings_if_changed(session, state)
        operation_tracking_rows = refresh_operation_tracking_if_changed(session, state)
        sales_rows = refresh_sales_if_changed(session, state)
        traffic_rows = refresh_traffic_if_changed(session, state)
        market_month_rows = refresh_market_month_if_changed(session, state)
        snapshot_rows = import_pw_snapshots(session, target_pw_file)
        session.commit()

    state["last_pw_file"] = str(target_pw_file)
    state["last_pw_imported_at"] = datetime.now().isoformat(timespec="seconds")
    save_state(state)

    return (
        [
            ImportStats("recommendation_reset", recommendation_rows),
            ImportStats("sku_scope_refreshed", scope_rows),
            ImportStats("sku_restriction_refreshed", restriction_rows),
            ImportStats("sku_listing_refreshed", listing_rows),
            ImportStats("operation_tracking_record_refreshed", operation_tracking_rows),
            ImportStats("sales_order_fact_added", sales_rows),
            ImportStats("traffic_week_fact_added", traffic_rows),
            ImportStats("market_month_snapshot_refreshed", market_month_rows),
            ImportStats("pw_snapshot_added", snapshot_rows),
        ],
        target_pw_file,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导入 PW、分配表、限制表、链接表、销售表、流量表和月度市场基线表。")
    parser.add_argument(
        "pw_file",
        nargs="?",
        help="可选：手动指定一个 PW Excel 文件路径；不传则自动选择最新文件。",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    selected_pw_file = Path(args.pw_file).expanduser().resolve() if args.pw_file else None
    stats, used_pw_file = run_import(selected_pw_file)
    print(f"database: {DB_PATH}")
    print(f"pw_file: {used_pw_file}")
    for item in stats:
        print(f"{item.table}: {item.rows}")
