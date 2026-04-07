from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook
from sqlmodel import Session, delete, select

from app.db.models import PWSnapshot, Recommendation, SKUListing, SKURestriction, SKUScope
from app.db.session import DB_PATH, create_db_and_tables, engine


BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "Data"
PW_DIR = DATA_DIR / "PW数据"
DEFAULT_PW_FILE = DATA_DIR / "EbayPW分析导出_近一月.xlsx"
SCOPE_FILE = DATA_DIR / "分配表.xlsx"
RESTRICTION_FILE = DATA_DIR / "亏本强制涨价.xlsx"
STATE_FILE = DATA_DIR / "import_state.json"
TRACKING_FILE_GLOB = "1-运营跟踪表 *.xlsx"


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
        value = value.strip().replace("%", "")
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


def read_sheet_rows(path: Path, sheet_name: str) -> Iterable[dict[str, Any]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook[sheet_name]
        rows = sheet.iter_rows(values_only=True)
        headers = [str(cell).strip() if cell is not None else "" for cell in next(rows)]
        for row in rows:
            if row is None:
                continue
            values = list(row)
            if not any(cell not in (None, "") for cell in values):
                continue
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


def discover_latest_pw_file() -> Path:
    candidates: list[Path] = []
    if PW_DIR.exists():
        candidates.extend(PW_DIR.glob("*.xlsx"))
    if DEFAULT_PW_FILE.exists():
        candidates.append(DEFAULT_PW_FILE)
    if not candidates:
        raise FileNotFoundError("未找到可导入的 PW Excel 文件。")
    return max(candidates, key=lambda path: path.stat().st_mtime)


def discover_latest_tracking_file() -> Path | None:
    candidates = list(DATA_DIR.glob(TRACKING_FILE_GLOB))
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def find_tracking_sheet_name(path: Path) -> str | None:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet_name in workbook.sheetnames:
            normalized = sheet_name.replace(" ", "").lower()
            if "dc记录" in sheet_name or "dc" in normalized:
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
                category_level_1_cn=normalize_str(row.get("一级类目%中文名称")),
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


def _existing_snapshot_keys(session: Session) -> set[tuple[str, str, str, str]]:
    rows = session.exec(
        select(
            PWSnapshot.stat_date,
            PWSnapshot.sales_code,
            PWSnapshot.sku,
            PWSnapshot.competitor_type,
        )
    ).all()
    return {
        (stat_date.isoformat(), sales_code, sku, competitor_type)
        for stat_date, sales_code, sku, competitor_type in rows
    }


def import_pw_snapshots(session: Session, pw_file: Path) -> int:
    existing_keys = _existing_snapshot_keys(session)
    count = 0
    for row in read_sheet_rows(pw_file, "EbayPW分析"):
        sku = normalize_str(row.get("在售SKU"))
        sales_code = normalize_str(row.get("销售编号"))
        competitor_type = normalize_str(row.get("竞品类型"))
        stat_raw = row.get("统计时间")
        if not sku or not sales_code or not competitor_type or stat_raw in (None, ""):
            continue

        stat_date = excel_serial_to_date(stat_raw)
        snapshot_key = (stat_date.isoformat(), sales_code, sku, competitor_type)
        if snapshot_key in existing_keys:
            continue

        session.add(
            PWSnapshot(
                stat_date=stat_date,
                stat_datetime_raw=normalize_str(stat_raw),
                sales_code=sales_code,
                sku=sku,
                analyst=normalize_str(row.get("分析人")),
                researcher=normalize_str(row.get("调研人")),
                team=normalize_str(row.get("运营小组")),
                product_name=normalize_str(row.get("中文名称")),
                competitor_type=competitor_type,
                my_price=normalize_float(row.get("在售最低价（含运费）")),
                my_price_max=normalize_float(row.get("在售最高价（含运费）")),
                is_loss=normalize_bool(row.get("是否亏本")),
                stock=normalize_float(row.get("可卖库存")),
                stock_week_us=normalize_float(row.get("美国库存可售周")),
                stock_week_total=normalize_float(row.get("美国+海上库存可售周")),
                my_sales_7d=normalize_float(row.get("近7日自店销量")),
                competitor_sales_7d=normalize_float(row.get("近7日对手销量")),
                my_share_7d=normalize_ratio(row.get("近7日自店市占比")),
                is_top_sales=normalize_bool(row.get("是否销量第一")),
                issue_tag=normalize_str(row.get("问题标签")),
                market_low_price=normalize_float(row.get("近7天市场最低价-价格")),
                market_low_sales=normalize_float(row.get("近7天市场最低价-销量")),
                market_low_item_id=normalize_str(row.get("近7天市场最低价-链接")),
                market_low_name=normalize_str(row.get("近7天市场最低价-店铺名")),
                low_price=normalize_float(row.get("近7天出单最低价-价格")),
                low_sales=normalize_float(row.get("近7天出单最低价-销量")),
                low_item_id=normalize_str(row.get("近7天出单最低价-链接")),
                low_name=normalize_str(row.get("近7天出单最低价-店铺名")),
                best_price=normalize_float(row.get("近7天出单最好-价格")),
                best_sales=normalize_float(row.get("近7天出单最好-销量")),
                best_item_id=normalize_str(row.get("近7天出单最好-链接")),
                best_name=normalize_str(row.get("近7天出单最好-店铺名")),
            )
        )
        existing_keys.add(snapshot_key)
        count += 1
    return count


def import_listings(session: Session, tracking_file: Path) -> int:
    sheet_name = find_tracking_sheet_name(tracking_file)
    if sheet_name is None:
        return 0

    scope_skus = {
        sku
        for sku in session.exec(
            select(SKUScope.sku).where(SKUScope.is_active.is_(True))
        ).all()
        if sku
    }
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
            ImportStats("pw_snapshot_added", snapshot_rows),
        ],
        target_pw_file,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="导入 PW、分配表和禁止跟价名单")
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
