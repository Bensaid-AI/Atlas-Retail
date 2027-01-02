"""Shared layout helpers for consistent styling across Atlas Retail BI pages."""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

DASHBOARD_DIR: Path = Path(__file__).resolve().parents[1]
STYLE_PATH: Path = DASHBOARD_DIR / "styles" / "style.css"


KEY_THEME_MODE = "atlas_theme_mode"

_DARK_MODE_CSS = """
:root {
    --geist-bg: #0A0A0D;
    --geist-surface: #141418;
    --geist-surface-subtle: #1E1E26;
    --geist-surface-active: #282834;
    --geist-border: #2A2A35;
    --geist-border-strong: #3C3C4C;
    --geist-foreground: #F4F4F6;
    --geist-black: #FFFFFF;
    --geist-foreground-hover: #E4E4EA;
    --geist-text-secondary: #D4D4DC;
    --geist-text-muted: #A1A1B2;
    --geist-text-subtle: #8C8CA0;
    --geist-shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.35);
    --geist-shadow-md: 0 6px 18px rgba(0, 0, 0, 0.45);
}

/* Main workspace, header, sidebar & filter bar */
.stApp,
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
section.main {
    background-color: var(--geist-bg) !important;
    color: var(--geist-foreground) !important;
}

[data-testid="stHeader"],
header.stAppHeader {
    background-color: rgba(16, 16, 20, 0.94) !important;
    border-bottom: 1px solid var(--geist-border) !important;
}

section[data-testid="stSidebar"],
section[data-testid="stSidebar"] > div:first-child {
    background-color: var(--geist-surface) !important;
    border-right-color: var(--geist-border) !important;
}

[data-testid="stSidebarLogo"] img,
[data-testid="stLogo"] {
    filter: invert(1) brightness(0.95);
}

.st-key-atlas_filter_subbar {
    background-color: var(--geist-surface) !important;
    border-bottom: 1px solid var(--geist-border) !important;
}

/* Cards & bordered containers */
[data-testid="stVerticalBlockBorderWrapper"],
[class*="st-key-atlas_card_"] {
    background-color: var(--geist-surface) !important;
    border: 1px solid var(--geist-border) !important;
    box-shadow: var(--geist-shadow-sm) !important;
}

.atlas-kpi-card {
    background-color: var(--geist-surface) !important;
    border-color: var(--geist-border) !important;
}

.atlas-kpi-card:hover {
    border-color: var(--geist-border-strong) !important;
}

/* Dark icon badge containers while keeping vibrant colored SVG icons */
.atlas-kpi-badge {
    background: #1E1E26 !important;
    background-color: #1E1E26 !important;
    border-color: #323242 !important;
    filter: none !important;
}

/* Monthly Report summary card dark mode overrides */
.atlas-monthly-card {
    background-color: var(--geist-surface) !important;
    border-color: var(--geist-border) !important;
}

.atlas-mc-value,
.atlas-mc-metric-val {
    color: var(--geist-foreground) !important;
}

.atlas-mc-currency,
.atlas-mc-icon,
.atlas-mc-pill--neutral {
    background-color: var(--geist-surface-subtle) !important;
    border-color: var(--geist-border) !important;
    color: var(--geist-text-secondary) !important;
}

.atlas-mc-pill--up {
    background-color: rgba(6, 118, 71, 0.2) !important;
    color: #4ADE80 !important;
}

.atlas-mc-pill--down {
    background-color: rgba(180, 35, 24, 0.22) !important;
    color: #F87171 !important;
}

.atlas-mc-progress {
    background-color: #2A263C !important;
}

/* Soften light tracks behind decorative mini bars inside KPI cards */
.atlas-kpi-bars rect[fill="#F1EFFA"],
.atlas-kpi-bars rect[fill="#EAEAEA"] {
    fill: #262632 !important;
}

/* Exact Emotion wrappers for Streamlit 1.68+ Multiselect & Selectbox controls + dropdown menus */
html body div[class*="eo2qvtu0"],
html body div[class*="equpb2c0"],
html body div[class*="eo2qvtu1"],
html body div[class*="equpb2c1"],
html body div[class*="eo2qvtu9"],
html body div[class*="equpb2c7"],
html body [data-testid="stMultiSelect"] [data-rac]:has(> [data-testid="stMultiSelectTagsContainer"]),
html body [data-testid="stMultiSelect"] div:has(> [data-testid="stMultiSelectTagsContainer"]),
html body [data-testid="stMultiSelect"] div:has(> button[aria-label="Open"]),
html body [data-testid="stMultiSelect"] [data-testid="stMultiSelectTagsContainer"],
html body [data-testid="stMultiSelect"] [role="combobox"],
html body [data-testid="stMultiSelect"] input,
html body [data-testid="stSelectbox"] [data-rac],
html body [data-testid="stSelectbox"] div:has(> button[aria-label="Open"]),
html body [data-testid="stSelectbox"] div:has(> input),
html body [data-testid="stSelectbox"] [role="combobox"],
html body [data-testid="stSelectbox"] input,
html body [data-testid="stMultiSelectDropdown"],
html body [data-testid="stMultiSelectDropdown"] ul,
html body [data-testid="stMultiSelectDropdown"] li,
html body [data-testid="stSelectboxVirtualDropdown"],
html body [data-testid="stSelectboxVirtualDropdown"] ul,
html body [data-testid="stSelectboxVirtualDropdown"] li,
html body [data-testid="stDateInputField"],
html body [data-testid="stDateInputFieldsScroller"],
html body [data-testid="stDateInputCalendar"],
html body [data-testid="stDateInputQuickSelectPopover"],
html body .st-key-atlas_inline_filters [data-testid="stPopover"] button,
html body .st-key-atlas_reset_filters_btn button,
html body [data-testid="stDateInput"] > div,
html body [data-testid="stDateInput"] > div > div,
html body [data-testid="stDateInput"] input,
html body [data-testid="stTextInput"] > div,
html body [data-testid="stTextInput"] > div > div,
html body [data-testid="stTextInput"] input,
html body [data-testid="stPopoverBody"],
html body [role="listbox"],
html body [data-testid="stExpander"] {
    background-color: var(--geist-surface-subtle) !important;
    color: var(--geist-foreground) !important;
    border-color: var(--geist-border) !important;
    color-scheme: dark !important;
}

/* Dropdown chevron & clear buttons stay transparent with crisp light icons */
html body button[class*="eo2qvtu7"],
html body button[class*="eo2qvtu8"],
html body button[class*="equpb2c5"],
html body button[class*="equpb2c6"],
html body [data-testid="stMultiSelect"] button[aria-label="Open"],
html body [data-testid="stMultiSelect"] button[aria-label="Clear all"],
html body [data-testid="stSelectbox"] button[aria-label="Open"],
html body [data-testid="stSelectbox"] button[aria-label="Clear all"] {
    background: transparent !important;
    background-color: transparent !important;
    border-color: transparent !important;
    color: var(--geist-text-secondary) !important;
}

/* Inner wrapper eo2qvtu1/equpb2c1 stays transparent inside the rounded outer box */
html body div[class*="eo2qvtu1"],
html body div[class*="equpb2c1"] {
    background: transparent !important;
    background-color: transparent !important;
}

/* Hover / focus states for Streamlit 1.68+ inputs */
[data-testid="stMultiSelect"] div:has(> [data-testid="stMultiSelectTagsContainer"]):hover,
[data-testid="stMultiSelect"] div:has(> [data-testid="stMultiSelectTagsContainer"]):focus-within,
[data-testid="stSelectbox"] div:has(> input):hover,
[data-testid="stSelectbox"] div:has(> input):focus-within,
[data-testid="stDateInputField"]:hover,
[data-testid="stDateInputField"]:focus-within,
[data-testid="stMultiSelectDropdown"] li:hover,
[data-testid="stSelectboxVirtualDropdown"] li:hover {
    background-color: var(--geist-surface-active) !important;
    border-color: var(--geist-border-strong) !important;
}

/* Selected multiselect chips stay vibrant purple */
[data-testid="stMultiSelect"] [role="group"][aria-label="Selected values"] > div,
[data-testid="stMultiSelect"] [role="group"][aria-label="Selected values"] > div * {
    background-color: #5B50A3 !important;
    color: #FFFFFF !important;
}

/* Keep icons & chevrons crisp without filling transparent SVG bounding-box paths */
[data-testid="stMultiSelect"] button[aria-label="Open"],
[data-testid="stMultiSelect"] button[aria-label="Clear all"],
[data-testid="stSelectbox"] button[aria-label="Open"],
[data-testid="stSelectbox"] button[aria-label="Clear all"],
[data-testid="stMultiSelect"] svg,
[data-testid="stSelectbox"] svg,
[data-testid="stDateInput"] svg {
    color: var(--geist-text-secondary) !important;
}

[data-testid="stMultiSelect"] svg path[fill="none"],
[data-testid="stSelectbox"] svg path[fill="none"],
[data-testid="stDateInput"] svg path[fill="none"],
[data-testid="stDateInputCalendar"] svg path[fill="none"],
[data-testid="stMultiSelect"] svg rect[fill="none"],
[data-testid="stSelectbox"] svg rect[fill="none"],
[data-testid="stDateInput"] svg rect[fill="none"],
[data-testid="stDateInputCalendar"] svg rect[fill="none"] {
    fill: none !important;
    stroke: none !important;
}

/* Dark mode: Date input segments, help icons, and calendar popup (Streamlit 1.68+ React Aria) */
html body [data-testid="stDateInputField"] *,
html body [data-testid="stDateInputFieldsScroller"] *,
html body [data-testid="stDateInput"] [role="spinbutton"],
html body [data-testid="stDateInput"] [data-type],
html body [data-testid="stDateInput"] [data-rac] span {
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
}

html body [data-testid="stDateInput"] [data-testid="stTooltipIcon"] svg,
html body [data-testid="stDateInput"] [data-testid="stTooltipHoverTarget"] svg,
html body [data-testid="stPopoverBody"] [data-testid="stTooltipIcon"] svg,
html body [data-testid="stPopoverBody"] [data-testid="stTooltipHoverTarget"] svg {
    color: var(--geist-text-secondary) !important;
    stroke: var(--geist-text-secondary) !important;
}

html body [data-testid="stDateInputCalendar"],
html body [data-testid="stDateInputCalendar"] * {
    color: #FFFFFF !important;
}

html body [data-testid="stDateInputCalendar"] header,
html body [data-testid="stDateInputCalendar"] header button,
html body [data-testid="stDateInputCalendar"] header [role="button"],
html body [data-testid="stDateInputCalendar"] select,
html body [data-testid="stDateInputCalendar"] select option,
html body [data-testid="stDateInputCalendar"] [role="listbox"] {
    background-color: var(--geist-surface-subtle) !important;
    color: #FFFFFF !important;
    border-color: var(--geist-border-strong) !important;
}

/* Remove white outer border/ring on the calendar month & year dropdown popup (including body-portaled React Aria popovers) */
html body [data-testid="stDateInputCalendar"] [role="listbox"],
html body [data-testid="stDateInputCalendar"] div:has(> [role="listbox"]),
html body [data-testid="stDateInputCalendar"] [data-rac][role="dialog"],
html body [role="listbox"],
html body [data-rac]:has(> [role="listbox"]),
html body [data-rac]:has(> [data-rac] > [role="listbox"]),
html body [data-trigger="Select"],
html body [role="dialog"]:has([role="listbox"]),
html body div:has(> [role="listbox"]) {
    background-color: var(--geist-surface-subtle) !important;
    border: none !important;
    border-color: transparent !important;
    outline: none !important;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.55) !important;
}

html body [data-testid="stDateInputCalendar"] [role="listbox"] *,
html body [role="listbox"] *,
html body [data-trigger="Select"] * {
    border-color: transparent !important;
    outline: none !important;
    box-shadow: none !important;
}

html body [data-testid="stDateInputCalendar"] header button {
    background-color: transparent !important;
    border: none !important;
    box-shadow: none !important;
}

html body [data-testid="stDateInputCalendar"] header button:hover,
html body [data-testid="stDateInputCalendar"] header [role="button"]:hover {
    background-color: var(--geist-surface-active) !important;
}

html body [data-testid="stDateInputCalendar"] svg,
html body [data-testid="stDateInputCalendar"] header svg,
html body [data-testid="stDateInputCalendar"] button svg {
    color: #FFFFFF !important;
    fill: currentColor !important;
    stroke: none !important;
}

html body [data-testid="stDateInputCalendar"] th,
html body [data-testid="stDateInputCalendar"] thead * {
    color: #D4D4DC !important;
}

html body [data-testid="stDateInputCalendar"] [data-outside-month],
html body [data-testid="stDateInputCalendar"] [data-outside-month] *,
html body [data-testid="stDateInputCalendar"] [data-disabled="true"] {
    color: rgba(255, 255, 255, 0.45) !important;
}

html body [data-testid="stDateInputCalendar"] [data-selected="true"],
html body [data-testid="stDateInputCalendar"] [aria-selected="true"] > div {
    background-color: #5B50A3 !important;
    color: #FFFFFF !important;
    border-color: #5B50A3 !important;
}

html body [data-testid="stDateInputCalendar"] [role="gridcell"] > div:hover {
    background-color: var(--geist-surface-active) !important;
    color: #FFFFFF !important;
}

html body [data-testid="stDateInputQuickSelectPopover"],
html body [data-testid="stDateInputQuickSelectPopover"] * {
    background-color: var(--geist-surface-subtle) !important;
    color: #FFFFFF !important;
}

html body [data-testid="stDateInputQuickSelectPopover"] button:hover,
html body [data-testid="stDateInputQuickSelectPopover"] [role="option"]:hover {
    background-color: var(--geist-surface-active) !important;
}

[data-testid="stMultiSelect"] input::placeholder,
[data-testid="stSelectbox"] input::placeholder,
[data-testid="stTextInput"] input::placeholder {
    color: var(--geist-text-muted) !important;
}

.st-key-atlas_inline_filters [data-testid="stMultiSelect"] [data-baseweb="select"] > div:hover,
.st-key-atlas_inline_filters [data-testid="stMultiSelect"] [data-baseweb="select"] > div:focus-within,
.st-key-atlas_inline_filters [data-testid="stPopover"] button:hover,
.st-key-atlas_reset_filters_btn button:hover:not(:disabled) {
    background-color: var(--geist-surface-active) !important;
    border-color: var(--geist-border-strong) !important;
}

.st-key-atlas_inline_filters [data-testid="stMultiSelect"] input,
.st-key-atlas_inline_filters [data-testid="stMultiSelect"] input::placeholder,
[data-testid="stTextInput"] input::placeholder,
.st-key-atlas_inline_filters [data-testid="stPopover"] button *,
.st-key-atlas_reset_filters_btn button * {
    color: var(--geist-foreground) !important;
}

.st-key-atlas_inline_filters [data-testid="stMultiSelect"] input::placeholder,
[data-testid="stTextInput"] input::placeholder {
    color: var(--geist-text-muted) !important;
}

.st-key-atlas_inline_filter_date [data-testid="stButton"] button:hover {
    background-color: var(--geist-surface-active) !important;
    color: var(--geist-foreground) !important;
}

.st-key-atlas_inline_filter_date,
.st-key-atlas_inline_filter_city,
.st-key-atlas_inline_filter_category,
.st-key-atlas_inline_filter_segment,
.st-key-atlas_reset_filters_btn {
    border-left-color: var(--geist-border) !important;
}

[data-baseweb="select"] *,
[role="option"],
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary * {
    color: var(--geist-foreground) !important;
}

[role="option"]:hover,
[role="option"][aria-selected="true"] {
    background-color: var(--geist-surface-active) !important;
}

[data-testid="stMultiSelect"] [data-baseweb="tag"] {
    background-color: #5B50A3 !important;
    color: #FFFFFF !important;
}

[data-testid="stSegmentedControl"] > div,
[data-testid="stButtonGroup"] > div {
    background-color: var(--geist-surface) !important;
    border-color: var(--geist-border) !important;
}

[data-testid="stSegmentedControl"] button,
[data-testid="stButtonGroup"] button,
[data-testid="stButtonGroup"] button[kind="segmented_control"] {
    background-color: var(--geist-surface) !important;
    border-color: var(--geist-border) !important;
    color: var(--geist-text-muted) !important;
}

[data-testid="stButtonGroup"] button *,
[data-testid="stSegmentedControl"] button * {
    color: inherit !important;
}

[data-testid="stSegmentedControl"] button:hover,
[data-testid="stButtonGroup"] button:hover {
    background-color: var(--geist-surface-subtle) !important;
    color: var(--geist-foreground) !important;
}

[data-testid="stSegmentedControl"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[aria-pressed="true"],
[data-testid="stButtonGroup"] button[kind="segmented_controlActive"] {
    background-color: #5B50A3 !important;
    border-color: #5B50A3 !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
}

/* Pagination & secondary buttons */
.st-key-atlas_drilldown_pagination button,
.st-key-atlas_dq_tx_pagination button {
    color: var(--geist-foreground) !important;
}

.st-key-atlas_drilldown_pagination button[kind="secondary"],
.st-key-atlas_dq_tx_pagination button[kind="secondary"] {
    background-color: var(--geist-surface-active) !important;
    border-color: var(--geist-border-strong) !important;
    color: #FFFFFF !important;
}

/* Dataframe canvas tables: invert light canvas while preserving hue */
[data-testid="stDataFrame"] {
    filter: invert(0.92) hue-rotate(180deg) !important;
    border-radius: 6px !important;
}

[class*="st-key-atlas_card_"] [data-testid="stDataFrame"],
[class*="st-key-atlas_card_"] [data-testid="stDataFrame"] > div {
    background-color: transparent !important;
}

/* Alerts, captions & headings */
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] *,
[data-testid="stWidgetLabel"] label,
[data-testid="stWidgetLabel"] p {
    color: var(--geist-text-muted) !important;
}

[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3,
[data-testid="stMarkdownContainer"] strong,
[data-testid="stMarkdownContainer"] p {
    color: var(--geist-foreground) !important;
}

/* Topbar buttons & theme toggle */
[data-testid="stExpandSidebarButton"],
[data-testid="stExpandSidebarButton"] button {
    background-color: var(--geist-surface-subtle) !important;
    border-color: var(--geist-border) !important;
    color: var(--geist-foreground) !important;
}

[data-testid="stExpandSidebarButton"] span,
[data-testid="stExpandSidebarButton"] svg,
[data-testid="stExpandSidebarButton"] * {
    color: var(--geist-foreground) !important;
    fill: var(--geist-foreground) !important;
}

/* Plotly charts: dark surfaces, subtle grids & crisp readable typography */
.js-plotly-plot .main-svg {
    background: transparent !important;
}

.js-plotly-plot .bg,
.js-plotly-plot rect.bg {
    fill: #141418 !important;
}

.js-plotly-plot .gtitle {
    fill: #F4F4F6 !important;
}

.js-plotly-plot .gtitle tspan {
    fill: #A1A1B2 !important;
}

.js-plotly-plot .gtitle tspan:first-child {
    fill: #D7D1FA !important;
}

.js-plotly-plot .xtitle,
.js-plotly-plot .ytitle,
.js-plotly-plot .xtick text,
.js-plotly-plot .ytick text,
.js-plotly-plot .legendtext,
.js-plotly-plot .cbtitle text,
.js-plotly-plot .cbaxis text {
    fill: #C2C2D2 !important;
}

.js-plotly-plot .gridlayer path {
    stroke: #24242E !important;
}

.js-plotly-plot .zerolinelayer path,
.js-plotly-plot .xlines-above path,
.js-plotly-plot .ylines-above path {
    stroke: #343444 !important;
}

.js-plotly-plot .hoverlayer .hovertext > path {
    fill: #1A1A22 !important;
    stroke: #1A1A22 !important;
    stroke-width: 16px !important;
    stroke-linejoin: round !important;
    paint-order: stroke fill !important;
    filter: drop-shadow(0 0 1px rgba(215, 209, 250, 0.28)) drop-shadow(0 14px 32px rgba(0, 0, 0, 0.58)) !important;
}

.js-plotly-plot .hoverlayer .hovertext text,
.js-plotly-plot .hoverlayer .hovertext tspan {
    fill: #F4F4F6 !important;
}

/* Keep plotly donut center label readable without overriding heatmap cell labels */
.st-key-atlas_card_segment .annotation-text tspan:first-child {
    fill: #F4F4F6 !important;
}

/* Dark Plotly modebar toolbar */
.js-plotly-plot .modebar-group {
    background: rgba(30, 30, 38, 0.92) !important;
    border: 1px solid #2A2A35 !important;
    border-radius: 6px !important;
}

.js-plotly-plot .modebar-btn path {
    fill: #A1A1B2 !important;
}

.js-plotly-plot .modebar-btn:hover path,
.js-plotly-plot .modebar-btn.active path {
    fill: #FFFFFF !important;
}

/* Subtle dark scrollbar */
::-webkit-scrollbar-track {
    background: #0A0A0D;
}
::-webkit-scrollbar-thumb {
    background: #343444;
    border-radius: 6px;
}

/* Mobile dropdown menu & popover polish */
[data-testid="stSidebarNav"] a[aria-current="page"],
[data-testid="stSidebarNavLink"][aria-current="page"] {
    background-color: var(--geist-surface-active) !important;
    color: #FFFFFF !important;
    border-color: var(--geist-border-strong) !important;
}

[data-testid="stSidebarNav"] a[aria-current="page"]:hover,
[data-testid="stSidebarNavLink"][aria-current="page"]:hover {
    background-color: #323242 !important;
    color: #FFFFFF !important;
    border-color: #5B50A3 !important;
}

[data-testid="stSidebarNav"] a:hover,
[data-testid="stSidebarNavLink"]:hover {
    background-color: var(--geist-surface-subtle) !important;
    color: #FFFFFF !important;
}
"""


def get_theme_mode() -> str:
    """Return the active theme mode (``'light'`` or ``'dark'``)."""
    mode = st.session_state.get(KEY_THEME_MODE, "light")
    return "dark" if mode == "dark" else "light"


def toggle_theme_mode() -> None:
    """Toggle between light and dark dashboard theme modes."""
    st.session_state[KEY_THEME_MODE] = "light" if get_theme_mode() == "dark" else "dark"


def load_styles(css_path: Path = STYLE_PATH, theme_mode: str | None = None) -> None:
    """Inject the corporate BI stylesheet and active light/dark theme overrides."""
    mode = theme_mode if theme_mode in {"light", "dark"} else get_theme_mode()
    if css_path.is_file():
        css = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    if mode == "dark":
        st.markdown(f"<style>{_DARK_MODE_CSS}</style>", unsafe_allow_html=True)


def render_top_navbar() -> None:
    """Render the top navbar right-side interactive light/dark mode toggle."""
    is_dark = get_theme_mode() == "dark"
    with st.container(
        key="atlas_top_navbar",
        horizontal=True,
        horizontal_alignment="right",
        vertical_alignment="center",
        gap="small",
    ):
        st.button(
            label="Dark" if is_dark else "Light",
            key="atlas_theme_toggle_btn",
            type="tertiary",
            icon=":material/dark_mode:" if is_dark else ":material/light_mode:",
            on_click=toggle_theme_mode,
            help=(
                "Switch to Light mode"
                if is_dark
                else "Switch to Dark mode"
            ),
        )


def render_navbar_title(title: str, subtitle: str = "") -> None:
    """Display the active page title and subtitle on the left side of the top navbar."""
    safe_title = escape(title)
    subtitle_html = (
        f'<span class="atlas-navbar-subtitle">{escape(subtitle)}</span>'
        if subtitle
        else ""
    )
    with st.container(key="atlas_navbar_title"):
        st.markdown(
            f'<div class="atlas-navbar-heading">'
            f'<span class="atlas-navbar-title">{safe_title}</span>'
            f"{subtitle_html}"
            f"</div>",
            unsafe_allow_html=True,
        )


def render_page_header(
    title: str,
    description: str = "",
    section: str = "Atlas Retail BI",
) -> None:
    """Set the active page title and subtitle in the top navbar (body banner removed)."""
    del section
    render_navbar_title(title, subtitle=description)


def render_placeholder_section(
    heading: str,
    message: str,
    planned_items: list[str] | None = None,
) -> None:
    """Render a clean placeholder container for sections not yet implemented."""
    safe_heading = escape(heading)
    safe_message = escape(message)

    planned_html = ""
    if planned_items:
        items_markup = "".join(f"<li>{escape(item)}</li>" for item in planned_items)
        planned_html = (
            '<div class="atlas-planned-box">'
            '<p class="atlas-planned-label">Planned for upcoming tasks</p>'
            f'<ul class="atlas-planned-list">{items_markup}</ul>'
            "</div>"
        )

    st.markdown(
        f"""
        <div class="atlas-placeholder-card">
            <span class="atlas-status-badge">Module Placeholder</span>
            <h2 class="atlas-placeholder-title">{safe_heading}</h2>
            <p class="atlas-placeholder-text">{safe_message}</p>
            {planned_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_footer() -> None:
    """Render subtle project metadata at the bottom of the navigation sidebar."""
    st.sidebar.markdown(
        """
        <div class="atlas-sidebar-meta">
            <strong>Atlas Retail BI</strong>
            Business Intelligence Dashboard<br/>
            Source: DuckDB Star Schema (Read-Only)<br/>
            Stage: Global Filters
        </div>
        """,
        unsafe_allow_html=True,
    )
