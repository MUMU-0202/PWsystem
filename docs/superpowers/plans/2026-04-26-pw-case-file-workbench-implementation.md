# PW Case-File Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不更换 `Streamlit` 技术栈的前提下，把当前 PW 调价工作台改造成“案例卷宗式工作台”，让左侧承担筛选与待处理队列，右侧承担单个 SKU 的完整判断、证据和动作链路。

**Architecture:** 保留现有 `app/main.py` 作为页面入口，但把“队列视图数据整理”和“视觉主题/CSS”拆到新的 `app/ui/` 辅助模块，避免继续把页面结构、样式和业务字段拼接全部堆在一个文件里。数据查询仍然走 `app/services/dashboard.py`，不修改数据库结构、不修改定价和评分逻辑，只重组展示层与交互顺序。

**Tech Stack:** Python 3.12, Streamlit, Plotly, SQLModel, SQLite, unittest

---

## File Map

**Create**

- `C:\Users\Ayane\Desktop\凌越\pw\app\ui\__init__.py`
  作用：声明 UI 辅助包。
- `C:\Users\Ayane\Desktop\凌越\pw\app\ui\workbench.py`
  作用：集中放页面展示所需的纯函数，包括待处理队列卡片整理、详情页区块顺序定义、历史运营跟踪卡片摘要整理、空状态文案选择。
- `C:\Users\Ayane\Desktop\凌越\pw\app\ui\theme.py`
  作用：集中放案例卷宗式工作台的 CSS 注入函数，避免 `app/main.py` 继续出现大段样式字符串。
- `C:\Users\Ayane\Desktop\凌越\pw\tests\__init__.py`
  作用：让 `unittest` 能稳定发现测试。
- `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\__init__.py`
  作用：声明 UI 测试包。
- `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_workbench.py`
  作用：覆盖队列摘要、详情区块顺序、运营跟踪卡片摘要、空状态逻辑等纯函数测试。
- `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_theme.py`
  作用：覆盖案例卷宗布局所需 CSS 关键选择器与类名，防止后续样式回退。

**Modify**

- `C:\Users\Ayane\Desktop\凌越\pw\app\main.py`
  责任：仍然是 Streamlit 入口，但只负责“取数据 + 控件事件 + 调用 UI 辅助函数 + 实际渲染”。
- `C:\Users\Ayane\Desktop\凌越\pw\docs\superpowers\specs\2026-04-26-pw-case-file-workbench-design.md`
  责任：不需要改内容，但执行时要对照验证布局落地是否没有偏离已确认 spec。

**Deliberately unchanged**

- `C:\Users\Ayane\Desktop\凌越\pw\app\services\dashboard.py`
- `C:\Users\Ayane\Desktop\凌越\pw\app\decision\pricing.py`
- `C:\Users\Ayane\Desktop\凌越\pw\app\db\models.py`

这些文件当前已经提供足够的数据，不需要为了这次前端重构去改数据库或建议逻辑。

## Scope Check

这份 spec 只覆盖一个子系统：`Streamlit` 前端工作台布局重构。它没有混入导入流程、数据库结构或价格逻辑修改，所以不需要再拆成多份计划。

### Task 1: 搭建 UI 辅助层与测试骨架

**Files:**
- Create: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\__init__.py`
- Create: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\workbench.py`
- Create: `C:\Users\Ayane\Desktop\凌越\pw\tests\__init__.py`
- Create: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\__init__.py`
- Create: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_workbench.py`

- [ ] **Step 1: 先写失败测试，锁定这次重构最容易漂移的 3 个纯逻辑点**

```python
import unittest

from app.ui.workbench import (
    build_case_sections,
    build_queue_items,
    build_tracking_card_summary,
)


class WorkbenchViewModelTests(unittest.TestCase):
    def test_build_queue_items_keeps_compact_fields(self) -> None:
        rows = [
            {
                "SKU": "HLV-025",
                "销售编号": "1947",
                "建议动作": "人工判断",
                "规则状态": "正常",
                "市场状态": "低价威胁",
                "建议标签": "日常运营",
                "_detail_key": "1947",
            }
        ]
        items = build_queue_items(rows)
        self.assertEqual(items[0]["title"], "HLV-025")
        self.assertEqual(items[0]["meta"], "销售编码 1947")
        self.assertEqual(items[0]["action"], "人工判断")
        self.assertEqual(items[0]["signal"], "日常运营 / 低价威胁")

    def test_build_case_sections_returns_case_file_order(self) -> None:
        sections = build_case_sections(has_history=True, has_charts=True)
        self.assertEqual([item["key"] for item in sections], ["summary", "judgment", "evidence", "action"])

    def test_tracking_summary_falls_back_to_link_analysis_when_needed(self) -> None:
        record = {
            "sku_analysis": None,
            "link_analysis_summary": "链接判断补充",
            "issue_tags": ["对手断货"],
        }
        card = build_tracking_card_summary(record)
        self.assertEqual(card["summary"], "链接判断补充")
        self.assertEqual(card["tags"], ["对手断货"])
```

- [ ] **Step 2: 跑测试，确认当前一定是失败的**

Run: `python -m unittest tests.ui.test_workbench -v`

Expected: FAIL，报 `ModuleNotFoundError: No module named 'app.ui.workbench'`

- [ ] **Step 3: 写最小实现，让页面重构先有稳定的纯函数锚点**

```python
# app/ui/workbench.py
from __future__ import annotations


def build_queue_items(rows: list[dict]) -> list[dict]:
    items: list[dict] = []
    for row in rows:
        signal_parts = [row.get("建议标签"), row.get("市场状态")]
        signal = " / ".join(part for part in signal_parts if part and part != "None")
        items.append(
            {
                "detail_key": row.get("_detail_key"),
                "title": row.get("SKU") or "-",
                "meta": f"销售编码 {row.get('销售编号') or '-'}",
                "action": row.get("建议动作") or "-",
                "status": row.get("规则状态") or "-",
                "signal": signal or "暂无提醒信号",
            }
        )
    return items


def build_case_sections(*, has_history: bool, has_charts: bool) -> list[dict]:
    return [
        {"key": "summary", "title": "摘要层"},
        {"key": "judgment", "title": "判断层"},
        {"key": "evidence", "title": "证据层", "enabled": has_charts},
        {"key": "action", "title": "动作层", "enabled": has_history or True},
    ]


def build_tracking_card_summary(record: dict) -> dict:
    summary = record.get("sku_analysis") or record.get("link_analysis_summary") or "暂无分析摘要"
    tags = [tag for tag in record.get("issue_tags", []) if tag]
    return {"summary": summary, "tags": tags}
```

- [ ] **Step 4: 重新跑测试，确认这些锚点已经可用**

Run: `python -m unittest tests.ui.test_workbench -v`

Expected:

```text
test_build_case_sections_returns_case_file_order ... ok
test_build_queue_items_keeps_compact_fields ... ok
test_tracking_summary_falls_back_to_link_analysis_when_needed ... ok
```

- [ ] **Step 5: 提交这一小步**

```bash
git add app/ui/__init__.py app/ui/workbench.py tests/__init__.py tests/ui/__init__.py tests/ui/test_workbench.py
git commit -m "feat: add workbench view-model helpers"
```

### Task 2: 抽出案例卷宗式主题样式

**Files:**
- Create: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\theme.py`
- Create: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_theme.py`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\main.py:1-40`

- [ ] **Step 1: 先写失败测试，锁定关键样式类名，防止样式名随手改丢**

```python
import unittest

from app.ui.theme import build_case_file_css


class ThemeTests(unittest.TestCase):
    def test_case_file_css_contains_core_layout_hooks(self) -> None:
        css = build_case_file_css()
        self.assertIn(".pw-shell", css)
        self.assertIn(".pw-queue-card", css)
        self.assertIn(".pw-case-card", css)
        self.assertIn(".pw-section-title", css)
```

- [ ] **Step 2: 跑测试，确认现在还没有主题模块**

Run: `python -m unittest tests.ui.test_theme -v`

Expected: FAIL，报 `ModuleNotFoundError: No module named 'app.ui.theme'`

- [ ] **Step 3: 写主题模块，并在 `main.py` 顶部注入 CSS**

```python
# app/ui/theme.py
from __future__ import annotations

import streamlit as st


def build_case_file_css() -> str:
    return """
    <style>
    .pw-shell { padding-top: 0.5rem; }
    .pw-section-title { font-size: 0.95rem; font-weight: 700; letter-spacing: 0.01em; }
    .pw-queue-card { border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 14px; padding: 0.85rem 0.9rem; background: #ffffff; }
    .pw-case-card { border: 1px solid rgba(15, 23, 42, 0.08); border-radius: 16px; padding: 1rem 1.1rem; background: #ffffff; }
    .pw-chip { display: inline-block; padding: 0.2rem 0.55rem; border-radius: 999px; background: #eff6ff; color: #1d4ed8; font-size: 0.78rem; }
    .pw-muted { color: #64748b; font-size: 0.85rem; }
    </style>
    """


def inject_case_file_theme() -> None:
    st.markdown(build_case_file_css(), unsafe_allow_html=True)
```

```python
# app/main.py
from app.ui.theme import inject_case_file_theme

st.set_page_config(page_title="PW 调价工作台", layout="wide")
inject_case_file_theme()
create_db_and_tables()
```

- [ ] **Step 4: 跑样式测试和语法检查**

Run: `python -m unittest tests.ui.test_theme -v`

Expected:

```text
test_case_file_css_contains_core_layout_hooks ... ok
```

Run: `python -m py_compile app/main.py app/ui/theme.py app/ui/workbench.py`

Expected: no output

- [ ] **Step 5: 提交这一小步**

```bash
git add app/ui/theme.py tests/ui/test_theme.py app/main.py
git commit -m "feat: add case-file theme hooks"
```

### Task 3: 把建议列表改成左侧待处理队列

**Files:**
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\main.py:397-540`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\workbench.py`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_workbench.py`

- [ ] **Step 1: 先补失败测试，明确左侧队列只保留紧凑字段，不再回到宽表**

```python
def test_build_queue_items_marks_selected_card(self) -> None:
    rows = [
        {"SKU": "HLV-025", "销售编号": "1947", "建议动作": "人工判断", "规则状态": "正常", "市场状态": "低价威胁", "建议标签": "日常运营", "_detail_key": "1947"},
        {"SKU": "HLV-003", "销售编号": "2001", "建议动作": "涨价", "规则状态": "亏本涨价", "市场状态": "低价受压", "建议标签": "亏本涨价", "_detail_key": "2001"},
    ]
    items = build_queue_items(rows, selected_key="2001")
    self.assertFalse(items[0]["selected"])
    self.assertTrue(items[1]["selected"])
```

- [ ] **Step 2: 跑测试，确认 `selected_key` 这类重构需求还未实现**

Run: `python -m unittest tests.ui.test_workbench.WorkbenchViewModelTests.test_build_queue_items_marks_selected_card -v`

Expected: FAIL，报 `TypeError` 或断言失败

- [ ] **Step 3: 扩展队列辅助函数，并把 `main.py` 的建议列表渲染改成队列卡片**

```python
# app/ui/workbench.py
def build_queue_items(rows: list[dict], selected_key: str | None = None) -> list[dict]:
    items: list[dict] = []
    for row in rows:
        detail_key = row.get("_detail_key")
        signal_parts = [row.get("建议标签"), row.get("市场状态")]
        items.append(
            {
                "detail_key": detail_key,
                "title": row.get("SKU") or "-",
                "meta": f"销售编码 {row.get('销售编号') or '-'}",
                "action": row.get("建议动作") or "-",
                "status": row.get("规则状态") or "-",
                "signal": " / ".join(part for part in signal_parts if part and part != "None") or "暂无提醒信号",
                "selected": detail_key == selected_key,
            }
        )
    return items
```

```python
# app/main.py
queue_col, case_col = st.columns([1.05, 1.95], gap="large")

with queue_col:
    st.markdown("**待处理队列**")
    queue_items = build_queue_items(rows, selected_key=st.session_state["selected_detail_key"])
    for item in queue_items:
        with st.container(border=True):
            st.markdown(f"**{item['title']}**")
            st.caption(item["meta"])
            chip_cols = st.columns([1, 1])
            chip_cols[0].caption(f"建议：{item['action']}")
            chip_cols[1].caption(f"状态：{item['status']}")
            st.caption(f"信号：{item['signal']}")
            if st.button("查看详情", key=f\"queue-open-{item['detail_key']}\", use_container_width=True):
                st.session_state["selected_detail_key"] = item["detail_key"]
                st.session_state["detail_mode"] = "单SKU详情"
                st.rerun()
```

- [ ] **Step 4: 跑测试并做一次语法校验**

Run: `python -m unittest tests.ui.test_workbench -v`

Expected: 全部 PASS

Run: `python -m py_compile app/main.py app/ui/workbench.py`

Expected: no output

- [ ] **Step 5: 提交这一小步**

```bash
git add app/main.py app/ui/workbench.py tests/ui/test_workbench.py
git commit -m "feat: replace recommendation table with queue panel"
```

### Task 4: 把右侧详情重排成“摘要 → 判断 → 证据 → 动作”

**Files:**
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\main.py:598-950`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\workbench.py`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_workbench.py`

- [ ] **Step 1: 先补失败测试，锁定右侧区块标题顺序和动作层存在性**

```python
def test_case_sections_keep_action_layer_even_without_history(self) -> None:
    sections = build_case_sections(has_history=False, has_charts=True)
    self.assertEqual(sections[-1]["key"], "action")
    self.assertEqual(sections[-1]["title"], "动作层")
```

- [ ] **Step 2: 跑测试，确认当前 section helper 还没覆盖动作层稳定性**

Run: `python -m unittest tests.ui.test_workbench.WorkbenchViewModelTests.test_case_sections_keep_action_layer_even_without_history -v`

Expected: FAIL，断言失败或 key/title 不匹配

- [ ] **Step 3: 扩展 helper，并把 `main.py` 详情区改成四层卷宗结构**

```python
# app/ui/workbench.py
def build_case_sections(*, has_history: bool, has_charts: bool) -> list[dict]:
    return [
        {"key": "summary", "title": "摘要层", "enabled": True},
        {"key": "judgment", "title": "判断层", "enabled": True},
        {"key": "evidence", "title": "证据层", "enabled": has_charts},
        {"key": "action", "title": "动作层", "enabled": True},
    ]
```

```python
# app/main.py
with case_col:
    st.markdown("**SKU 卷宗**")

    with st.container(border=True):
        st.markdown("**摘要层**")
        info1, info2, info3, info4 = st.columns(4)
        info1.metric("规则状态", detail["rule_status"])
        info2.metric("市场状态", detail["market_status"])
        info3.metric("库存状态", detail["inventory_status"])
        info4.metric("当前建议", recommendation["action"])

    with st.container(border=True):
        st.markdown("**判断层**")
        render_recommendation_card(recommendation)
        render_score_result(score_result)
        st.markdown("**趋势判读摘要**")
        for line in trend_summary:
            st.write(f"- {line}")

    with st.container(border=True):
        st.markdown("**证据层**")
        chart1, chart2 = st.columns(2)
        chart1.plotly_chart(build_price_chart(history_rows, uirevision_key=f"{selected_detail_key}-price"), width="stretch")
        chart2.plotly_chart(build_sales_chart(history_rows, uirevision_key=f"{selected_detail_key}-sales"), width="stretch")
        st.plotly_chart(build_share_chart(history_rows, uirevision_key=f"{selected_detail_key}-share", weighted_share_4m=weighted_share_4m, weighted_share_month_count=weighted_share_month_count), width="stretch")

    with st.container(border=True):
        st.markdown("**动作层**")
        tracking_form_col, tracking_history_col = st.columns([2, 1], gap="large")
        with tracking_form_col:
            st.markdown("**新增运营跟踪记录**")
        with tracking_history_col:
            st.markdown("**历史运营跟踪记录**")
```

- [ ] **Step 4: 跑测试、语法检查，并手动确认右侧阅读顺序**

Run: `python -m unittest tests.ui.test_workbench -v`

Expected: 全部 PASS

Run: `python -m py_compile app/main.py app/ui/workbench.py`

Expected: no output

Manual check:

```text
uv run streamlit run app/main.py
```

Expected:

```text
Local URL: http://localhost:8501
```

然后在浏览器里确认右侧从上到下确实是“摘要 → 判断 → 证据 → 动作”。

- [ ] **Step 5: 提交这一小步**

```bash
git add app/main.py app/ui/workbench.py tests/ui/test_workbench.py
git commit -m "feat: reorder detail page into case-file sections"
```

### Task 5: 收紧动作层、空状态和视觉细节

**Files:**
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\main.py:719-950`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\theme.py`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\app\ui\workbench.py`
- Modify: `C:\Users\Ayane\Desktop\凌越\pw\tests\ui\test_workbench.py`

- [ ] **Step 1: 先补失败测试，锁定历史记录缺失和对手缺失时的空状态文案**

```python
def test_tracking_empty_state_messages_are_explicit(self) -> None:
    state = build_empty_state_copy(has_history=False, has_competitor=False, has_link_rows=False)
    self.assertEqual(state["history"], "当前 SKU 暂无导入的历史运营跟踪记录。")
    self.assertEqual(state["competitor"], "当前未发现有效对手")
    self.assertEqual(state["links"], "当前没有可带出的 item id，可手动补充。")
```

- [ ] **Step 2: 跑测试，确认空状态辅助函数还不存在**

Run: `python -m unittest tests.ui.test_workbench.WorkbenchViewModelTests.test_tracking_empty_state_messages_are_explicit -v`

Expected: FAIL，报 `NameError` 或 `ImportError`

- [ ] **Step 3: 补齐空状态 helper，并把历史卡片和新增表单收进更紧凑的动作层视觉**

```python
# app/ui/workbench.py
def build_empty_state_copy(*, has_history: bool, has_competitor: bool, has_link_rows: bool) -> dict[str, str | None]:
    return {
        "history": None if has_history else "当前 SKU 暂无导入的历史运营跟踪记录。",
        "competitor": None if has_competitor else "当前未发现有效对手",
        "links": None if has_link_rows else "当前没有可带出的 item id，可手动补充。",
    }
```

```python
# app/ui/theme.py
.pw-action-grid { gap: 0.9rem; }
.pw-history-card { border-radius: 14px; padding: 0.9rem 0.95rem; }
.pw-form-card { border-radius: 16px; padding: 1rem; }
.pw-compact-table-note { font-size: 0.78rem; color: #64748b; }
```

```python
# app/main.py
empty_copy = build_empty_state_copy(
    has_history=bool(operation_tracking_records),
    has_competitor=bool(
        format_competitor_summary(
            latest.low_name if latest is not None else None,
            latest.low_item_id if latest is not None else None,
            latest.low_price if latest is not None else None,
            latest.low_sales if latest is not None else None,
        )
        or format_competitor_summary(
            latest.best_name if latest is not None else None,
            latest.best_item_id if latest is not None else None,
            latest.best_price if latest is not None else None,
            latest.best_sales if latest is not None else None,
        )
    ),
    has_link_rows=bool(operation_tracking_link_rows),
)

if empty_copy["history"]:
    st.info(empty_copy["history"])

if empty_copy["links"]:
    st.caption(empty_copy["links"])
```

- [ ] **Step 4: 跑全量测试、语法检查，并做一次人工流转检查**

Run: `python -m unittest tests.ui.test_workbench tests.ui.test_theme -v`

Expected: 全部 PASS

Run: `python -m py_compile app/main.py app/ui/theme.py app/ui/workbench.py`

Expected: no output

Manual check:

1. 启动 `uv run streamlit run app/main.py`
2. 用左侧筛选找到一个有历史运营记录的 SKU
3. 切换趋势范围，确认左侧筛选和当前 SKU 不丢
4. 找一个没有对手数据、没有历史记录的 SKU，确认空状态文案正常
5. 在新增运营跟踪记录里不填写附加链接时，确认仍能看到可手动补充提示

- [ ] **Step 5: 提交这一小步**

```bash
git add app/main.py app/ui/theme.py app/ui/workbench.py tests/ui/test_workbench.py tests/ui/test_theme.py
git commit -m "feat: polish action layer and empty states"
```

## Self-Review

### 1. Spec coverage

- 全局页面结构：Task 3 和 Task 4 覆盖左队列、右卷宗主区。
- 左侧保留筛选、弱化宽表：Task 3 覆盖。
- 右侧顺序改为“摘要 → 判断 → 证据 → 动作”：Task 4 覆盖。
- 历史运营跟踪记录和新增运营跟踪记录留在动作层：Task 4 和 Task 5 覆盖。
- 状态保持与空状态：Task 5 覆盖，手动检查步骤明确要求验证。
- 不改数据库和建议逻辑：File Map 已明确这些文件不动。

没有发现 spec 中无任务承接的要求。

### 2. Placeholder scan

- 本计划没有保留占位性说明词。
- 每个任务都给了测试命令、实现片段、通过标准和提交命令。
- 手动验证项也写成了具体步骤，不是“自行检查”。

### 3. Type consistency

- 统一使用 `build_queue_items`、`build_case_sections`、`build_tracking_card_summary`、`build_empty_state_copy` 这四个 helper 名称。
- `main.py` 中引用的 helper 名称与测试中一致。
- 所有测试文件都使用 `tests.ui.*` 路径，命令可直接复用。

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-04-26-pw-case-file-workbench-implementation.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
