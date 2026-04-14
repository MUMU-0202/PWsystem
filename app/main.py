from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.session import create_db_and_tables
from app.services.dashboard import (
    add_sku_tag,
    create_operation_log,
    delete_sku_tag,
    get_dashboard_rows,
    get_filtered_overview,
    get_operation_logs,
    get_sku_detail,
    get_sku_tags,
)


st.set_page_config(page_title="PW 调价工作台", layout="wide")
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


def build_share_chart(history_rows: list[dict], uirevision_key: str) -> go.Figure:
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
            fill="tozeroy",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[row["库存周数(美国)"] for row in history_rows],
            mode="lines+markers",
            name="库存周数(美国)",
            line={"color": "#f59e0b", "width": 2, "dash": "dash"},
            yaxis="y2",
        )
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="市占与库存趋势",
        legend={"orientation": "h", "y": 1.1},
        yaxis={"title": "市占比(%)", "showgrid": True, "gridcolor": "rgba(148,163,184,0.25)"},
        yaxis2={
            "title": "库存周数",
            "overlaying": "y",
            "side": "right",
            "tickmode": "sync",
            "showgrid": False,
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
        st.write("暂无直接竞品数据")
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
rows_df = pd.DataFrame(
    [
        {
            key: value
            for key, value in row.items()
            if not key.startswith("_")
            and key
            not in {
                "近七天我方价格趋势",
                "近七天我方销量趋势",
                "近七天对手销量趋势",
                "近七天出单最好价趋势",
            }
        }
        for row in rows
    ]
)
rows_display = rows_df.style
if "建议标签" in rows_df.columns:
    rows_display = rows_display.map(recommendation_label_style, subset=["建议标签"])

header_left, header_right = st.columns([5, 1.4])
with header_left:
    st.title("PW 调价工作台")
    st.caption("首页聚焦规则状态、市场状态、库存状态，以及出单最低价和出单最好两类关键对手。")
with header_right:
    st.metric("当前筛选SKU数", len(rows))

st.subheader("建议列表")
st.dataframe(
    rows_display,
    width="stretch",
    hide_index=True,
)

st.subheader("SKU 详情")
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

if not detail_option_keys:
    st.info("当前筛选条件下没有可查看的 SKU。")
else:
    if "selected_detail_key" not in st.session_state or st.session_state["selected_detail_key"] not in detail_option_keys:
        st.session_state["selected_detail_key"] = detail_option_keys[0]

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
        else:
            scope = detail["scope"]
            latest = detail["latest"]
            history_rows = detail["history_rows"]
            recommendation = detail["recommendation"]
            trend_summary = detail["trend_summary"]
            display_sku = detail["display_sku"]

            info1, info2, info3, info4 = st.columns(4)
            info1.metric("规则状态", detail["rule_status"])
            info2.metric("市场状态", detail["market_status"])
            info3.metric("库存状态", detail["inventory_status"])
            info4.metric("中文名称", latest.product_name if latest is not None and latest.product_name else (scope.product_name or "-"))

            base1, base2 = st.columns(2)
            base1.metric("当前SKU价格", "-" if latest is None or latest.my_price is None else f"{latest.my_price:.2f}")
            base2.metric("当前是否亏本", "-" if latest is None or latest.is_loss is None else ("是" if latest.is_loss else "否"))

            st.caption(f"当前SKU：{display_sku}")

            existing_tags = get_sku_tags(scope.sku)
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

            render_recommendation_card(recommendation)

            st.markdown("**趋势判读摘要**")
            for line in trend_summary:
                st.write(f"- {line}")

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
                    build_share_chart(history_rows, uirevision_key=f"{selected_detail_key}-share"),
                    width="stretch",
                )

            st.markdown("**近期操作历史记录**")
            with st.form(f"operation-log-form-{selected_detail_key}", clear_on_submit=True):
                op_col1, op_col2 = st.columns(2)
                with op_col1:
                    operation_type = st.selectbox("本次操作类型", ["确认涨价", "确认跟价", "继续观察", "人工判断", "驳回建议"])
                with op_col2:
                    operation_result = st.selectbox("本次操作结果", ["已执行", "暂不执行", "待复核"])
                operator = st.text_input("操作人")
                note = st.text_area("操作备注", placeholder="补充本次处理原因、执行说明或后续跟进点")
                submitted = st.form_submit_button("保存本次操作记录", width="stretch")
                if submitted:
                    create_operation_log(
                        sku=scope.sku,
                        sales_code=scope.sales_code,
                        stat_date=None if latest is None else latest.stat_date,
                        operation_type=operation_type,
                        operation_result=operation_result,
                        operator=operator.strip() or None,
                        note=note.strip() or None,
                        current_price=None if latest is None else latest.my_price,
                        suggested_price=recommendation["suggested_price"],
                        is_loss=None if latest is None else latest.is_loss,
                        rule_status=detail["rule_status"],
                        market_status=detail["market_status"],
                        inventory_status=detail["inventory_status"],
                        recommendation_action=recommendation["action"],
                    )
                    st.success("操作记录已保存。")
                    st.rerun()

            operation_logs = get_operation_logs(scope.sku, limit=10)
            if operation_logs:
                st.dataframe(pd.DataFrame(operation_logs), width="stretch", hide_index=True)
            else:
                st.info("当前 SKU 暂无历史操作记录。")
