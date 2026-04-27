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
    market_low_group: Optional[str] = Field(default=None)

    low_price: Optional[float] = Field(default=None)
    low_sales: Optional[float] = Field(default=None)
    low_item_id: Optional[str] = Field(default=None)
    low_name: Optional[str] = Field(default=None)
    low_group: Optional[str] = Field(default=None)

    best_price: Optional[float] = Field(default=None)
    best_sales: Optional[float] = Field(default=None)
    best_item_id: Optional[str] = Field(default=None)
    best_name: Optional[str] = Field(default=None)
    best_group: Optional[str] = Field(default=None)

    top10_price_min: Optional[float] = Field(default=None)
    top10_price_max: Optional[float] = Field(default=None)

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


class SalesOrderFact(SQLModel, table=True):
    __tablename__ = "sales_order_fact"

    id: Optional[int] = Field(default=None, primary_key=True)

    order_uid: str = Field(index=True)
    buyer_id: Optional[str] = Field(default=None, index=True)
    ship_to_state: Optional[str] = Field(default=None)
    ship_to_zip: Optional[str] = Field(default=None)

    item_id: Optional[str] = Field(default=None, index=True)
    sku: str = Field(index=True)
    sold_via_promoted_listings: Optional[bool] = Field(default=None)
    quantity: Optional[int] = Field(default=None)

    store_name: Optional[str] = Field(default=None, index=True)
    actual_receipt: Optional[float] = Field(default=None)
    sale_date: Optional[date] = Field(default=None, index=True)
    order_status: Optional[str] = Field(default=None, index=True)

    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class TrafficWeekFact(SQLModel, table=True):
    __tablename__ = "traffic_week_fact"

    id: Optional[int] = Field(default=None, primary_key=True)

    week_label: str = Field(index=True)
    item_id: str = Field(index=True)
    sales_code: Optional[str] = Field(default=None, index=True)
    account_name: Optional[str] = Field(default=None, index=True)

    ebay_total_impressions: Optional[int] = Field(default=None)
    quantity_sold: Optional[int] = Field(default=None)
    top20_promoted_impressions: Optional[int] = Field(default=None)
    top20_organic_impressions: Optional[int] = Field(default=None)
    other_search_impressions: Optional[int] = Field(default=None)
    total_search_impressions: Optional[int] = Field(default=None)
    non_search_promoted_impressions: Optional[int] = Field(default=None)
    non_search_organic_impressions: Optional[int] = Field(default=None)

    promoted_onsite_impressions: Optional[int] = Field(default=None)
    promoted_offsite_impressions: Optional[int] = Field(default=None)
    organic_onsite_impressions: Optional[int] = Field(default=None)
    total_page_views: Optional[int] = Field(default=None)
    promoted_onsite_page_views: Optional[int] = Field(default=None)
    promoted_offsite_page_views: Optional[int] = Field(default=None)
    organic_onsite_page_views: Optional[int] = Field(default=None)
    organic_offsite_page_views: Optional[int] = Field(default=None)

    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class MarketMonthSnapshot(SQLModel, table=True):
    __tablename__ = "market_month_snapshot"

    id: Optional[int] = Field(default=None, primary_key=True)

    stat_month: date = Field(index=True)
    sales_code: Optional[str] = Field(default=None, index=True)
    sku: str = Field(index=True)

    listing_start_date: Optional[date] = Field(default=None, index=True)
    market_volume_month: Optional[int] = Field(default=None)
    my_volume_month: Optional[int] = Field(default=None)
    competitor_volume_month: Optional[int] = Field(default=None)
    my_share_month: Optional[float] = Field(default=None)
    market_status_month: Optional[str] = Field(default=None, index=True)

    stockout_days_month: Optional[int] = Field(default=None)
    has_multi_variant_competitor: Optional[bool] = Field(default=None)
    month_end_low_price: Optional[float] = Field(default=None)
    avg_price_month: Optional[float] = Field(default=None)
    competitor_revenue_month: Optional[float] = Field(default=None)

    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class SKUTag(SQLModel, table=True):
    __tablename__ = "sku_tag"

    id: Optional[int] = Field(default=None, primary_key=True)

    sku: str = Field(index=True)
    tag_name: str = Field(index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class OperationTrackingRecord(SQLModel, table=True):
    __tablename__ = "operation_tracking_record"

    id: Optional[int] = Field(default=None, primary_key=True)

    sales_code: str = Field(index=True)
    submitted_date_key: str = Field(index=True)

    operator_group: Optional[str] = Field(default=None, index=True)
    original_sku: Optional[str] = Field(default=None, index=True)
    active_sku: Optional[str] = Field(default=None, index=True)
    analyst: Optional[str] = Field(default=None, index=True)

    submitted_at: Optional[datetime] = Field(default=None, index=True)
    submitted_text: Optional[str] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None, index=True)
    completed_text: Optional[str] = Field(default=None)

    issue_category: Optional[str] = Field(default=None, index=True)
    tags: Optional[str] = Field(default=None, index=True)
    sku_analysis: Optional[str] = Field(default=None)
    link_analysis_summary: Optional[str] = Field(default=None)
    special_note: Optional[str] = Field(default=None)
    next_followup_text: Optional[str] = Field(default=None)
    research_followup_text: Optional[str] = Field(default=None)

    link_count: int = Field(default=0)
    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)
    source_type: str = Field(default="excel", index=True)
    source_key: str = Field(index=True)

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class OperationTrackingLink(SQLModel, table=True):
    __tablename__ = "operation_tracking_link"

    id: Optional[int] = Field(default=None, primary_key=True)

    record_id: int = Field(index=True)
    sales_code: str = Field(index=True)
    active_sku: Optional[str] = Field(default=None, index=True)
    item_id: Optional[str] = Field(default=None, index=True)
    account: Optional[str] = Field(default=None, index=True)

    link_analysis: Optional[str] = Field(default=None)
    price_adjust_reason: Optional[str] = Field(default=None)
    price_action: Optional[str] = Field(default=None)
    promotion_action: Optional[str] = Field(default=None)
    title_action: Optional[str] = Field(default=None)
    test_confirm: Optional[str] = Field(default=None)
    pls_action: Optional[str] = Field(default=None)
    pla_action: Optional[str] = Field(default=None)
    listing_action: Optional[str] = Field(default=None)
    delisting_action: Optional[str] = Field(default=None)
    image_action: Optional[str] = Field(default=None)
    image_level: Optional[str] = Field(default=None)
    send_offer_action: Optional[str] = Field(default=None)
    category_action: Optional[str] = Field(default=None)
    policy_action: Optional[str] = Field(default=None)
    fitment_item_id_action: Optional[str] = Field(default=None)
    item_specifics_action: Optional[str] = Field(default=None)
    description_action: Optional[str] = Field(default=None)

    source_row_number: Optional[int] = Field(default=None, index=True)
    source_type: str = Field(default="excel", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)


class OperationTrackingRawRow(SQLModel, table=True):
    __tablename__ = "operation_tracking_raw_row"

    id: Optional[int] = Field(default=None, primary_key=True)

    record_id: Optional[int] = Field(default=None, index=True)
    sales_code: Optional[str] = Field(default=None, index=True)
    active_sku: Optional[str] = Field(default=None, index=True)
    submitted_date_key: Optional[str] = Field(default=None, index=True)

    source_file: Optional[str] = Field(default=None)
    source_sheet: Optional[str] = Field(default=None)
    source_type: str = Field(default="excel", index=True)
    source_row_number: int = Field(index=True)
    raw_payload_json: str

    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
