from __future__ import annotations

import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.services.dashboard import get_dashboard_rows, get_sku_detail


st.set_page_config(page_title="PW 调价工作台", layout="wide")

DEFAULT_FILTERS = {
    "filter_rule": "全部",
    "filter_market": "全部",
    "filter_inventory": "全部",
    "filter_action": "全部",
    "filter_owner": "全部",
    "filter_keyword": "",
    "filter_only_issue": False,
    "detail_range": "近两周",
}


def display_int(value: float | int | None) -> str:
    if value is None:
        return "-"
    return str(int(round(value)))


def build_price_chart(history_rows: list[dict]) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(
        go.Scatter(x=dates, y=[row["当前价格"] for row in history_rows], mode="lines+markers", name="我方价格", line={"color": "#0f766e", "width": 3})
    )
    fig.add_trace(
        go.Scatter(x=dates, y=[row["出单最低价"] for row in history_rows], mode="lines+markers", name="出单最低价对手", line={"color": "#dc2626", "width": 2})
    )
    fig.add_trace(
        go.Scatter(x=dates, y=[row["出单最好价"] for row in history_rows], mode="lines+markers", name="出单最好对手", line={"color": "#2563eb", "width": 2})
    )
    fig.update_layout(height=320, margin={"l": 20, "r": 20, "t": 30, "b": 20}, title="价格趋势", legend={"orientation": "h", "y": 1.1})
    return fig


def build_sales_chart(history_rows: list[dict]) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    fig.add_trace(go.Bar(x=dates, y=[row["自店销量7d"] for row in history_rows], name="自店销量7d", marker_color="#0f766e"))
    fig.add_trace(
        go.Scatter(x=dates, y=[row["出单最低销量"] for row in history_rows], mode="lines+markers", name="出单最低销量", line={"color": "#dc2626", "width": 2}, yaxis="y2")
    )
    fig.add_trace(
        go.Scatter(x=dates, y=[row["出单最好销量"] for row in history_rows], mode="lines+markers", name="出单最好销量", line={"color": "#2563eb", "width": 2}, yaxis="y2")
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="销量趋势",
        legend={"orientation": "h", "y": 1.1},
        yaxis={"title": "自店销量7d"},
        yaxis2={"title": "对手销量", "overlaying": "y", "side": "right"},
    )
    return fig


def build_share_chart(history_rows: list[dict]) -> go.Figure:
    fig = go.Figure()
    dates = [row["统计日期"] for row in history_rows]
    shares = [None if row["市占比7d"] is None else row["市占比7d"] * 100 for row in history_rows]
    fig.add_trace(
        go.Scatter(x=dates, y=shares, mode="lines+markers", name="自店市占比7d", line={"color": "#7c3aed", "width": 3}, fill="tozeroy")
    )
    fig.add_trace(
        go.Scatter(x=dates, y=[row["库存周数(美国)"] for row in history_rows], mode="lines+markers", name="库存周数(美国)", line={"color": "#f59e0b", "width": 2, "dash": "dash"}, yaxis="y2")
    )
    fig.update_layout(
        height=320,
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        title="市占与库存趋势",
        legend={"orientation": "h", "y": 1.1},
        yaxis={"title": "市占比(%)"},
        yaxis2={"title": "库存周数", "overlaying": "y", "side": "right"},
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


st.title("PW 调价工作台")
st.caption("首页聚焦规则状态、市场状态、库存状态，以及出单最低价和出单最好两类关键对手。")

all_rows = get_dashboard_rows(limit=5000)

with st.sidebar:
    st.subheader("筛选")
    rule_options = ["全部"] + sorted({row["规则状态"] for row in all_rows})
    market_options = ["全部"] + sorted({row["市场状态"] for row in all_rows})
    inventory_options = ["全部"] + sorted({row["库存状态"] for row in all_rows})
    action_options = ["全部"] + sorted({row["建议动作"] for row in all_rows})
    owners = sorted({row["负责人"] for row in all_rows if row["负责人"]})
    for key, value in DEFAULT_FILTERS.items():
        st.session_state.setdefault(key, value)

    if st.button("清空筛选", use_container_width=True):
        for key, value in DEFAULT_FILTERS.items():
            st.session_state[key] = value
        st.rerun()

    selected_rule = st.selectbox("规则状态", rule_options, key="filter_rule")
    selected_market = st.selectbox("市场状态", market_options, key="filter_market")
    selected_inventory = st.selectbox("库存状态", inventory_options, key="filter_inventory")
    selected_action = st.selectbox("建议动作", action_options, key="filter_action")
    selected_owner = st.selectbox("负责人", ["全部"] + owners, key="filter_owner")
    keyword = st.text_input("搜索 SKU / 中文名称", key="filter_keyword")
    only_issue = st.checkbox("只看有问题标签", key="filter_only_issue")


def row_matches(row: dict) -> bool:
    if selected_rule != "全部" and row["规则状态"] != selected_rule:
        return False
    if selected_market != "全部" and row["市场状态"] != selected_market:
        return False
    if selected_inventory != "全部" and row["库存状态"] != selected_inventory:
        return False
    if selected_action != "全部" and row["建议动作"] != selected_action:
        return False
    if selected_owner != "全部" and row["负责人"] != selected_owner:
        return False
    if keyword.strip():
        text = keyword.strip().lower()
        if text not in str(row["SKU"]).lower() and text not in str(row["中文名称"]).lower():
            return False
    if only_issue and not row["问题标签"]:
        return False
    return True


rows = [row for row in all_rows if row_matches(row)]

st.subheader("建议列表")
st.dataframe(rows, width="stretch", hide_index=True)

st.subheader("SKU 详情")
sku_options = [row["SKU"] for row in rows]
if not sku_options:
    st.info("当前筛选条件下没有可查看的 SKU。")
else:
    detail_top_left, detail_top_right = st.columns([2, 1])
    with detail_top_left:
        selected_sku = st.selectbox("选择一个 SKU 查看详情", sku_options, index=0)
    with detail_top_right:
        range_label = st.selectbox("趋势范围", ["近一周", "近两周", "近四周"], key="detail_range")

    history_limit = {"近一周": 7, "近两周": 14, "近四周": 28}[range_label]
    detail = get_sku_detail(selected_sku, history_limit=history_limit)
    if detail is None:
        st.warning("没有找到该 SKU 的详情数据。")
    else:
        scope = detail["scope"]
        latest = detail["latest"]
        history_rows = detail["history_rows"]
        recommendation = detail["recommendation"]
        trend_summary = detail["trend_summary"]

        info1, info2, info3, info4 = st.columns(4)
        info1.metric("规则状态", detail["rule_status"])
        info2.metric("市场状态", detail["market_status"])
        info3.metric("库存状态", detail["inventory_status"])
        info4.metric("中文名称", scope.product_name or "-")

        base1, base2 = st.columns(2)
        base1.metric("当前SKU价格", "-" if latest is None or latest.my_price is None else f"{latest.my_price:.2f}")
        base2.metric("当前是否亏本", "-" if latest is None or latest.is_loss is None else ("是" if latest.is_loss else "否"))

        render_recommendation_card(recommendation)

        st.markdown("**趋势判读摘要**")
        for line in trend_summary:
            st.write(f"- {line}")

        left, right = st.columns(2)
        with left:
            st.markdown("**出单最低价对手**")
            if latest is None:
                st.write("暂无直接竞品数据")
            else:
                st.write(f"价格: {latest.low_price}")
                st.write(f"销量: {display_int(latest.low_sales)}")
                st.write(f"Item ID: {latest.low_item_id}")
                st.write(f"名称: {latest.low_name}")

        with right:
            st.markdown("**出单最好对手**")
            if latest is None:
                st.write("暂无直接竞品数据")
            else:
                st.write(f"价格: {latest.best_price}")
                st.write(f"销量: {display_int(latest.best_sales)}")
                st.write(f"Item ID: {latest.best_item_id}")
                st.write(f"名称: {latest.best_name}")

        if history_rows:
            chart1, chart2 = st.columns(2)
            with chart1:
                st.plotly_chart(build_price_chart(history_rows), width="stretch")
            with chart2:
                st.plotly_chart(build_sales_chart(history_rows), width="stretch")
            st.plotly_chart(build_share_chart(history_rows), width="stretch")
