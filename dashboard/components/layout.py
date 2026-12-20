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


def render_top_navbar() -> None:
    """Render the top navbar right-side light/dark mode toggle placeholder."""
    with st.container(
        key="atlas_top_navbar",
        horizontal=True,
        horizontal_alignment="right",
        vertical_alignment="center",
        gap="small",
    ):
        st.markdown(
            """
            <div class="atlas-theme-toggle" role="group" aria-label="Theme mode toggle (coming soon)" aria-disabled="true" title="Light / Dark mode toggle (not implemented yet)">
                <div class="atlas-theme-toggle-pill">
                    <span class="atlas-theme-toggle-btn atlas-theme-toggle-btn--active" aria-hidden="true">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                            <circle cx="12" cy="12" r="4"></circle>
                            <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" fill="none"></path>
                        </svg>
                    </span>
                    <span class="atlas-theme-toggle-btn" aria-hidden="true">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"></path>
                        </svg>
                    </span>
                </div>
                <span class="atlas-theme-toggle-label">Light</span>
            </div>
            """,
            unsafe_allow_html=True,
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
