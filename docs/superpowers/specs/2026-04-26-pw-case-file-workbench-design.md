# PW Case-File Workbench Design

Date: 2026-04-26
Project: `pw`
Status: Draft for user review

## 1. Goal

Rework the current Streamlit dashboard into a more professional operations workbench without changing the backend stack or introducing a separate frontend framework.

The target experience is a "case-file" style workspace:

- the left side helps the operator find and switch SKUs quickly
- the right side becomes the main processing surface for one SKU at a time
- the page should feel like an internal operations tool, not a report page

This design favors information contrast, decision flow, and repeatable daily use over visual novelty.

## 2. Decisions Already Made

The design is based on these validated choices:

- Frontend route: keep the current Streamlit architecture
- Visual tone: professional workbench, restrained and compact
- Scope: change the global page framework first, not only local widgets
- Priority: preserve information contrast above all else
- Layout freedom: large layout changes are allowed
- Workbench direction: use the "case-file" layout instead of a list-first dashboard

## 3. Non-Goals

This phase does not:

- replace Streamlit with React, Vue, or another separate frontend
- split the app into frontend/backend services
- redesign pricing logic, scoring logic, or data import rules
- add heavy third-party Streamlit UI ecosystems unless a specific native control becomes a blocker later

## 4. Architecture Direction

The app remains:

- `Streamlit` for layout, forms, and interactive controls
- `Plotly` for charts
- `SQLModel + SQLite` for persistence
- small amounts of `st.markdown(..., unsafe_allow_html=True)` for visual structure where Streamlit primitives are not enough

No new frontend framework is required for this redesign. The intended result is a better-composed UI inside the current technical stack.

## 5. Global Page Structure

The current "stacked modules" page should be reorganized into a two-zone layout:

1. Left zone: navigation and queue
2. Right zone: active SKU case file

Recommended top-level ratio:

- left: narrow but always visible
- right: dominant content surface

The right zone is the primary stage. The left zone supports discovery, filtering, and switching.

## 6. Left Zone Design

The left side should stop behaving like a wide analytical table and instead behave like a processing queue.

### 6.1 Purpose

The left zone is responsible for only three jobs:

- filtering
- showing the pending SKU queue
- switching the active SKU

### 6.2 What Stays

The following controls remain high priority:

- rule status filters
- market status filters
- inventory status filters
- suggestion label filters
- owner filters
- SKU keyword search

These controls should become tighter, more compact, and visually quieter than they are now.

### 6.3 Queue Item Format

Each SKU item in the queue should show only the minimum information needed to decide whether to open it:

- SKU
- sales code
- current suggested action
- one critical status
- one reminder signal

Example content shape:

```text
HLV-025
Sales code 1947
Action: manual review
Signal: daily ops / low-price threat
```

### 6.4 What Leaves the Left Zone

The left zone should no longer carry the burden of being the main information surface.

These should be de-emphasized or removed from the queue view:

- wide multi-column list behavior
- detailed competitor columns
- dense historical evidence columns
- any content that is better understood in the right-side case file

## 7. Right Zone Design

The right zone becomes the case file for the currently selected SKU.

The user should be able to move through it in a stable decision order:

1. understand the situation
2. understand the recommendation
3. verify evidence
4. see prior handling
5. write a new handling record

### 7.1 Section Order

The right-side information order should be:

1. top summary strip
2. decision layer
3. evidence layer
4. action layer

### 7.2 Top Summary Strip

This is the first thing the operator sees after opening a SKU.

It should contain:

- rule status
- market status
- inventory status
- current price
- loss status
- suggested action
- key competitor snippet

This layer answers: what kind of problem is this, how urgent is it, and what direction does the system currently lean toward?

### 7.3 Decision Layer

This section explains the app's opinion before showing all supporting detail.

It should contain:

- recommendation card
- trend summary
- scoring model summary where applicable

This layer answers: why is the workbench leaning toward this recommendation?

### 7.4 Evidence Layer

This section contains the detailed proof and comparison material.

It should contain:

- price trend chart
- sales trend chart
- share trend chart
- competitor information blocks

This layer answers: what evidence supports the current read?

### 7.5 Action Layer

This section handles history and new record entry.

It should contain:

- historical operation-tracking records
- new operation-tracking entry form

This layer answers: what has already been done, and what should be written now?

## 8. Operation Tracking Placement

The current product direction strongly suggests that operation tracking should stay attached to the active SKU rather than becoming a detached secondary page.

### 8.1 Historical Tracking Records

Historical records should remain visible in compact case cards.

Each card should lead with:

- date
- analyst
- issue category
- primary label
- SKU analysis summary

Expandable detail is still valid for:

- supplemental fields
- link / execution details
- raw imported row data

### 8.2 New Tracking Entry

The new entry form should remain on the same screen as history, but in the action layer rather than floating elsewhere.

Core fields should stay concise and immediately visible:

- sales code
- active SKU
- analyst
- submitted date
- completed date
- issue category
- issue tag 1
- SKU analysis

Link and execution details should remain item-based and table-driven:

- one row per item id
- default item ids sourced from imported listing data
- editable execution fields per row

## 9. Interaction and State Requirements

The redesign must not break the current operational rhythm.

Required state behavior:

- filters persist while moving through SKU details
- the selected SKU remains stable during local interaction
- changing chart range should not wipe queue or detail context
- unsaved form work should not be unnecessarily cleared by nearby interactions

Desirable but not mandatory:

- expanded history-card detail state may reset between reruns if needed

## 10. Empty and Missing Data Handling

Because the right zone is more context-heavy, empty states need to feel intentional rather than broken.

Required behavior:

- no competitor data: show explicit "no valid competitor currently detected"
- no history records: keep the section shell and show a calm empty state
- no item-id rows: allow manual row entry in the tracking editor
- no trend data for one panel: isolate the empty state to that panel only

## 11. Visual Rules

The workbench should feel operational, compact, and deliberate.

### 11.1 Overall Tone

- restrained colors
- compact spacing
- clear type hierarchy
- stable containers
- quiet background treatment

### 11.2 Avoid

- marketing-style hero layouts
- oversized decorative cards
- overly rounded or soft controls
- ornamental gradients as the main visual idea
- long horizontal scanning surfaces where a queue + case file works better

### 11.3 Encourage

- strong page zoning
- compact chips and labels
- readable but dense information groups
- clear distinction between summary, evidence, and action sections

## 12. Implementation Boundaries

Allowed:

- Streamlit layout reorganization
- section grouping and reordering
- refined container styling
- tighter typography and spacing
- improved visual hierarchy using current controls and modest HTML/CSS

Avoid in this phase:

- replacing key interaction surfaces with a separate JS app
- changing database schema only for cosmetic purposes
- rewriting recommendation logic

## 13. Recommended Rollout Order

Implement in this order:

1. new global page skeleton
2. left queue conversion from list-first to queue-first
3. right-side case-file ordering
4. history and new-entry action layer polish
5. visual pass on chips, spacing, and container hierarchy

This order reduces churn because the skeletal layout should settle before local polishing work.

## 14. Testing and Verification

Verification should focus on workflow quality, not only rendering.

Check these explicitly:

- a user can filter to a SKU and understand the active case without scanning the whole page
- the right-side order reads naturally from summary to evidence to action
- queue switching remains fast
- history records still expand and show link details correctly
- new tracking entry still saves correctly, including multi-row item-id details
- mobile support is secondary, but desktop layout must remain coherent across normal monitor widths

## 15. Recommended Approach

Proceed with a full layout redesign inside the current Streamlit stack.

Recommendation summary:

- do not introduce a new frontend dependency for the overall redesign
- keep Streamlit as the UI shell
- move the product from "report dashboard" toward "case-file workbench"
- make the left side a queue, and the right side a complete single-SKU decision surface

This delivers the strongest improvement in professionalism and usability while keeping implementation risk reasonable.
