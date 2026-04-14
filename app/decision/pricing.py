from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from app.db.models import PWSnapshot


@dataclass
class PricingMetrics:
    is_restricted: bool
    is_inventory_tight: bool
    has_price_increase_5d: bool

    is_loss: bool
    price_position_protected: bool

    has_low_price_competitor: bool
    has_high_price_competitor: bool
    has_lower_order_competitor: bool
    no_order_competitor: bool
    mostly_only_us_ordering: bool

    share_avg_1w: float | None
    share_avg_2w: float | None
    share_avg_prev_2w: float | None
    share_change_pct_2w: float | None
    has_reliable_share_baseline: bool
    is_high_share_long_term: bool
    is_high_share_pulling_back: bool
    is_share_down: bool
    is_share_down_large: bool
    is_share_low: bool
    share_not_improved: bool

    sales_avg_2w: float | None
    sales_avg_prev_2w: float | None
    sales_change_pct_2w: float | None
    has_reliable_sales_baseline: bool
    is_sales_stable: bool
    is_sales_down: bool
    is_sales_bad: bool
    sales_not_improved: bool

    had_test_raise_no_competitor: bool
    had_test_drop_no_competitor: bool


@dataclass
class PricingDecision:
    action: str
    label: str
    reason: str
    triggered_rule: str


def _mean(values: Iterable[float | None]) -> float | None:
    valid = [value for value in values if value is not None]
    if not valid:
        return None
    return sum(valid) / len(valid)


def _slice_recent(history: list[PWSnapshot], size: int) -> list[PWSnapshot]:
    return history[-size:]


def _slice_previous(history: list[PWSnapshot], current_size: int, previous_size: int) -> list[PWSnapshot]:
    if len(history) <= current_size:
        return []
    return history[-(current_size + previous_size) : -current_size]


def _pct_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return (current - previous) / previous


def _has_price_increase_last_5(history: list[PWSnapshot]) -> bool:
    recent = _slice_recent(history, 5)
    for index in range(1, len(recent)):
        previous = recent[index - 1].my_price
        current = recent[index].my_price
        if previous is not None and current is not None and current > previous:
            return True
    return False


def _is_price_at_or_below_reference(price: float | None, reference: float | None) -> bool:
    if price is None or reference is None:
        return False
    return price <= reference


def build_pricing_metrics(
    history: list[PWSnapshot],
    *,
    latest: PWSnapshot | None,
    restricted: bool,
    recent_action_labels: list[str] | None = None,
) -> PricingMetrics:
    recent_action_labels = recent_action_labels or []
    recent_7 = _slice_recent(history, 7)
    recent_14 = _slice_recent(history, 14)
    prev_14 = _slice_previous(history, 14, 14)

    sales_avg_2w = _mean([item.my_sales_7d for item in recent_14])
    sales_avg_prev_2w = _mean([item.my_sales_7d for item in prev_14])
    sales_change_pct_2w = _pct_change(sales_avg_2w, sales_avg_prev_2w)
    has_reliable_sales_baseline = sales_avg_prev_2w is not None and sales_avg_prev_2w >= 2

    share_avg_1w = _mean([item.my_share_7d for item in recent_7])
    share_avg_2w = _mean([item.my_share_7d for item in recent_14])
    share_avg_prev_2w = _mean([item.my_share_7d for item in prev_14])
    share_change_pct_2w = _pct_change(share_avg_2w, share_avg_prev_2w)
    has_reliable_share_baseline = share_avg_prev_2w is not None and share_avg_prev_2w >= 0.10

    best_sales_avg_1w = _mean([item.best_sales for item in recent_7])
    best_sales_recent_values = [item.best_sales for item in recent_7 if item.best_sales is not None]
    best_item_ids_recent = [item.best_item_id for item in recent_7 if item.best_item_id]

    has_low_price_competitor = (
        latest is not None
        and latest.low_price is not None
        and latest.my_price is not None
        and latest.low_price < latest.my_price
    )
    has_high_price_competitor = (
        latest is not None
        and latest.best_price is not None
        and latest.my_price is not None
        and latest.best_price > latest.my_price
    )
    has_lower_order_competitor = (
        latest is not None
        and latest.best_price is not None
        and latest.my_price is not None
        and latest.best_item_id is not None
        and latest.best_price < latest.my_price
    )

    no_order_competitor = len(best_item_ids_recent) == 0 or all(
        value == 0 for value in best_sales_recent_values
    )
    mostly_only_us_ordering = best_sales_avg_1w is not None and best_sales_avg_1w <= 1
    price_position_protected = (
        latest is not None
        and (
            _is_price_at_or_below_reference(latest.my_price, latest.low_price)
            or _is_price_at_or_below_reference(latest.my_price, latest.top10_price_min)
        )
    )
    is_high_share_long_term = share_avg_2w is not None and share_avg_2w >= 0.75
    is_high_share_pulling_back = (
        is_high_share_long_term
        and has_reliable_share_baseline
        and share_change_pct_2w is not None
        and share_change_pct_2w <= -0.15
    )

    return PricingMetrics(
        is_restricted=restricted,
        is_inventory_tight=(
            latest is not None
            and latest.stock_week_us is not None
            and latest.stock_week_us < 3
        ),
        has_price_increase_5d=_has_price_increase_last_5(history),
        is_loss=bool(latest.is_loss) if latest is not None and latest.is_loss is not None else False,
        price_position_protected=price_position_protected,
        has_low_price_competitor=has_low_price_competitor,
        has_high_price_competitor=has_high_price_competitor,
        has_lower_order_competitor=has_lower_order_competitor,
        no_order_competitor=no_order_competitor,
        mostly_only_us_ordering=mostly_only_us_ordering,
        share_avg_1w=share_avg_1w,
        share_avg_2w=share_avg_2w,
        share_avg_prev_2w=share_avg_prev_2w,
        share_change_pct_2w=share_change_pct_2w,
        has_reliable_share_baseline=has_reliable_share_baseline,
        is_high_share_long_term=is_high_share_long_term,
        is_high_share_pulling_back=is_high_share_pulling_back,
        is_share_down=(
            has_reliable_share_baseline
            and share_change_pct_2w is not None
            and share_change_pct_2w <= -0.15
        ),
        is_share_down_large=(
            has_reliable_share_baseline
            and share_change_pct_2w is not None
            and share_change_pct_2w <= -0.30
        ),
        is_share_low=share_avg_1w is not None and share_avg_1w < 0.40,
        share_not_improved=share_change_pct_2w is not None and share_change_pct_2w < 0.05,
        sales_avg_2w=sales_avg_2w,
        sales_avg_prev_2w=sales_avg_prev_2w,
        sales_change_pct_2w=sales_change_pct_2w,
        has_reliable_sales_baseline=has_reliable_sales_baseline,
        is_sales_stable=(
            has_reliable_sales_baseline
            and sales_change_pct_2w is not None
            and abs(sales_change_pct_2w) <= 0.10
        ),
        is_sales_down=(
            has_reliable_sales_baseline
            and sales_change_pct_2w is not None
            and sales_change_pct_2w <= -0.15
        ),
        is_sales_bad=(
            has_reliable_sales_baseline
            and sales_change_pct_2w is not None
            and sales_change_pct_2w <= -0.20
        ),
        sales_not_improved=sales_change_pct_2w is not None and sales_change_pct_2w < 0.05,
        had_test_raise_no_competitor=any(
            "涨价-市场无对手测试涨价" in label for label in recent_action_labels
        ),
        had_test_drop_no_competitor=any(
            "降价-测试降价" in label for label in recent_action_labels
        ),
    )


def decide_pricing_action(metrics: PricingMetrics) -> PricingDecision:
    if metrics.had_test_drop_no_competitor and metrics.sales_not_improved and metrics.share_not_improved:
        return PricingDecision(
            action="建议涨价",
            label="涨价-回调无效测试降价",
            reason="此前测试降价后，近两周销量与市占没有明显改善，可尝试反向测试涨价。",
            triggered_rule="RAISE_REVERT_INVALID_TEST_DROP",
        )

    if (
        not metrics.is_inventory_tight
        and not metrics.is_restricted
        and metrics.had_test_raise_no_competitor
        and metrics.is_sales_down
        and metrics.is_share_down_large
    ):
        return PricingDecision(
            action="建议降价",
            label="降价-回调无效测试涨价",
            reason="此前测试涨价后，近两周销量与市占出现较大下滑，建议回调降价。",
            triggered_rule="DROP_REVERT_INVALID_TEST_RAISE",
        )

    allow_raise = not (not metrics.is_inventory_tight and metrics.has_price_increase_5d)
    allow_drop = not metrics.is_inventory_tight and not metrics.is_restricted

    if metrics.is_loss and not metrics.is_restricted:
        return PricingDecision(
            action="人工判断",
            label="亏本人工判别",
            reason="当前 SKU 处于亏本状态，且不在亏本涨价清单内，先转人工判别处理。",
            triggered_rule="MANUAL_LOSS_REVIEW",
        )

    if metrics.is_inventory_tight:
        return PricingDecision(
            action="建议涨价",
            label="涨价-库存不足涨价",
            reason="美国可售周低于 3，优先保护库存与利润。",
            triggered_rule="RAISE_LOW_STOCK",
        )

    if allow_raise and metrics.is_loss and metrics.has_lower_order_competitor and metrics.is_sales_stable:
        return PricingDecision(
            action="建议涨价",
            label="涨价-亏本领涨对手",
            reason="当前亏本，且存在更低价的出单对手，但近两周销量稳定，可尝试领涨修复利润。",
            triggered_rule="RAISE_LOSS_LEAD_COMPETITOR",
        )

    if (
        allow_raise
        and not metrics.is_high_share_pulling_back
        and metrics.is_high_share_long_term
        and (metrics.mostly_only_us_ordering or metrics.no_order_competitor)
    ):
        return PricingDecision(
            action="建议涨价",
            label="涨价-市场无对手测试涨价",
            reason="长期高市占，且近阶段基本只有我们出单，可测试涨价。",
            triggered_rule="RAISE_NO_COMPETITOR_TEST",
        )

    if (
        allow_raise
        and not metrics.is_high_share_pulling_back
        and not metrics.is_loss
        and metrics.has_low_price_competitor
        and metrics.share_avg_1w is not None
        and metrics.share_avg_1w > 0.75
    ):
        return PricingDecision(
            action="建议涨价",
            label="涨价-有低价且不亏领涨对手",
            reason="虽然存在低价对手，但当前不亏且近一周市占维持高位，可尝试领涨。",
            triggered_rule="RAISE_WITH_LOW_PRICE_BUT_SAFE",
        )

    if (
        allow_raise
        and not metrics.is_high_share_pulling_back
        and not metrics.has_low_price_competitor
        and metrics.is_sales_stable
    ):
        return PricingDecision(
            action="建议涨价",
            label="涨价-缩小与对手价差",
            reason="当前无低价对手，且近期销量稳定，可尝试缩小与对手价差。",
            triggered_rule="RAISE_NARROW_GAP",
        )

    if (
        allow_drop
        and not metrics.price_position_protected
        and metrics.has_low_price_competitor
        and metrics.is_sales_down
        and metrics.is_share_down
    ):
        return PricingDecision(
            action="建议降价",
            label="降价-跟价降价",
            reason="存在低价对手，且近两周销量与市占都在下滑，建议跟价降价。",
            triggered_rule="DROP_MATCH_LOW_PRICE",
        )

    if (
        allow_drop
        and not metrics.price_position_protected
        and metrics.no_order_competitor
        and metrics.is_sales_bad
    ):
        return PricingDecision(
            action="建议降价",
            label="降价-测试降价",
            reason="市场无明显出单对手，但近期出单表现较弱，可尝试测试降价。",
            triggered_rule="DROP_TEST_NO_COMPETITOR",
        )

    if (
        allow_drop
        and not metrics.price_position_protected
        and metrics.has_high_price_competitor
        and metrics.is_share_low
    ):
        return PricingDecision(
            action="建议降价",
            label="降价-拉大与对手价差",
            reason="虽然当前价格已低于高价对手，但市占仍偏低，可尝试继续拉大价差。",
            triggered_rule="DROP_WIDEN_GAP",
        )

    if metrics.price_position_protected and (
        metrics.is_share_low
        or metrics.is_share_down
        or metrics.is_sales_bad
        or not metrics.has_reliable_sales_baseline
    ):
        return PricingDecision(
            action="观察",
            label="观察-价格已处低位",
            reason="当前价格已不高于近期出单价格带，继续降价的空间有限，建议先观察或排查非价格因素。",
            triggered_rule="HOLD_PRICE_POSITION_PROTECTED",
        )

    if metrics.is_high_share_pulling_back:
        return PricingDecision(
            action="观察",
            label="观察-高市占回落",
            reason="当前仍在高市占区间，但近两周出现明显回落，暂不建议继续涨价，先观察市场反应。",
            triggered_rule="HOLD_HIGH_SHARE_PULLBACK",
        )

    return PricingDecision(
        action="观察",
        label="观察",
        reason="当前未命中明确涨价或降价条件，建议继续观察。",
        triggered_rule="HOLD_OBSERVE",
    )
