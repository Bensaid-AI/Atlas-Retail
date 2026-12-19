"""Shared layout helpers for consistent styling across Atlas Retail BI pages."""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

DASHBOARD_DIR: Path = Path(__file__).resolve().parents[1]
STYLE_PATH: Path = DASHBOARD_DIR / "styles" / "style.css"


def load_styles(css_path: Path = STYLE_PATH) -> None:
    """Inject the corporate BI stylesheet into the current Streamlit app."""
    if css_path.is_file():
        css = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_page_header(
    title: str,
    description: str,
    section: str = "Atlas Retail BI",
) -> None:
    """Render a consistent corporate BI page heading banner."""
    safe_section = escape(section)
    safe_title = escape(title)
    safe_description = escape(description)
    st.markdown(
        f"""
        <div class="atlas-page-header">
            <p class="atlas-eyebrow">{safe_section}</p>
            <h1 class="atlas-page-title">{safe_title}</h1>
            <p class="atlas-page-description">{safe_description}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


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
            Stage: Structure &amp; Navigation
        </div>
        """,
        unsafe_allow_html=True,
    )
