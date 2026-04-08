from datetime import date, datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class PWSnapshot(SQLModel, table=True):
    __tablename__ = "pw_snapshot"

    id: Optional[int] = Field(default=None, primary_key=True)

    stat_date: date = Field(index=True)
    stat_datetime_raw: Optional[str] = Field(default=None)
    sales_code: str = Field(index=True)
    sku: str = Field(index=True)

    analyst: Optional[str] = Field(default=None)
    researcher: Optional[str] = Field(default=None)
    team: Optional[str] = Field(default=None)
    product_name: Optional[str] = Field(default=None)
    competitor_type: str = Field(index=True)

    my_price: Optional[float] = Field(default=None)
    my_price_max: Optional[float] = Field(default=None)
    is_loss: Optional[bool] = Field(default=None)
    stock: Optional[float] = Field(default=None)
    stock_week_us: Optional[float] = Field(default=None)
    stock_week_total: Optional[float] = Field(default=None)

    my_sales_7d: Optional[float] = Field(default=None)
    competitor_sales_7d: Optional[float] = Field(default=None)
    my_share_7d: Optional[float] = Field(default=None)

    is_top_sales: Optional[bool] = Field(default=None)
    issue_tag: Optional[str] = Field(default=None)

    market_low_price: Optional[float] = Field(default=None)
    market_low_sales: Optional[float] = Field(default=None)
    market_low_item_id: Optional[str] = Field(default=None)
    market_low_name: Optional[str] = Field(default=None)

    low_price: Optional[float] = Field(default=None)
    low_sales: Optional[float] = Field(default=None)
    low_item_id: Optional[str] = Field(default=None)
    low_name: Optional[str] = Field(default=None)

    best_price: Optional[float] = Field(default=None)
    best_sales: Optional[float] = Field(default=None)
    best_item_id: Optional[str] = Field(default=None)
    best_name: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow)


class SKUScope(SQLModel, table=True):
    __tablename__ = "sku_scope"

    id: Optional[int] = Field(default=None, primary_key=True)

    sales_code: Optional[str] = Field(default=None, index=True)
    sku: str = Field(index=True, unique=True)

    category_detail: Optional[str] = Field(default=None)
    category_level_1_cn: Optional[str] = Field(default=None)
    category_rule_new: Optional[str] = Field(default=None)
    category_level_2: Optional[str] = Field(default=None)
    product_name: Optional[str] = Field(default=None)

    owner: Optional[str] = Field(default=None, index=True)
    is_active: bool = Field(default=True)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SKURestriction(SQLModel, table=True):
    __tablename__ = "sku_restriction"

    id: Optional[int] = Field(default=None, primary_key=True)

    sales_code: Optional[str] = Field(default=None, index=True)
    sku: str = Field(index=True, unique=True)

    restriction_type: str = Field(default="no_follow_price")
    reason: Optional[str] = Field(default="亏本强制涨价名单")
    is_active: bool = Field(default=True)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Recommendation(SQLModel, table=True):
    __tablename__ = "recommendation"

    id: Optional[int] = Field(default=None, primary_key=True)

    stat_date: date = Field(index=True)
    sku: str = Field(index=True)
    sales_code: Optional[str] = Field(default=None, index=True)
    snapshot_id: Optional[int] = Field(default=None, index=True)

    current_price: Optional[float] = Field(default=None)
    suggested_price: Optional[float] = Field(default=None)
    price_diff: Optional[float] = Field(default=None)
    price_diff_pct: Optional[float] = Field(default=None)

    action: str
    action_label: Optional[str] = Field(default=None)
    status: str = Field(default="pending", index=True)

    reason: Optional[str] = Field(default=None)
    reason_detail: Optional[str] = Field(default=None)
    confidence: Optional[float] = Field(default=None)

    rule_version: Optional[str] = Field(default=None)
    is_restricted: bool = Field(default=False)
    needs_manual_review: bool = Field(default=False)

    ref_low_price: Optional[float] = Field(default=None)
    ref_low_sales: Optional[float] = Field(default=None)
    ref_low_item_id: Optional[str] = Field(default=None)
    ref_low_name: Optional[str] = Field(default=None)

    ref_best_price: Optional[float] = Field(default=None)
    ref_best_sales: Optional[float] = Field(default=None)
    ref_best_item_id: Optional[str] = Field(default=None)
    ref_best_name: Optional[str] = Field(default=None)

    operator: Optional[str] = Field(default=None, index=True)
    operated_at: Optional[datetime] = Field(default=None)
    operator_note: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SKUOperationLog(SQLModel, table=True):
    __tablename__ = "sku_operation_log"

    id: Optional[int] = Field(default=None, primary_key=True)

    sku: str = Field(index=True)
    sales_code: Optional[str] = Field(default=None, index=True)
    stat_date: Optional[date] = Field(default=None, index=True)

    operation_type: str = Field(index=True)
    operation_result: str = Field(index=True)
    operator: Optional[str] = Field(default=None, index=True)
    note: Optional[str] = Field(default=None)

    current_price: Optional[float] = Field(default=None)
    suggested_price: Optional[float] = Field(default=None)
    is_loss: Optional[bool] = Field(default=None)

    rule_status: Optional[str] = Field(default=None)
    market_status: Optional[str] = Field(default=None)
    inventory_status: Optional[str] = Field(default=None)
    recommendation_action: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class SKUListing(SQLModel, table=True):
    __tablename__ = "sku_listing"

    id: Optional[int] = Field(default=None, primary_key=True)

    sku: str = Field(index=True)
    item_id: str = Field(index=True)
    store_name: Optional[str] = Field(default=None, index=True)

    listing_price: Optional[float] = Field(default=None)
    listing_title: Optional[str] = Field(default=None)
    listing_stock: Optional[int] = Field(default=None)
    historical_sold: Optional[int] = Field(default=None)
    site: Optional[str] = Field(default=None)

    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)
    source_date: Optional[date] = Field(default=None, index=True)
    is_current: bool = Field(default=True, index=True)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SKUTag(SQLModel, table=True):
    __tablename__ = "sku_tag"

    id: Optional[int] = Field(default=None, primary_key=True)

    sku: str = Field(index=True)
    tag_name: str = Field(index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
