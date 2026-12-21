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

/* Gently adapt pastel KPI icon badges for dark surfaces */
.atlas-kpi-badge {
    filter: brightness(0.92) saturate(1.1);
}

/* Streamlit 1.68+ inputs, multiselects, selectboxes, date pickers & popovers */
[data-testid="stMultiSelect"] > div,
[data-testid="stMultiSelect"] [data-testid="stMultiSelectTagsContainer"],
[data-testid="stMultiSelect"] [role="combobox"],
[data-testid="stMultiSelect"] input,
[data-testid="stMultiSelectDropdown"],
[data-testid="stMultiSelectDropdown"] ul,
[data-testid="stMultiSelectDropdown"] li,
[data-testid="stSelectbox"] > div,
[data-testid="stSelectbox"] > div > div,
[data-testid="stSelectbox"] [role="combobox"],
[data-testid="stSelectbox"] input,
[data-testid="stSelectboxVirtualDropdown"],
[data-testid="stSelectboxVirtualDropdown"] ul,
[data-testid="stSelectboxVirtualDropdown"] li,
[data-testid="stDateInputField"],
[data-testid="stDateInputFieldsScroller"],
[data-testid="stDateInputCalendar"],
[data-testid="stDateInputQuickSelectPopover"],
[data-baseweb="select"],
[data-baseweb="select"] > div,
[data-baseweb="select"] div:not([data-baseweb="tag"]),
[data-baseweb="select"] input,
[class*="st-key-atlas_card_"] [data-testid="stSelectbox"] > div,
[class*="st-key-atlas_card_"] [data-testid="stSelectbox"] > div > div,
[class*="st-key-atlas_card_"] [data-testid="stSelectbox"] input,
.st-key-atlas_inline_filters [data-testid="stMultiSelect"] > div,
.st-key-atlas_inline_filters [data-testid="stMultiSelect"] > div > div,
.st-key-atlas_inline_filters [data-testid="stMultiSelect"] input,
.st-key-atlas_inline_filters [data-testid="stPopover"] button,
.st-key-atlas_reset_filters_btn button,
[data-testid="stDateInput"] > div,
[data-testid="stDateInput"] > div > div,
[data-testid="stDateInput"] input,
[data-testid="stTextInput"] > div,
[data-testid="stTextInput"] > div > div,
[data-testid="stTextInput"] input,
[data-testid="stPopoverBody"],
[data-baseweb="popover"] > div,
[role="listbox"],
[data-testid="stExpander"] {
    background-color: var(--geist-surface-subtle) !important;
    color: var(--geist-foreground) !important;
    border-color: var(--geist-border) !important;
}

/* Hover / focus states for Streamlit 1.68+ inputs */
[data-testid="stMultiSelect"] > div:hover,
[data-testid="stMultiSelect"] > div:focus-within,
[data-testid="stSelectbox"] > div:hover,
[data-testid="stSelectbox"] > div:focus-within,
[data-testid="stDateInputField"]:hover,
[data-testid="stDateInputField"]:focus-within,
[data-testid="stMultiSelectDropdown"] li:hover,
[data-testid="stSelectboxVirtualDropdown"] li:hover {
    background-color: var(--geist-surface-active) !important;
    border-color: var(--geist-border-strong) !important;
}

/* Selected multiselect chips stay vibrant purple */
[data-testid="stMultiSelectTagsContainer"] button,
[data-testid="stMultiSelectTagsContainer"] [data-testid*="Tag"],
[data-testid="stMultiSelect"] [data-baseweb="tag"],
[data-testid="stMultiSelect"] [data-baseweb="tag"] * {
    background-color: #5B50A3 !important;
    color: #FFFFFF !important;
}

/* Keep icons, chevrons & text readable on dark Streamlit 1.68+ inputs */
[data-testid="stMultiSelect"] svg,
[data-testid="stMultiSelect"] svg path,
[data-testid="stSelectbox"] svg,
[data-testid="stSelectbox"] svg path,
[data-testid="stDateInput"] svg,
[data-testid="stDateInput"] svg path,
[data-baseweb="select"] svg,
[data-baseweb="select"] svg path {
    fill: var(--geist-text-secondary) !important;
    color: var(--geist-text-secondary) !important;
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
    background-color: var(--geist-surface-subtle) !important;
    border-color: var(--geist-border) !important;
}

[data-testid="stSegmentedControl"] button,
[data-testid="stButtonGroup"] button {
    color: var(--geist-text-secondary) !important;
}

[data-testid="stSegmentedControl"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[aria-checked="true"],
[data-testid="stButtonGroup"] button[kind="segmented_controlActive"] {
    background-color: var(--geist-surface-active) !important;
    color: var(--geist-black) !important;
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
    fill: #1E1E26 !important;
    stroke: #1E1E26 !important;
    filter: drop-shadow(0 0 1px rgba(255, 255, 255, 0.2)) drop-shadow(0 8px 20px rgba(0, 0, 0, 0.55)) !important;
}

.js-plotly-plot .hoverlayer .hovertext text,
.js-plotly-plot .hoverlayer .hovertext tspan {
    fill: #F4F4F6 !important;
}

/* Keep plotly donut center label readable */
.js-plotly-plot .annotation-text tspan:first-child {
    fill: #F4F4F6 !important;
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
