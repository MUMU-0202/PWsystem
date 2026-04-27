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


@dataclass
class ScoreDimension:
    name: str
    raise_score: int
    drop_score: int
    hold_score: int
    risk_score: int
    summary: str


@dataclass
class PricingScoreResult:
    raw_raise_score: int
    raw_drop_score: int
    raise_score: int
    drop_score: int
    hold_score: int
    risk_score: int
    risk_level: str
    primary_direction: str
    summary: str
    dimensions: list[ScoreDimension]
    arbitration_notes: list[str]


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


def _safe_pct_gap(base: float | None, reference: float | None) -> float | None:
    if base is None or reference is None or base == 0:
        return None
    return (base - reference) / base


def _score_risk_level(score: int) -> str:
    if score >= 25:
        return "高"
    if score >= 10:
        return "中"
    return "低"


def _top10_relative_position(latest: PWSnapshot | None) -> str:
    if latest is None:
        return "unknown"
    if (
        latest.my_price is None
        or latest.top10_price_min is None
        or latest.top10_price_max is None
    ):
        return "unknown"
    band_width = latest.top10_price_max - latest.top10_price_min
    if band_width <= 0:
        return "unknown"

    relative = (latest.my_price - latest.top10_price_min) / band_width
    if relative <= 0:
        return "floor"
    if relative <= 0.2:
        return "near_floor"
    if relative <= 0.45:
        return "mid_low"
    if relative <= 0.75:
        return "mid_high"
    if relative <= 1:
        return "upper_band"
    return "above_band"


def _sales_signal_state(metrics: PricingMetrics) -> str:
    if not metrics.has_reliable_sales_baseline or metrics.sales_change_pct_2w is None:
        return "unknown"
    if metrics.sales_change_pct_2w <= -0.20:
        return "severe_down"
    if metrics.sales_change_pct_2w <= -0.15:
        return "clear_down"
    if metrics.sales_change_pct_2w < -0.10:
        return "weak_down"
    if abs(metrics.sales_change_pct_2w) <= 0.10:
        return "stable"
    if metrics.sales_change_pct_2w >= 0.15:
        return "strong_up"
    return "mild_up"


def _share_signal_state(metrics: PricingMetrics) -> str:
    if metrics.is_high_share_pulling_back:
        return "high_pulling_back"
    if not metrics.has_reliable_share_baseline or metrics.share_change_pct_2w is None:
        return "unknown"
    if metrics.is_high_share_long_term and abs(metrics.share_change_pct_2w) <= 0.10:
        return "high_stable"
    if metrics.share_change_pct_2w <= -0.30:
        return "severe_down"
    if metrics.share_change_pct_2w <= -0.15:
        return "clear_down"
    if metrics.share_change_pct_2w < -0.10:
        return "weak_down"
    if abs(metrics.share_change_pct_2w) <= 0.10:
        return "stable"
    if metrics.share_change_pct_2w >= 0.15:
        return "strong_up"
    return "mild_up"


def _combine_hold_score(dimensions: list[ScoreDimension]) -> int:
    hold_values = sorted((item.hold_score for item in dimensions if item.hold_score > 0), reverse=True)
    if not hold_values:
        return 0
    if len(hold_values) == 1:
        return hold_values[0]
    support_bonus = min(4, hold_values[1] // 4)
    return hold_values[0] + support_bonus


def _determine_primary_direction(raise_score: int, drop_score: int, hold_score: int, risk_score: int) -> str:
    top_direction_score = max(raise_score, drop_score)
    score_gap = abs(raise_score - drop_score)

    if risk_score >= 30:
        return "需要人工看"
    if top_direction_score < 12:
        return "不动"
    if score_gap < 8:
        return "不动" if hold_score >= 12 else "需要人工看"
    if hold_score >= top_direction_score - 4:
        return "不动"
    return "涨价" if raise_score > drop_score else "降价"


def _build_competition_dimension(metrics: PricingMetrics, latest: PWSnapshot | None) -> ScoreDimension:
    raise_score = 0
    drop_score = 0
    hold_score = 0
    risk_score = 0

    if latest is None or latest.my_price is None:
        return ScoreDimension(
            name="竞争维度",
            raise_score=0,
            drop_score=0,
            hold_score=0,
            risk_score=15,
            summary="缺少当前价格，竞争维度暂时无法形成可靠判断。",
        )

    gap_to_low_abs = None if latest.low_price is None else latest.my_price - latest.low_price
    gap_to_low_pct = _safe_pct_gap(latest.my_price, latest.low_price)
    best_gap_pct = _safe_pct_gap(latest.my_price, latest.best_price)

    if metrics.has_low_price_competitor and gap_to_low_abs is not None and gap_to_low_pct is not None:
        if gap_to_low_pct >= 0.08 or gap_to_low_abs >= 5:
            drop_score = 24
        elif gap_to_low_pct >= 0.05 or gap_to_low_abs >= 3:
            drop_score = 18
        elif gap_to_low_pct >= 0.02 or gap_to_low_abs >= 1:
            drop_score = 10
        else:
            hold_score = 8
    elif latest.best_price is not None and latest.best_price >= latest.my_price * 1.03:
        raise_score = 14
        hold_score = 6
    else:
        hold_score = 6

    if (
        latest.competitor_sales_7d is not None
        and latest.my_sales_7d is not None
        and latest.my_sales_7d > 0
    ):
        if latest.competitor_sales_7d > latest.my_sales_7d * 1.3 and metrics.has_low_price_competitor:
            drop_score = min(28, drop_score + 6)
        elif latest.competitor_sales_7d < latest.my_sales_7d * 0.8 and raise_score > 0:
            raise_score = min(18, raise_score + 4)

    if latest.low_group or latest.best_group:
        raise_score = int(round(raise_score * 1.2))
        drop_score = int(round(drop_score * 1.2))

    if (
        latest.competitor_sales_7d is not None
        and latest.competitor_sales_7d > 0
        and latest.low_price is None
        and latest.best_price is None
    ):
        risk_score += 25

    if metrics.has_low_price_competitor and gap_to_low_pct is not None:
        summary = f"存在低价对手，当前价格高于低价对手约 {gap_to_low_pct * 100:.2f}%。"
    elif best_gap_pct is not None and best_gap_pct <= -0.03:
        summary = "市场存在更高价仍有出单的参照，竞争维度偏支持涨价测试。"
    else:
        summary = "当前竞争价格信号整体偏中性。"

    return ScoreDimension(
        name="竞争维度",
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
        summary=summary,
    )


def _build_performance_dimension(metrics: PricingMetrics) -> ScoreDimension:
    raise_score = 0
    drop_score = 0
    hold_score = 0
    risk_score = 0

    sales_state = _sales_signal_state(metrics)
    share_state = _share_signal_state(metrics)

    severe_down = sales_state == "severe_down" or share_state == "severe_down"
    clear_down = (
        severe_down
        or (sales_state in {"clear_down", "weak_down"} and share_state in {"clear_down", "weak_down", "severe_down"})
        or (sales_state == "clear_down" and share_state == "stable")
        or (share_state == "clear_down" and sales_state == "stable")
    )

    if severe_down:
        drop_score = 20
    elif clear_down:
        drop_score = 14
    elif sales_state == "weak_down" or share_state == "weak_down":
        drop_score = 8
    elif share_state == "high_pulling_back":
        hold_score = 14
        risk_score += 6
    elif metrics.is_high_share_long_term and metrics.is_sales_stable:
        raise_score = 16
        hold_score = 8
    elif sales_state == "stable" and share_state in {"stable", "high_stable"}:
        hold_score = 10
    elif sales_state in {"strong_up", "mild_up"} and share_state in {"stable", "strong_up", "high_stable"}:
        raise_score = 10
        hold_score = 6
    else:
        hold_score = 6

    if not metrics.has_reliable_sales_baseline:
        risk_score += 12
    if not metrics.has_reliable_share_baseline:
        risk_score += 10
    if sales_state == "unknown" and share_state == "unknown":
        hold_score = max(hold_score, 6)

    if severe_down:
        summary = "近两周表现已进入明显转弱区间，表现维度偏支持降价。"
    elif clear_down:
        summary = "近两周销量或市占持续回落，表现维度偏支持降价。"
    elif share_state == "high_pulling_back":
        summary = "当前仍处高市占区间，但近两周出现回落，表现维度建议谨慎。"
    elif metrics.is_high_share_long_term and metrics.is_sales_stable:
        summary = "近两周销量稳定且市占维持高位，表现维度偏支持涨价测试。"
    elif sales_state == "stable" and share_state in {"stable", "high_stable"}:
        summary = "近期销量和市占整体稳定，表现维度偏中性到正向。"
    else:
        summary = "当前表现信号不强，需结合其他维度继续判断。"

    return ScoreDimension(
        name="表现维度",
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
        summary=summary,
    )


def _build_inventory_dimension(metrics: PricingMetrics, latest: PWSnapshot | None) -> ScoreDimension:
    raise_score = 0
    drop_score = 0
    hold_score = 0
    risk_score = 0

    if latest is None or latest.stock_week_us is None:
        return ScoreDimension(
            name="库存维度",
            raise_score=0,
            drop_score=0,
            hold_score=0,
            risk_score=12,
            summary="缺少美国库存周数据，库存维度暂时无法形成可靠判断。",
        )

    us_stock = latest.stock_week_us
    total_stock = latest.stock_week_total

    if us_stock < 2:
        raise_score = 24
        hold_score = 16
    elif us_stock < 3:
        raise_score = 16
        hold_score = 12
    elif us_stock >= 16:
        drop_score = 14
    elif us_stock >= 8:
        drop_score = 8
    else:
        hold_score = 6

    if total_stock is None:
        risk_score += 3
    elif us_stock < 3 and total_stock >= 3:
        raise_score = max(0, raise_score - 4)
        risk_score += 4
    elif us_stock < 3 and total_stock < 3:
        raise_score = min(28, raise_score + 4)

    if us_stock < 2:
        summary = "当前美国库存极紧，库存维度强烈不支持自动降价。"
    elif us_stock < 3:
        summary = "当前美国库存偏紧，库存维度不支持自动降价。"
    elif us_stock >= 16:
        summary = "当前库存非常充足，库存维度对降价路径更为开放。"
    elif us_stock >= 8:
        summary = "当前库存较充足，库存维度对降价路径略偏正向。"
    else:
        summary = "当前库存处于常规区间，库存维度不构成明显方向约束。"

    return ScoreDimension(
        name="库存维度",
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
        summary=summary,
    )


def _build_price_position_dimension(metrics: PricingMetrics, latest: PWSnapshot | None) -> ScoreDimension:
    raise_score = 0
    drop_score = 0
    hold_score = 0
    risk_score = 0

    if latest is None or latest.my_price is None:
        return ScoreDimension(
            name="价格位置维度",
            raise_score=0,
            drop_score=0,
            hold_score=0,
            risk_score=30,
            summary="缺少当前价格，价格位置维度无法判断。",
        )

    top10_position = _top10_relative_position(latest)
    if metrics.price_position_protected:
        hold_score = 18
    elif top10_position in {"upper_band", "above_band"}:
        drop_score = 14
    elif top10_position == "mid_high":
        drop_score = 6
    elif top10_position in {"floor", "near_floor"}:
        hold_score = 14
    elif top10_position in {"mid_low", "unknown"}:
        hold_score = 6

    if latest.top10_price_min is None or latest.top10_price_max is None:
        risk_score += 8
    elif latest.top10_price_max <= latest.top10_price_min:
        risk_score += 12

    if metrics.price_position_protected:
        summary = "当前价格已接近低价带底部，价格位置维度不支持继续降价。"
    elif top10_position in {"upper_band", "above_band"}:
        summary = "当前价格位于近期成交高位带，价格位置维度偏支持降价。"
    elif latest.best_price is not None and latest.best_price > latest.my_price:
        summary = "市场存在更高价成交参照，价格位置维度偏支持涨价测试。"
    else:
        summary = "当前价格位置相对中性，仍需结合表现和竞争维度判断。"

    return ScoreDimension(
        name="价格位置维度",
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
        summary=summary,
    )


def _build_risk_dimension(metrics: PricingMetrics, latest: PWSnapshot | None) -> ScoreDimension:
    risk_score = 0

    if latest is None:
        risk_score += 40
    else:
        if latest.my_price is None:
            risk_score += 30
        if latest.stock_week_us is None:
            risk_score += 8
        if latest.top10_price_min is None and latest.top10_price_max is None:
            risk_score += 8
        if (
            latest.competitor_sales_7d is not None
            and latest.competitor_sales_7d > 0
            and latest.low_price is None
            and latest.best_price is None
        ):
            risk_score += 25

    if metrics.is_loss and not metrics.is_restricted:
        risk_score += 18
    if not metrics.has_reliable_sales_baseline:
        risk_score += 12
    if not metrics.has_reliable_share_baseline:
        risk_score += 10
    if metrics.had_test_raise_no_competitor or metrics.had_test_drop_no_competitor:
        risk_score += 4

    if risk_score >= 25:
        summary = "当前数据完整度或业务风险较高，评分模型更适合作为参考而非自动决策。"
    elif risk_score >= 10:
        summary = "当前存在一定低基数或数据缺口，评分结果需要结合人工判断使用。"
    else:
        summary = "当前主要数据较完整，评分结果可作为辅助参考。"

    return ScoreDimension(
        name="风险维度",
        raise_score=0,
        drop_score=0,
        hold_score=0,
        risk_score=risk_score,
        summary=summary,
    )


def build_pricing_score_result(metrics: PricingMetrics, *, latest: PWSnapshot | None) -> PricingScoreResult:
    dimensions = [
        _build_competition_dimension(metrics, latest),
        _build_performance_dimension(metrics),
        _build_inventory_dimension(metrics, latest),
        _build_price_position_dimension(metrics, latest),
        _build_risk_dimension(metrics, latest),
    ]

    raw_raise_score = sum(item.raise_score for item in dimensions)
    raw_drop_score = sum(item.drop_score for item in dimensions)
    hold_score = _combine_hold_score(dimensions)
    risk_score = sum(item.risk_score for item in dimensions)

    raise_score = raw_raise_score
    drop_score = raw_drop_score
    arbitration_notes: list[str] = []

    # Arbitration layer:
    # Protective signals should dampen the opposite direction instead of
    # coexisting as another large hold score beside an unchanged drop score.
    if metrics.price_position_protected:
        before_drop = drop_score
        drop_score = max(0, drop_score - 16)
        if drop_score != before_drop:
            arbitration_notes.append("价格已处低位，仲裁层下调降价分。")
    if metrics.is_inventory_tight:
        before_drop = drop_score
        drop_score = max(0, drop_score - 20)
        if drop_score != before_drop:
            arbitration_notes.append("库存紧张，仲裁层进一步压制降价分。")
    if metrics.is_high_share_pulling_back:
        before_raise = raise_score
        raise_score = max(0, raise_score - 10)
        if raise_score != before_raise:
            arbitration_notes.append("高市占回落，仲裁层下调涨价分。")

    risk_level = _score_risk_level(risk_score)
    primary_direction = _determine_primary_direction(
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
    )

    if primary_direction == "需要人工看":
        ranked_dimensions = sorted(dimensions, key=lambda item: item.risk_score, reverse=True)
    elif primary_direction == "涨价":
        ranked_dimensions = sorted(dimensions, key=lambda item: item.raise_score, reverse=True)
    elif primary_direction == "降价":
        ranked_dimensions = sorted(dimensions, key=lambda item: item.drop_score, reverse=True)
    else:
        ranked_dimensions = sorted(dimensions, key=lambda item: item.hold_score, reverse=True)

    key_summaries = [item.summary for item in ranked_dimensions if item.summary][:2]
    if arbitration_notes:
        key_summaries.extend(arbitration_notes[:1])
    summary = "；".join(key_summaries) if key_summaries else "当前评分信号较弱，建议继续观察。"

    return PricingScoreResult(
        raw_raise_score=raw_raise_score,
        raw_drop_score=raw_drop_score,
        raise_score=raise_score,
        drop_score=drop_score,
        hold_score=hold_score,
        risk_score=risk_score,
        risk_level=risk_level,
        primary_direction=primary_direction,
        summary=summary,
        dimensions=dimensions,
        arbitration_notes=arbitration_notes,
    )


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
