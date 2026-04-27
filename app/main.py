from __future__ import annotations

import re
import sys
import html
from pathlib import Path
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.session import create_db_and_tables
from app.services.dashboard import (
    add_sku_tag,
    create_operation_tracking_entry,
    delete_sku_tag,
    get_dashboard_rows,
    get_filtered_overview,
    get_sku_detail,
    get_sku_tags,
)
from app.ui.theme import inject_case_file_theme
from app.ui.workbench import (
    build_case_view_sections,
    build_empty_state_copy,
    build_queue_items,
    build_tracking_card_summary,
)


st.set_page_config(page_title="PW 调价工作台", layout="wide")
inject_case_file_theme()
create_db_and_tables()

DEFAULT_FILTERS = {
    "filter_rule": [],
    "filter_market": [],
    "filter_inventory": [],
    "filter_action": [],
    "filter_label": [],
    "filter_owner": [],
    "filter_keyword": "",
    "filter_only_issue": False,
    "detail_range": "近两周",
    "detail_mode": "单SKU详情",
}


def display_int(value: float | int | None) -> str:
    if value is None:
        return "-"
    return str(int(round(value)))


def build_price_chart(history_rows: list[dict], uirevision_key: str) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["当前价格"] for row in history_rows],
            mode="lines+markers",
            name="我方价格",
            line={"color": "#0f766e", "width": 3},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["出单最低价"] for row in history_rows],
            mode="lines+markers",
            name="出单最低价对手",
            line={"color": "#dc2626", "width": 2},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["出单最好价"] for row in history_rows],
            mode="lines+markers",
            name="出单最好对手",
            line={"color": "#2563eb", "width": 2},
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="价格趋势",
        legend={"orientation": "h", "y": 1.1},
        uirevision=uirevision_key,
    )
    return fig


def build_sales_chart(history_rows: list[dict], uirevision_key: str) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(
        go.Bar(
            x=dates,
            y=[row["自店销量7d"] for row in history_rows],
            name="自店销量7d",
            marker_color="#0f766e",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["出单最低销量"] for row in history_rows],
            mode="lines+markers",
            name="出单最低销量",
            line={"color": "#dc2626", "width": 2},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["出单最好销量"] for row in history_rows],
            mode="lines+markers",
            name="出单最好销量",
            line={"color": "#2563eb", "width": 2},
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="销量趋势",
        legend={"orientation": "h", "y": 1.1},
        yaxis={"title": "销量", "rangemode": "tozero"},
        uirevision=uirevision_key,
    )
    return fig


def build_share_chart(
    history_rows: list[dict],
    uirevision_key: str,
    weighted_share_4m: float | None = None,
    weighted_share_month_count: int | None = None,
) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    shares = [None if row["市占比7d"] is None else row["市占比7d"] * 100 for row in history_rows]
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=shares,
            mode="lines+markers",
            name="自店市占比7d",
            line={"color": "#7c3aed", "width": 3},
        )
    )
    if weighted_share_4m is not None and dates:
        month_count = weighted_share_month_count or 0
        reference_name = f"近{month_count}月加权市占" if month_count else "近四月加权市占"
        fig.add_trace(
            go.Scatter(
                x=dates,
                y=[weighted_share_4m * 100 for _ in dates],
                mode="lines",
                name=reference_name,
                line={"color": "#0f172a", "width": 2, "dash": "dot"},
                hovertemplate=f"{reference_name}: {weighted_share_4m * 100:.2f}%<extra></extra>",
            )
        )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="市占趋势",
        legend={"orientation": "h", "y": 1.1},
        yaxis={
            "title": "市占比(%)",
            "range": [0, 100],
            "showgrid": True,
            "gridcolor": "rgba(148,163,184,0.25)",
        },
        uirevision=uirevision_key,
    )
    return fig


def render_recommendation_card(recommendation: dict) -> None:
    st.markdown("**调价建议卡片**")
    cols = st.columns([1.2, 1, 1.2])
    cols[0].metric("建议动作", recommendation["action"])
    cols[1].metric("建议标签", recommendation["label"])
    suggested_price = recommendation["suggested_price"]
    cols[2].metric("建议价格", "-" if suggested_price is None else f"{suggested_price:.2f}")
    st.info(recommendation["reason"])


def render_score_result(score_result: dict) -> None:
    st.markdown("**评分模型（试运行）**")
    st.caption("这部分目前只作为并行观察结果，不替代当前正式建议动作。")

    raw_cols = st.columns([1, 1, 1.5])
    raw_cols[0].metric("原始涨价分", score_result["raw_raise_score"])
    raw_cols[1].metric("原始降价分", score_result["raw_drop_score"])
    raw_cols[2].metric("风险等级", score_result["risk_level"])

    final_cols = st.columns([1, 1, 1, 1.4])
    final_cols[0].metric("仲裁后涨价分", score_result["raise_score"])
    final_cols[1].metric("仲裁后降价分", score_result["drop_score"])
    final_cols[2].metric("不动保护分", score_result["hold_score"])
    final_cols[3].metric("试运行判断", score_result["primary_direction"])

    st.caption(score_result["summary"])

    arbitration_notes = score_result.get("arbitration_notes", [])
    if arbitration_notes:
        st.markdown("**仲裁说明**")
        for note in arbitration_notes:
            st.write(f"- {note}")

    dimension_rows = score_result.get("dimensions", [])
    if dimension_rows:
        st.markdown("**维度明细**")
        st.dataframe(
            pd.DataFrame(dimension_rows),
            width="stretch",
            hide_index=True,
        )


def format_competitor_summary(name: str | None, item_id: str | None, price: float | None, sales: float | int | None) -> str | None:
    if not any([name, item_id, price is not None, sales is not None]):
        return None
    display_name = name or "-"
    display_item_id = item_id or "-"
    display_price = "-" if price is None else f"{price:.2f}"
    display_sales = display_int(sales)
    return f"{display_name}-{display_item_id}-{display_price}-{display_sales}"


def ebay_item_url(item_id: str | None) -> str | None:
    if not item_id:
        return None
    return f"https://www.ebay.com/itm/XXX/{item_id}"


def render_competitor_info(label: str, value: str | None, item_id: str | None) -> None:
    st.markdown(f"**{label}**")
    if not value:
        st.write(build_empty_state_copy("competitors"))
        return

    link = ebay_item_url(item_id)
    text_col, action_col = st.columns([8, 1])
    with text_col:
        st.code(value, language=None)

    with action_col:
        if link:
            st.link_button("跳转", link, use_container_width=True)


def parse_search_terms(raw_text: str) -> list[str]:
    tokens = [part.strip() for part in re.split(r"[\n,，;；]+", raw_text) if part.strip()]
    unique_terms: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        normalized = token.lower()
        if normalized not in seen:
            seen.add(normalized)
            unique_terms.append(token)
    return unique_terms


def recommendation_label_sort_key(label: str) -> tuple[int, str]:
    ordered_prefixes = [
        "涨价-",
        "降价-",
        "亏本人工判别",
        "人工",
        "观察-",
        "观察",
        "未发现直接对手",
    ]
    for index, prefix in enumerate(ordered_prefixes):
        if label.startswith(prefix):
            return (index, label)
    return (len(ordered_prefixes), label)


def recommendation_label_style(label: object) -> str:
    if label is None or pd.isna(label):
        return ""

    text = str(label)
    style_map = [
        ("涨价-", "background-color: #dcfce7; color: #166534; font-weight: 600;"),
        ("降价-", "background-color: #fee2e2; color: #991b1b; font-weight: 600;"),
        ("亏本人工判别", "background-color: #ffedd5; color: #9a3412; font-weight: 600;"),
        ("人工", "background-color: #ffedd5; color: #9a3412; font-weight: 600;"),
        ("观察-价格已处低位", "background-color: #e0f2fe; color: #075985; font-weight: 600;"),
        ("观察-高市占回落", "background-color: #ede9fe; color: #5b21b6; font-weight: 600;"),
        ("观察-", "background-color: #f1f5f9; color: #334155; font-weight: 600;"),
        ("观察", "background-color: #f8fafc; color: #475569;"),
        ("未发现直接对手", "background-color: #f8fafc; color: #64748b;"),
    ]
    for prefix, style in style_map:
        if text.startswith(prefix):
            return style
    return ""


def build_overview_price_chart(history_rows: list[dict], uirevision_key: str) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["平均价格"] for row in history_rows],
            mode="lines+markers",
            name="平均价格",
            line={"color": "#0f766e", "width": 3},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["中位价格"] for row in history_rows],
            mode="lines+markers",
            name="中位价格",
            line={"color": "#2563eb", "width": 3, "dash": "dash"},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["出单最好均价"] for row in history_rows],
            mode="lines+markers",
            name="出单最好均价",
            line={"color": "#dc2626", "width": 2},
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="筛选结果价格总览",
        legend={"orientation": "h", "y": 1.1},
        uirevision=uirevision_key,
    )
    return fig


def build_overview_sales_chart(history_rows: list[dict], uirevision_key: str) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(
        go.Bar(
            x=dates,
            y=[row["我方总销量7d"] for row in history_rows],
            name="我方总销量7d",
            marker_color="#0f766e",
        )
    )
    fig.add_trace(
        go.Bar(
            x=dates,
            y=[row["对手总销量7d"] for row in history_rows],
            name="对手总销量7d",
            marker_color="#f59e0b",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[None if row["整体市占比"] is None else row["整体市占比"] * 100 for row in history_rows],
            mode="lines+markers",
            name="整体市占比",
            line={"color": "#7c3aed", "width": 3},
            yaxis="y2",
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="筛选结果销量与市占总览",
        legend={"orientation": "h", "y": 1.1},
        barmode="group",
        yaxis={
            "title": "销量总和",
            "rangemode": "tozero",
            "showgrid": True,
            "gridcolor": "rgba(148,163,184,0.25)",
        },
        yaxis2={
            "title": "整体市占比(%)",
            "overlaying": "y",
            "side": "right",
            "tickmode": "sync",
            "showgrid": False,
        },
        uirevision=uirevision_key,
    )
    return fig


all_rows = get_dashboard_rows(limit=5000)

with st.sidebar:
    st.subheader("筛选")
    rule_options = sorted({row["规则状态"] for row in all_rows})
    market_options = sorted({row["市场状态"] for row in all_rows})
    inventory_options = sorted({row["库存状态"] for row in all_rows})
    action_options = sorted({row["建议动作"] for row in all_rows})
    label_options = sorted(
        {row["建议标签"] for row in all_rows if row["建议标签"]},
        key=recommendation_label_sort_key,
    )
    owners = sorted({row["负责人"] for row in all_rows if row["负责人"]})
    for key, value in DEFAULT_FILTERS.items():
        st.session_state.setdefault(key, value)

    if st.button("清空筛选", use_container_width=True):
        for key, value in DEFAULT_FILTERS.items():
            st.session_state[key] = value
        st.rerun()

    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        selected_rule = st.multiselect("规则状态", rule_options, key="filter_rule")
        selected_inventory = st.multiselect("库存状态", inventory_options, key="filter_inventory")
        selected_label = st.multiselect("建议标签", label_options, key="filter_label")
        selected_owner = st.multiselect("负责人", owners, key="filter_owner")
    with filter_col2:
        selected_market = st.multiselect("市场状态", market_options, key="filter_market")
        selected_action = st.multiselect("建议动作", action_options, key="filter_action")
    keyword = st.text_area(
        "搜索 SKU / 中文名称",
        key="filter_keyword",
        height=90,
        placeholder="支持单关键词搜索，也支持批量粘贴 SKU。\n可使用换行、逗号、分号分隔。",
    )
    only_issue = st.checkbox("只看有问题标签", key="filter_only_issue")


def row_matches(row: dict) -> bool:
    if selected_rule and row["规则状态"] not in selected_rule:
        return False
    if selected_market and row["市场状态"] not in selected_market:
        return False
    if selected_inventory and row["库存状态"] not in selected_inventory:
        return False
    if selected_action and row["建议动作"] not in selected_action:
        return False
    if selected_label and row["建议标签"] not in selected_label:
        return False
    if selected_owner and row["负责人"] not in selected_owner:
        return False
    if keyword.strip():
        terms = parse_search_terms(keyword.strip())
        if len(terms) <= 1:
            text = terms[0].lower() if terms else keyword.strip().lower()
            if text not in str(row["SKU"]).lower() and text not in str(row["中文名称"]).lower():
                return False
        else:
            normalized_terms = {term.lower() for term in terms}
            if str(row["SKU"]).lower() not in normalized_terms:
                return False
    if only_issue and not row["问题标签"]:
        return False
    return True


rows = [row for row in all_rows if row_matches(row)]
header_left, header_right = st.columns([5, 1.4])
with header_left:
    st.title("PW 调价工作台")
    st.caption("首页聚焦规则状态、市场状态、库存状态，以及出单最低价和出单最好两类关键对手。")
with header_right:
    st.metric("当前筛选SKU数", len(rows))

detail_options = [
    {
        "detail_key": row["_detail_key"],
        "label": f"{row['SKU']} | {row['销售编号'] or '-'}",
        "sales_code": row["_detail_sales_code"],
        "scope_sku": row["_scope_sku"],
    }
    for row in rows
]
detail_option_map = {option["detail_key"]: option for option in detail_options}
detail_option_keys = [option["detail_key"] for option in detail_options]

if "selected_detail_key" not in st.session_state or st.session_state["selected_detail_key"] not in detail_option_keys:
    st.session_state["selected_detail_key"] = detail_option_keys[0] if detail_option_keys else None

queue_items = build_queue_items(
    [
        {
            "detail_key": row["_detail_key"],
            "title": row["SKU"],
            "meta": f"销售编码 {row['销售编号'] or '-'}",
            "action": row["建议动作"],
            "status": row["规则状态"],
            "signal": row["问题标签"] or f"{row['建议标签'] or '-'} / {row['市场状态']}",
        }
        for row in rows
    ],
    selected_key=st.session_state.get("selected_detail_key"),
)

queue_col, case_col = st.columns([1.15, 2.1], gap="large")

with queue_col:
    st.subheader("待处理队列")
    st.caption(f"当前筛选结果共 {len(queue_items)} 个 SKU")
    if not queue_items:
        st.info("当前筛选条件下没有待处理 SKU。")
    else:
        for item in queue_items:
            with st.container(border=True):
                title_col, status_col = st.columns([4.5, 1.2])
                with title_col:
                    st.markdown(f"**{item['title'] or '-'}**")
                    st.caption(item["meta"] or "-")
                with status_col:
                    if item["selected"]:
                        st.caption("当前")
                st.caption(f"建议动作：{item['action'] or '-'}")
                st.caption(f"规则状态：{item['status'] or '-'}")
                st.caption(f"信号：{item['signal'] or '-'}")
                if st.button("查看详情", key=f"queue-detail-{item['detail_key']}", use_container_width=True):
                    st.session_state["selected_detail_key"] = item["detail_key"]
                    st.session_state["detail_mode"] = "单SKU详情"
                    st.rerun()

with case_col:
    st.subheader("SKU 详情")
    if not detail_option_keys:
        st.info("当前筛选条件下没有可查看的 SKU。")
    else:
        with st.sidebar:
            st.markdown("---")
            st.subheader("详情定位")
            detail_mode = st.radio(
                "详情视图",
                ["单SKU详情", "筛选结果总览"],
                key="detail_mode",
            )
            if detail_mode == "单SKU详情":
                selected_detail_key = st.selectbox(
                    "选择一个 SKU 查看详情",
                    detail_option_keys,
                    key="selected_detail_key",
                    format_func=lambda key: detail_option_map[key]["label"],
                )
            else:
                st.text_input("当前筛选SKU范围", value=f"{len(detail_option_keys)} 个 SKU", disabled=True)
                selected_detail_key = st.session_state["selected_detail_key"]
            range_label = st.selectbox("趋势范围", ["近一周", "近两周", "近四周"], key="detail_range")

        history_limit = {"近一周": 7, "近两周": 14, "近四周": 28}[range_label]
        if detail_mode == "筛选结果总览":
            overview = get_filtered_overview(
                [
                    {"sales_code": option["sales_code"], "scope_sku": option["scope_sku"]}
                    for option in detail_options
                ],
                history_limit=history_limit,
            )
            if overview is None:
                st.warning("当前筛选结果暂无可汇总的数据。")
            else:
                summary = overview["summary"]
                history_rows = overview["history_rows"]

                summary1, summary2, summary3 = st.columns(3)
                summary1.metric("筛选结果SKU数", summary["sku_count"])
                summary2.metric("当前平均价格", "-" if summary["avg_price"] is None else f"{summary['avg_price']:.2f}")
                summary3.metric("当前中位价格", "-" if summary["median_price"] is None else f"{summary['median_price']:.2f}")

                summary4, summary5, summary6, summary7 = st.columns(4)
                summary4.metric("我方总销量7d", summary["total_my_sales"])
                summary5.metric("对手总销量7d", summary["total_competitor_sales"])
                summary6.metric(
                    "整体市占比",
                    "-" if summary["overall_share"] is None else f"{summary['overall_share'] * 100:.2f}%",
                )
                summary7.metric("亏本SKU数", summary["loss_count"])

                st.markdown("**筛选结果整体判断**")
                overview_lines = [
                    f"当前筛选结果共覆盖 {summary['sku_count']} 个 SKU。",
                    f"当前价格水平以平均价 {summary['avg_price']:.2f}、中位价 {summary['median_price']:.2f} 为主。"
                    if summary["avg_price"] is not None and summary["median_price"] is not None
                    else "当前价格数据不足，无法形成平均价和中位价判断。",
                    f"近7日我方总销量为 {summary['total_my_sales']}，对手总销量为 {summary['total_competitor_sales']}。",
                    f"按 我们总销量 / (我们总销量 + 对手总销量) 计算，整体市占为 {summary['overall_share'] * 100:.2f}%。"
                    if summary["overall_share"] is not None
                    else "当前无法计算整体市占比。",
                    f"当前筛选结果中有 {summary['loss_count']} 个亏本 SKU、{summary['inventory_tight_count']} 个库存紧张 SKU。",
                ]
                for line in overview_lines:
                    st.write(f"- {line}")

                if history_rows:
                    chart1, chart2 = st.columns(2)
                    with chart1:
                        st.plotly_chart(
                            build_overview_price_chart(history_rows, uirevision_key="filtered-overview-price"),
                            width="stretch",
                        )
                    with chart2:
                        st.plotly_chart(
                            build_overview_sales_chart(history_rows, uirevision_key="filtered-overview-sales"),
                            width="stretch",
                        )
                else:
                    st.info("当前筛选结果暂无足够的历史趋势数据。")
        else:
            selected_option = detail_option_map[selected_detail_key]
            detail = get_sku_detail(
                sales_code=selected_option["sales_code"],
                sku=selected_option["scope_sku"],
                history_limit=history_limit,
            )
            if detail is None:
                st.warning("没有找到该 SKU 的详情数据。")
                st.stop()
            else:
                scope = detail["scope"]
                latest = detail["latest"]
                history_rows = detail["history_rows"]
                recommendation = detail["recommendation"]
                score_result = detail["score_result"]
                weighted_share_4m = detail["weighted_share_4m"]
                weighted_share_month_count = detail["weighted_share_month_count"]
                trend_summary = detail["trend_summary"]
                operation_tracking_records = detail["operation_tracking_records"]
                operation_tracking_link_rows = detail["operation_tracking_link_rows"]
                display_sku = detail["display_sku"]

            existing_tags = get_sku_tags(scope.sku)
            case_sections = build_case_view_sections(
                detail_mode=detail_mode,
                has_history=bool(operation_tracking_records),
                has_charts=bool(history_rows),
            )

            for section in case_sections:
                with st.container(border=True):
                    st.markdown(f"**{section['title']}**")

                    if section["key"] == "summary":
                        info1, info2, info3, info4 = st.columns(4)
                        info1.metric("规则状态", detail["rule_status"])
                        info2.metric("市场状态", detail["market_status"])
                        info3.metric("库存状态", detail["inventory_status"])
                        info4.metric(
                            "中文名称",
                            latest.product_name if latest is not None and latest.product_name else (scope.product_name or "-"),
                        )

                        base1, base2 = st.columns(2)
                        base1.metric("当前SKU价格", "-" if latest is None or latest.my_price is None else f"{latest.my_price:.2f}")
                        base2.metric("当前是否亏本", "-" if latest is None or latest.is_loss is None else ("是" if latest.is_loss else "否"))

                        st.caption(f"当前SKU：{display_sku}")

                        tag_display_col, tag_action_col = st.columns([6, 1.2])
                        with tag_display_col:
                            tag_text = "  |  ".join(tag.tag_name for tag in existing_tags) if existing_tags else "暂无自定义标签"
                            st.caption(f"标签：{tag_text}")
                        with tag_action_col:
                            with st.popover("标签", use_container_width=True):
                                new_tag_name = st.text_input(
                                    "新增标签",
                                    key=f"new-tag-{selected_detail_key}",
                                    placeholder="输入标签名称",
                                )
                                if st.button("添加", key=f"add-tag-{selected_detail_key}", width="stretch"):
                                    if new_tag_name.strip():
                                        add_sku_tag(scope.sku, new_tag_name)
                                        st.rerun()
                                    else:
                                        st.warning("请输入标签名称。")

                                if existing_tags:
                                    st.markdown("**删除标签**")
                                    for tag in existing_tags:
                                        delete_col1, delete_col2 = st.columns([4, 1])
                                        with delete_col1:
                                            st.caption(tag.tag_name)
                                        with delete_col2:
                                            if st.button("删", key=f"delete-tag-{tag.id}", width="stretch"):
                                                delete_sku_tag(tag.id)
                                                st.rerun()

                    elif section["key"] == "judgment":
                        render_recommendation_card(recommendation)
                        render_score_result(score_result)

                        st.markdown("**趋势判读摘要**")
                        for line in trend_summary:
                            st.write(f"- {line}")

                    elif section["key"] == "evidence":
                        left, right = st.columns(2)
                        with left:
                            render_competitor_info(
                                "出单最低价对手",
                                None
                                if latest is None
                                else format_competitor_summary(
                                    latest.low_name,
                                    latest.low_item_id,
                                    latest.low_price,
                                    latest.low_sales,
                                ),
                                None if latest is None else latest.low_item_id,
                            )

                        with right:
                            render_competitor_info(
                                "出单最好对手",
                                None
                                if latest is None
                                else format_competitor_summary(
                                    latest.best_name,
                                    latest.best_item_id,
                                    latest.best_price,
                                    latest.best_sales,
                                ),
                                None if latest is None else latest.best_item_id,
                            )

                        if history_rows:
                            chart1, chart2 = st.columns(2)
                            with chart1:
                                st.plotly_chart(
                                    build_price_chart(history_rows, uirevision_key=f"{selected_detail_key}-price"),
                                    width="stretch",
                                )
                            with chart2:
                                st.plotly_chart(
                                    build_sales_chart(history_rows, uirevision_key=f"{selected_detail_key}-sales"),
                                    width="stretch",
                                )
                            st.plotly_chart(
                                build_share_chart(
                                    history_rows,
                                    uirevision_key=f"{selected_detail_key}-share",
                                    weighted_share_4m=weighted_share_4m,
                                    weighted_share_month_count=weighted_share_month_count,
                                ),
                                width="stretch",
                            )
                        else:
                            st.info("当前 SKU 暂无足够的历史趋势数据。")

                    elif section["key"] == "action":
                        action_left, action_right = st.columns(2, gap="medium")

                        with action_left:
                            st.markdown("**新增运营跟踪记录**")
                            st.caption("填写核心判断字段；链接执行字段按 item id 分行填写。")
                            with st.container(border=True):
                                with st.form(f"operation-tracking-form-{selected_detail_key}", clear_on_submit=True):
                                    submitted_default = date.today()
                                    completed_default = date.today()
                                    default_analyst = scope.owner or ""
                                    default_issue_category = (
                                        latest.issue_tag
                                        if latest is not None and latest.issue_tag
                                        else "日常运营"
                                    )

                                    field_operator_group = "A组"
                                    core_col1, core_col2 = st.columns(2)
                                    with core_col1:
                                        field_sales_code = st.text_input(
                                            "销售编码",
                                            value=scope.sales_code or "",
                                            key=f"track-sales-code-{selected_detail_key}",
                                        )
                                        field_active_sku = st.text_input(
                                            "在售SKU-匹配",
                                            value=display_sku or scope.sku or "",
                                            key=f"track-active-sku-{selected_detail_key}",
                                        )
                                        field_analyst = st.text_input(
                                            "分析人-统一安排",
                                            value=default_analyst,
                                            key=f"track-analyst-{selected_detail_key}",
                                        )
                                        field_submitted_date = st.date_input(
                                            "提交问题日期",
                                            value=submitted_default,
                                            key=f"track-submitted-date-{selected_detail_key}",
                                        )
                                    with core_col2:
                                        field_completed_date = st.date_input(
                                            "完成分析日期",
                                            value=completed_default,
                                            key=f"track-completed-date-{selected_detail_key}",
                                        )
                                        field_issue_category = st.text_input(
                                            "问题分类-匹配数据中心",
                                            value=default_issue_category,
                                            key=f"track-issue-category-{selected_detail_key}",
                                        )
                                        field_tag1 = st.text_input("产品问题标签1", key=f"track-tag1-{selected_detail_key}")
                                    field_sku_analysis = st.text_area(
                                        "SKU具体分析",
                                        key=f"track-sku-analysis-{selected_detail_key}",
                                        height=90,
                                        placeholder="填写本次 SKU 层面的判断、原因和建议。",
                                    )

                                    with st.expander("基础补充字段", expanded=False):
                                        base_col1, base_col2 = st.columns(2)
                                        with base_col1:
                                            field_original_sku = st.text_input(
                                                "原始SKU",
                                                value=scope.sku or "",
                                                key=f"track-original-sku-{selected_detail_key}",
                                            )
                                            field_tag2 = st.text_input("产品问题标签2", key=f"track-tag2-{selected_detail_key}")
                                            field_next_followup = st.text_input(
                                                "分析中心下次关注日期",
                                                key=f"track-next-followup-{selected_detail_key}",
                                            )
                                        with base_col2:
                                            field_tag3 = st.text_input("产品问题标签3", key=f"track-tag3-{selected_detail_key}")
                                            field_research_followup = st.text_input(
                                                "调研中心下次关注日期",
                                                key=f"track-research-followup-{selected_detail_key}",
                                            )
                                            field_special_note = st.text_area(
                                                "产品特殊备注",
                                                key=f"track-special-note-{selected_detail_key}",
                                                height=80,
                                            )

                                    st.markdown("**链接 / 执行字段**")
                                    st.caption("item id 来自 1-运营跟踪表导入的当前链接数据。")
                                    if not operation_tracking_link_rows:
                                        st.info(build_empty_state_copy("item_id_rows"))
                                    default_link_rows = operation_tracking_link_rows or [
                                        {
                                            "itemid-匹配": "",
                                            "账号-匹配": "",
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
                                    ]
                                    link_editor_df = pd.DataFrame(default_link_rows)
                                    edited_link_rows = st.data_editor(
                                        link_editor_df,
                                        width="stretch",
                                        height=260,
                                        hide_index=True,
                                        num_rows="dynamic",
                                        key=f"track-link-editor-{selected_detail_key}",
                                    )

                                    tracking_submitted = st.form_submit_button("保存运营跟踪记录", width="stretch")
                                    if tracking_submitted:
                                        try:
                                            create_operation_tracking_entry(
                                                **{
                                                    "运营组": field_operator_group,
                                                    "销售编码": field_sales_code,
                                                    "原始SKU": field_original_sku,
                                                    "在售SKU-匹配": field_active_sku,
                                                    "分析人-统一安排": field_analyst,
                                                    "提交问题日期": field_submitted_date,
                                                    "完成分析日期": field_completed_date,
                                                    "问题分类-匹配数据中心": field_issue_category,
                                                    "产品问题标签1": field_tag1,
                                                    "产品问题标签2": field_tag2,
                                                    "产品问题标签3": field_tag3,
                                                    "SKU具体分析": field_sku_analysis,
                                                    "产品特殊备注": field_special_note,
                                                    "分析中心下次关注日期": field_next_followup,
                                                    "调研中心下次关注日期": field_research_followup,
                                                    "link_rows": edited_link_rows.fillna("").to_dict("records"),
                                                }
                                            )
                                        except ValueError as exc:
                                            st.warning(str(exc))
                                        else:
                                            st.success("运营跟踪记录已保存。")
                                            st.rerun()

                        with action_right:
                            st.markdown("**历史运营跟踪记录**")
                            if operation_tracking_records:
                                for record in operation_tracking_records:
                                    with st.container(border=True):
                                        summary_data = build_tracking_card_summary(
                                            {
                                                "sku_analysis": record["SKU具体分析原字段"],
                                                "link_analysis_summary": record["链接具体分析汇总"],
                                                "issue_tags": [
                                                    tag.strip()
                                                    for tag in str(record["产品问题标签1"] or "").split("/")
                                                    if tag.strip()
                                                ],
                                            }
                                        )
                                        display_tags = summary_data["tags"] or ["无标签"]
                                        tag_html = "".join(
                                            (
                                                '<span style="display:inline-block; padding:2px 7px; '
                                                "border-radius:999px; background:#e0f2fe; color:#075985; "
                                                'font-size:11px; font-weight:600; margin:0 4px 4px 0;">'
                                                f"{html.escape(tag)}</span>"
                                            )
                                            for tag in display_tags
                                        )
                                        card_date = html.escape(str(record["提交问题日期"] or "-"))
                                        card_analyst = html.escape(str(record["分析人"] or "-"))
                                        card_category = html.escape(str(record["问题分类"] or "-"))
                                        card_analysis = html.escape(str(summary_data["summary"] or "-"))
                                        card_link_count = html.escape(str(record["涉及链接数"]))
                                        st.markdown(
                                            f"""
                                            <div style="padding: 0 0 4px;">
                                                <div style="display:flex; gap:5px; flex-wrap:wrap; align-items:center; margin-bottom:6px;">
                                                    <span style="font-size:11px; color:#64748b;">日期</span>
                                                    <strong style="font-size:13px; color:#0f172a;">{card_date}</strong>
                                                    <span style="color:#cbd5e1;">|</span>
                                                    <span style="font-size:11px; color:#64748b;">分析人</span>
                                                    <strong style="font-size:13px; color:#0f172a;">{card_analyst}</strong>
                                                </div>
                                                <div style="font-size:11px; color:#64748b; margin-bottom:6px;">
                                                    问题分类 <strong style="font-size:13px; color:#0f172a;">{card_category}</strong>
                                                </div>
                                                <div style="margin-bottom:6px;">
                                                    {tag_html}
                                                    <span style="
                                                        display:inline-block;
                                                        padding:2px 7px;
                                                        border-radius:999px;
                                                        background:#f1f5f9;
                                                        color:#475569;
                                                        font-size:11px;
                                                    ">{card_link_count} 条链接</span>
                                                </div>
                                                <div style="font-size:11px; color:#64748b; margin-bottom:3px;">跟踪摘要</div>
                                                <div style="font-size:12px; line-height:1.45; color:#1e293b; white-space:pre-wrap;">
                                                    {card_analysis}
                                                </div>
                                            </div>
                                            """,
                                            unsafe_allow_html=True,
                                        )
                                        if record["SKU具体分析原字段"] and record["链接具体分析汇总"]:
                                            st.caption("同时存在 SKU 分析与链接分析。")
                                        elif not record["SKU具体分析原字段"] and record["链接具体分析汇总"]:
                                            st.caption("摘要使用链接具体分析补充。")

                                        extra_rows = [
                                            {
                                                "产品特殊备注": record["产品特殊备注"],
                                                "分析中心下次关注日期": record["分析中心下次关注日期"],
                                                "调研中心下次关注日期": record["调研中心下次关注日期"],
                                                "来源文件": record["source_file"],
                                                "来源Sheet": record["source_sheet"],
                                            }
                                        ]
                                        with st.expander("补充信息", expanded=False):
                                            st.dataframe(pd.DataFrame(extra_rows), width="stretch", hide_index=True)

                                        with st.expander("链接 / 执行中心明细", expanded=False):
                                            link_rows = record["link_rows"]
                                            if link_rows:
                                                st.dataframe(pd.DataFrame(link_rows), width="stretch", hide_index=True)
                                            else:
                                                st.info(build_empty_state_copy("item_id_rows"))

                                        with st.expander("原始 A-AI 行数据", expanded=False):
                                            raw_rows = record["raw_rows"]
                                            if raw_rows:
                                                st.dataframe(pd.DataFrame(raw_rows), width="stretch", hide_index=True)
                                            else:
                                                st.info("该记录暂无原始行数据。")
                            else:
                                st.info(build_empty_state_copy("tracking_history"))
