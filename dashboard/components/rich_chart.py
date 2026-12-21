"""Offline interactive SVG chart renderer with compact floating HTML hover cards.

Matches the Taskati-inspired card design used on Executive Overview's Monthly
Net Revenue Trend chart across every chart type in the Atlas Retail BI app:
- 100% offline (zero CDN, zero bundled plotly.js overhead)
- Automatic Light & Dark Mode support via ``st.session_state["atlas_theme_mode"]``
- Auto-flipping 228px floating HTML tooltip card that never clips at edges
- Safe JSON serialization (no NaN/Infinity; DOM textContent escaping in JS)
"""

from __future__ import annotations

import json
import math
from typing import Any

import streamlit as st
import streamlit.components.v1 as components


def get_rich_chart_palette() -> dict[str, str]:
    """Return Light or Dark Mode color tokens matching the global app theme."""
    is_dark = st.session_state.get("atlas_theme_mode", "light") == "dark"
    if is_dark:
        return {
            "mode": "dark",
            "bg": "#141418",
            "title": "#D7D1FA",
            "subtitle": "#A1A1B2",
            "grid": "#24242E",
            "axis": "#323242",
            "tick": "#A1A1B2",
            "label": "#E4E4EA",
            "spike": "#4C4C60",
            "card_bg": "#1A1A22",
            "card_border": "#323242",
            "card_shadow": "0 16px 36px rgba(0,0,0,0.58)",
            "text_main": "#F4F4F6",
            "text_muted": "#A1A1B2",
            "chip_bg": "#242430",
            "chip_border": "#343444",
            "chip_text": "#D4D4DC",
            "up_bg": "rgba(6,118,71,0.24)",
            "up_text": "#4ADE80",
            "down_bg": "rgba(180,35,24,0.26)",
            "down_text": "#F87171",
            "warn_bg": "rgba(180,83,9,0.24)",
            "warn_text": "#FBBF24",
            "accent_bg": "rgba(155,89,182,0.22)",
            "accent_text": "#D7C9FF",
            "track": "#2C2840",
            "divider": "#2A2A35",
            "heat_low": "#201E30",
            "heat_mid": "#7C4DA6",
            "heat_high": "#5B50A3",
            "heat_text_low": "#E4E4EA",
            "heat_text_high": "#FFFFFF",
            "legend_off": "#4A4A5A",
        }
    return {
        "mode": "light",
        "bg": "#FFFFFF",
        "title": "#5B50A3",
        "subtitle": "#666666",
        "grid": "#F0F2F8",
        "axis": "#E2E6F0",
        "tick": "#8A90A2",
        "label": "#1E2235",
        "spike": "#CBD0E1",
        "card_bg": "#FFFFFF",
        "card_border": "#E8EBF2",
        "card_shadow": "0 14px 34px rgba(30,34,53,0.14)",
        "text_main": "#1E2235",
        "text_muted": "#64748B",
        "chip_bg": "#F1F5F9",
        "chip_border": "#E2E8F0",
        "chip_text": "#64748B",
        "up_bg": "#ECFDF3",
        "up_text": "#067647",
        "down_bg": "#FEF2F2",
        "down_text": "#B42318",
        "warn_bg": "#FFFBEB",
        "warn_text": "#B45309",
        "accent_bg": "#F4F1FC",
        "accent_text": "#5B50A3",
        "track": "#EAE8F4",
        "divider": "#ECEFF5",
        "heat_low": "#F5F3FA",
        "heat_mid": "#9B59B6",
        "heat_high": "#5B50A3",
        "heat_text_low": "#1E2235",
        "heat_text_high": "#FFFFFF",
        "legend_off": "#CBD0E1",
    }


def _sanitize_json_value(value: Any) -> Any:
    """Recursively convert non-finite floats (NaN/Inf) to ``None`` for safe JSON."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(v) for v in value]
    return value


def _build_rich_chart_html(spec: dict[str, Any], *, height: int) -> str:
    """Build a self-contained HTML/SVG/JS document with a floating hover card."""
    palette = get_rich_chart_palette()
    payload = _sanitize_json_value({**spec, "palette": palette, "totalHeight": height})
    payload_json = json.dumps(payload, allow_nan=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%; height: 100%; overflow: hidden;
    background: {palette["bg"]};
    font-family: Geist, Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
  }}
  #wrap {{
    position: relative; width: 100%; height: {height}px;
    background: {palette["bg"]};
    padding: 16px 20px 10px 20px;
    display: flex; flex-direction: column;
    user-select: none;
  }}
  #header {{
    display: flex; align-items: flex-start; justify-content: space-between;
    gap: 12px; flex-shrink: 0; margin-bottom: 6px;
  }}
  #head-left {{ min-width: 0; }}
  #title {{
    font-size: 16.5px; font-weight: 700; color: {palette["title"]};
    line-height: 1.25; margin-bottom: 2px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  #subtitle {{
    font-size: 12px; color: {palette["subtitle"]}; line-height: 1.3;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  #legend {{
    display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end;
    gap: 10px; padding-top: 2px; flex-shrink: 0;
  }}
  .leg-item {{
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 11.5px; color: {palette["label"]};
    cursor: default; transition: opacity 0.14s ease;
  }}
  .leg-item.clickable {{ cursor: pointer; }}
  .leg-item.off {{ opacity: 0.42; text-decoration: line-through; }}
  .leg-dot {{ width: 9px; height: 9px; border-radius: 3px; flex-shrink: 0; }}
  .leg-line {{ width: 14px; height: 2.5px; border-radius: 99px; flex-shrink: 0; position: relative; }}
  .leg-line::after {{
    content: ""; position: absolute; left: 4px; top: -2.2px;
    width: 6px; height: 6px; border-radius: 999px; background: inherit;
    border: 1.5px solid {palette["bg"]};
  }}
  #stage {{
    position: relative; flex: 1; min-height: 0; width: 100%;
    display: flex; align-items: center;
  }}
  #chart {{ width: 100%; height: 100%; display: block; }}
  #donut-side {{
    display: none; flex-direction: column; gap: 9px;
    padding: 0 4px 0 8px; flex-shrink: 0; width: 42%; max-width: 190px;
  }}
  .d-leg {{
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; cursor: pointer; padding: 5px 7px; border-radius: 8px;
    transition: background 0.14s ease, opacity 0.14s ease;
  }}
  .d-leg:hover {{ background: {palette["chip_bg"]}; }}
  .d-leg.off {{ opacity: 0.4; text-decoration: line-through; }}
  .d-leg-l {{ display: flex; align-items: center; gap: 7px; min-width: 0; }}
  .d-leg-dot {{ width: 9px; height: 9px; border-radius: 999px; flex-shrink: 0; }}
  .d-leg-name {{
    font-size: 12px; font-weight: 500; color: {palette["label"]};
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .d-leg-pct {{
    font-size: 11.5px; font-weight: 700; color: {palette["text_muted"]};
    font-variant-numeric: tabular-nums; flex-shrink: 0;
  }}
  #tooltip {{
    position: absolute; top: 0; left: 0; width: 228px;
    background: {palette["card_bg"]};
    border: 1px solid {palette["card_border"]};
    border-radius: 11px;
    padding: 11px 13px;
    box-shadow: {palette["card_shadow"]};
    pointer-events: none;
    opacity: 0;
    transform: translateY(4px);
    transition: opacity 0.14s ease, transform 0.14s ease;
    z-index: 30;
  }}
  #tooltip.show {{ opacity: 1; transform: translateY(0); }}
  .tt-top {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 8px; }}
  .tt-date {{
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 11px; font-weight: 500; color: {palette["text_muted"]};
    min-width: 0; overflow: hidden;
  }}
  .tt-date span {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .tt-badge {{
    display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0;
    font-size: 9.5px; font-weight: 500; color: {palette["chip_text"]};
    background: {palette["chip_bg"]}; border: 1px solid {palette["chip_border"]};
    border-radius: 6px; padding: 2px 6px; white-space: nowrap;
  }}
  .tt-dot {{ width: 5px; height: 5px; border-radius: 999px; background: {palette["text_muted"]}; flex-shrink: 0; }}
  .tt-label {{ font-size: 10.5px; color: {palette["text_muted"]}; margin-bottom: 1px; }}
  .tt-val-row {{ display: flex; align-items: baseline; gap: 6px; margin-bottom: 6px; flex-wrap: nowrap; }}
  .tt-val {{
    font-size: 18px; font-weight: 700; letter-spacing: -0.025em;
    color: {palette["text_main"]}; font-variant-numeric: tabular-nums;
    line-height: 1.1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .tt-cur {{
    font-size: 9.5px; font-weight: 600; color: {palette["chip_text"]};
    background: {palette["chip_bg"]}; border-radius: 5px; padding: 1px 5px; flex-shrink: 0;
  }}
  .tt-pill-row {{ display: flex; align-items: center; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }}
  .tt-pill {{
    font-size: 10.5px; font-weight: 600; border-radius: 6px; padding: 2px 6px;
    font-variant-numeric: tabular-nums; white-space: nowrap;
  }}
  .tt-pill-lbl {{ font-size: 10.5px; color: {palette["text_muted"]}; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .tt-div {{ height: 1px; background: {palette["divider"]}; margin-bottom: 8px; }}
  .tt-row {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }}
  .tt-row:last-child {{ margin-bottom: 0; }}
  .tt-left {{
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 11px; color: {palette["text_muted"]}; min-width: 0;
  }}
  .tt-left-lbl {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .tt-ico {{
    width: 19px; height: 19px; border-radius: 5px; flex-shrink: 0;
    background: {palette["chip_bg"]}; border: 1px solid {palette["chip_border"]};
    color: {palette["chip_text"]}; font-size: 10px; font-weight: 700;
    display: inline-flex; align-items: center; justify-content: center;
  }}
  .tt-right {{ display: inline-flex; align-items: center; gap: 5px; flex-shrink: 0; }}
  .tt-num {{
    font-size: 11.5px; font-weight: 700; color: {palette["text_main"]};
    font-variant-numeric: tabular-nums; white-space: nowrap;
  }}
  .tt-prog {{ width: 22px; height: 4px; border-radius: 999px; background: {palette["track"]}; overflow: hidden; display: inline-block; }}
  .tt-prog > span {{ display: block; height: 100%; border-radius: 999px; background: #9B59B6; }}
  .tt-note {{ font-size: 10px; color: {palette["text_muted"]}; font-style: italic; margin-top: 6px; line-height: 1.3; }}
</style>
</head>
<body>
<div id="wrap">
  <div id="header">
    <div id="head-left">
      <div id="title"></div>
      <div id="subtitle"></div>
    </div>
    <div id="legend"></div>
  </div>
  <div id="stage">
    <svg id="chart"></svg>
    <div id="donut-side"></div>
  </div>
  <div id="tooltip"></div>
</div>
<script>
const SPEC = {payload_json};
const pal = SPEC.palette;
const wrap = document.getElementById("wrap");
const stage = document.getElementById("stage");
const svg = document.getElementById("chart");
const donutSide = document.getElementById("donut-side");
const legendEl = document.getElementById("legend");
const tt = document.getElementById("tooltip");
const NS = "http://www.w3.org/2000/svg";

document.getElementById("title").textContent = SPEC.title || "";
document.getElementById("subtitle").textContent = SPEC.subtitle || "";

function el(tag, attrs, parent) {{
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {{}})) {{
    if (v !== null && v !== undefined) node.setAttribute(k, v);
  }}
  if (parent) parent.appendChild(node);
  return node;
}}

function h(tag, cls, text, parent) {{
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}}

function iconSvg(kind, size) {{
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("width", String(size));
  s.setAttribute("height", String(size));
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "2");
  s.setAttribute("stroke-linecap", "round");
  s.setAttribute("stroke-linejoin", "round");
  if (kind === "calendar") {{
    el("rect", {{ x: 3, y: 4, width: 18, height: 18, rx: 3 }}, s);
    el("line", {{ x1: 16, y1: 2, x2: 16, y2: 6 }}, s);
    el("line", {{ x1: 8, y1: 2, x2: 8, y2: 6 }}, s);
    el("line", {{ x1: 3, y1: 10, x2: 21, y2: 10 }}, s);
  }} else if (kind === "cart") {{
    el("circle", {{ cx: 9, cy: 21, r: 1 }}, s);
    el("circle", {{ cx: 20, cy: 21, r: 1 }}, s);
    el("path", {{ d: "M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6" }}, s);
  }} else if (kind === "box") {{
    el("path", {{ d: "M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z" }}, s);
    el("path", {{ d: "m3.3 7 8.7 5 8.7-5" }}, s);
    el("path", {{ d: "M12 22V12" }}, s);
  }} else if (kind === "store") {{
    el("path", {{ d: "M3 9l2-5h14l2 5" }}, s);
    el("path", {{ d: "M3 9v10a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1V9" }}, s);
    el("path", {{ d: "M9 20v-6h6v6" }}, s);
  }} else if (kind === "users") {{
    el("path", {{ d: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" }}, s);
    el("circle", {{ cx: 9, cy: 7, r: 4 }}, s);
    el("path", {{ d: "M22 21v-2a4 4 0 0 0-3-3.87" }}, s);
    el("path", {{ d: "M16 3.13a4 4 0 0 1 0 7.75" }}, s);
  }} else if (kind === "pin") {{
    el("path", {{ d: "M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z" }}, s);
    el("circle", {{ cx: 12, cy: 10, r: 3 }}, s);
  }} else if (kind === "wallet") {{
    el("path", {{ d: "M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2" }}, s);
    el("path", {{ d: "M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4" }}, s);
  }} else if (kind === "trend") {{
    el("polyline", {{ points: "22 7 13.5 15.5 8.5 10.5 2 17" }}, s);
    el("polyline", {{ points: "16 7 22 7 22 13" }}, s);
  }} else if (kind === "alert") {{
    el("path", {{ d: "M12 9v4" }}, s);
    el("path", {{ d: "M12 17h.01" }}, s);
    el("path", {{ d: "M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z" }}, s);
  }} else if (kind === "grid") {{
    el("rect", {{ x: 3, y: 3, width: 7, height: 7, rx: 1 }}, s);
    el("rect", {{ x: 14, y: 3, width: 7, height: 7, rx: 1 }}, s);
    el("rect", {{ x: 14, y: 14, width: 7, height: 7, rx: 1 }}, s);
    el("rect", {{ x: 3, y: 14, width: 7, height: 7, rx: 1 }}, s);
  }} else if (kind === "tag") {{
    el("path", {{ d: "M12 2H2v10l9.29 9.29c.94.94 2.48.94 3.42 0l6.58-6.58c.94-.94.94-2.48 0-3.42L12 2Z" }}, s);
    el("circle", {{ cx: 7, cy: 7, r: 1 }}, s);
  }} else {{
    el("circle", {{ cx: 12, cy: 12, r: 9 }}, s);
    el("line", {{ x1: 12, y1: 8, x2: 12, y2: 12 }}, s);
    el("line", {{ x1: 12, y1: 16, x2: 12.01, y2: 16 }}, s);
  }}
  return s;
}}

let sparkIdSeq = 0;
function miniSparkline(color) {{
  const id = `sp_${{++sparkIdSeq}}`;
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("width", "30");
  s.setAttribute("height", "14");
  s.setAttribute("viewBox", "0 0 42 18");
  s.setAttribute("fill", "none");
  const defs = el("defs", null, s);
  const g = el("linearGradient", {{ id, x1: 0, y1: 0, x2: 0, y2: 18, gradientUnits: "userSpaceOnUse" }}, defs);
  el("stop", {{ "stop-color": color, "stop-opacity": 0.35 }}, g);
  el("stop", {{ offset: 1, "stop-color": color, "stop-opacity": 0 }}, g);
  el("path", {{ d: "M1 16 L9 11 L17 13 L27 5 L35 9 L41 2 L41 18 L1 18 Z", fill: `url(#${{id}})` }}, s);
  el("path", {{ d: "M1 16 L9 11 L17 13 L27 5 L35 9 L41 2", stroke: color, "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round" }}, s);
  return s;
}}

function pillColors(tone) {{
  if (tone === "up") return [pal.up_bg, pal.up_text];
  if (tone === "down") return [pal.down_bg, pal.down_text];
  if (tone === "warn") return [pal.warn_bg, pal.warn_text];
  if (tone === "accent") return [pal.accent_bg, pal.accent_text];
  return [pal.chip_bg, pal.chip_text];
}}

function showCard(card, clientX, clientY, anchorX, anchorY) {{
  tt.innerHTML = "";
  const top = h("div", "tt-top", null, tt);
  const dateWrap = h("span", "tt-date", null, top);
  dateWrap.appendChild(iconSvg(card.icon || "tag", 12));
  h("span", null, card.header || "", dateWrap);
  if (card.badge) {{
    const b = h("span", "tt-badge", null, top);
    const dot = h("span", "tt-dot", null, b);
    if (card.badgeColor) dot.style.background = card.badgeColor;
    b.appendChild(document.createTextNode(card.badge));
  }}

  if (card.label) h("div", "tt-label", card.label, tt);
  const valRow = h("div", "tt-val-row", null, tt);
  h("span", "tt-val", card.value || "N/A", valRow);
  if (card.unit) h("span", "tt-cur", card.unit, valRow);

  if (card.pill) {{
    const pr = h("div", "tt-pill-row", null, tt);
    const p = h("span", "tt-pill", card.pill, pr);
    const [bg, fg] = pillColors(card.pillTone || "neutral");
    p.style.background = bg;
    p.style.color = fg;
    if (card.pillLabel) h("span", "tt-pill-lbl", card.pillLabel, pr);
  }}

  if (card.rows && card.rows.length) {{
    h("div", "tt-div", null, tt);
    card.rows.forEach((row) => {{
      const r = h("div", "tt-row", null, tt);
      const l = h("span", "tt-left", null, r);
      const ico = h("span", "tt-ico", null, l);
      if (row.symbol) ico.textContent = row.symbol;
      else ico.appendChild(iconSvg(row.icon || "box", 11));
      h("span", "tt-left-lbl", row.label || "", l);
      const ri = h("span", "tt-right", null, r);
      h("span", "tt-num", row.value || "N/A", ri);
      if (row.barPct !== null && row.barPct !== undefined && isFinite(row.barPct)) {{
        const prog = h("span", "tt-prog", null, ri);
        const fill = h("span", null, null, prog);
        const clamped = Math.max(0, Math.min(100, Number(row.barPct)));
        fill.style.width = `${{clamped.toFixed(1)}}%`;
        fill.style.background = row.barColor || "#9B59B6";
      }}
      if (row.spark) {{
        ri.appendChild(miniSparkline(row.barColor || "#9B59B6"));
      }}
    }});
  }}

  if (card.note) h("div", "tt-note", card.note, tt);

  tt.classList.add("show");
  const wRect = wrap.getBoundingClientRect();
  const ax = anchorX !== undefined ? anchorX : (clientX - wRect.left);
  const ay = anchorY !== undefined ? anchorY : (clientY - wRect.top);
  const cardW = tt.offsetWidth || 228;
  const cardH = tt.offsetHeight || 165;
  let left = ax + 18;
  if (left + cardW > wrap.clientWidth - 10) left = ax - cardW - 18;
  left = Math.max(10, Math.min(wrap.clientWidth - cardW - 10, left));
  let topPos = ay - cardH / 2;
  topPos = Math.max(10, Math.min(wrap.clientHeight - cardH - 10, topPos));
  tt.style.left = `${{left}}px`;
  tt.style.top = `${{topPos}}px`;
}}

function hideCard() {{ tt.classList.remove("show"); }}

function truncText(txt, maxLen) {{
  const s = String(txt || "");
  return s.length > maxLen ? s.slice(0, maxLen - 1) + "…" : s;
}}

function fmtTick(v) {{
  if (Math.abs(v) >= 100) return v.toFixed(0);
  if (Math.abs(v) >= 10) return v.toFixed(0);
  return v.toFixed(1).replace(/\\.0$/, "");
}}

function hexToRgb(hex) {{
  const s = String(hex).replace("#", "");
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}}

function lerpHex(c1, c2, t) {{
  const r = Math.max(0, Math.min(1, t));
  const [r1, g1, b1] = hexToRgb(c1);
  const [r2, g2, b2] = hexToRgb(c2);
  const rr = Math.round(r1 + (r2 - r1) * r);
  const gg = Math.round(g1 + (g2 - g1) * r);
  const bb = Math.round(b1 + (b2 - b1) * r);
  return `rgb(${{rr}},${{gg}},${{bb}})`;
}}

const hiddenCats = new Set();

function renderLegend(items, clickable, onToggle) {{
  legendEl.innerHTML = "";
  (items || []).forEach((it) => {{
    const item = h("span", "leg-item" + (clickable ? " clickable" : "") + (hiddenCats.has(it.key || it.label) ? " off" : ""), null, legendEl);
    if (it.kind === "line") {{
      const l = h("span", "leg-line", null, item);
      l.style.background = it.color;
    }} else {{
      const d = h("span", "leg-dot", null, item);
      d.style.background = it.color;
    }}
    h("span", null, it.label, item);
    if (clickable && onToggle) {{
      item.addEventListener("click", () => onToggle(it.key || it.label));
    }}
  }});
}}

function barRectPath(x, y, w, bh, r, dir) {{
  if (w <= 0 || bh <= 0) return "";
  const rr = Math.min(r, w / 2, bh / 2);
  if (dir === "up") {{
    return `M ${{x}},${{y + bh}} L ${{x}},${{y + rr}} Q ${{x}},${{y}} ${{x + rr}},${{y}} L ${{x + w - rr}},${{y}} Q ${{x + w}},${{y}} ${{x + w}},${{y + rr}} L ${{x + w}},${{y + bh}} Z`;
  }}
  if (dir === "down") {{
    return `M ${{x}},${{y}} L ${{x + w}},${{y}} L ${{x + w}},${{y + bh - rr}} Q ${{x + w}},${{y + bh}} ${{x + w - rr}},${{y + bh}} L ${{x + rr}},${{y + bh}} Q ${{x}},${{y + bh}} ${{x}},${{y + bh - rr}} Z`;
  }}
  // right
  return `M ${{x}},${{y}} L ${{x + w - rr}},${{y}} Q ${{x + w}},${{y}} ${{x + w}},${{y + rr}} L ${{x + w}},${{y + bh - rr}} Q ${{x + w}},${{y + bh}} ${{x + w - rr}},${{y + bh}} L ${{x}},${{y + bh}} Z`;
}}

function drawVBar() {{
  renderLegend(SPEC.legend || [], false);
  const W = Math.max(300, svg.clientWidth || stage.clientWidth);
  const H = Math.max(200, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const items = SPEC.items || [];
  if (!items.length) return;

  const hasLine = !!SPEC.line;
  const pad = {{ l: 50, r: hasLine ? 50 : 20, t: 22, b: items.length > 5 ? 46 : 36 }};
  const cw = W - pad.l - pad.r;
  const ch = H - pad.t - pad.b;

  const vals = items.map(d => d.y).filter(v => v !== null && isFinite(v));
  const rawMax = vals.length ? Math.max(...vals, 0) : 1;
  const niceMax = rawMax <= 0 ? 1 : rawMax * (hasLine ? 1.46 : 1.18);
  const ticks = 5;

  for (let i = 0; i <= ticks; i++) {{
    const v = (niceMax / ticks) * i;
    const y = pad.t + ch - (i / ticks) * ch;
    el("line", {{ x1: pad.l, y1: y, x2: W - pad.r, y2: y, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const t = el("text", {{ x: pad.l - 9, y: y + 4, "text-anchor": "end", fill: pal.tick, "font-size": 11 }}, svg);
    t.textContent = fmtTick(v);
  }}

  const slot = cw / items.length;
  const bw = Math.min(72, Math.max(18, slot * 0.62));
  const xCenter = i => pad.l + slot * i + slot / 2;
  const yAt = v => pad.t + ch - (Math.max(0, v) / niceMax) * ch;

  el("line", {{ x1: pad.l, y1: pad.t + ch, x2: W - pad.r, y2: pad.t + ch, stroke: pal.axis, "stroke-width": 1 }}, svg);

  const barNodes = [];
  items.forEach((d, i) => {{
    const cx = xCenter(i);
    const y = d.y === null ? pad.t + ch : yAt(d.y);
    const bh = Math.max(0, pad.t + ch - y);
    const p = el("path", {{
      d: barRectPath(cx - bw / 2, y, bw, bh, 8, "up"),
      fill: d.color || "#5B50A3",
      style: "transition: opacity 0.14s ease;",
      cursor: "pointer"
    }}, svg);
    barNodes.push(p);

    if (d.text) {{
      const inside = hasLine && bh > 28;
      const ty = inside ? y + bh / 2 + 4 : y - 7;
      const t = el("text", {{
        x: cx, y: ty, "text-anchor": "middle",
        fill: inside ? "#FFFFFF" : pal.tick,
        "font-size": inside ? 11.5 : 10.5,
        "font-weight": inside ? 600 : 500,
        "pointer-events": "none"
      }}, svg);
      t.textContent = d.text;
    }}

    const xlbl = el("text", {{
      x: cx, y: pad.t + ch + 18,
      "text-anchor": items.length > 5 ? "end" : "middle",
      fill: pal.label, "font-size": 11.5
    }}, svg);
    if (items.length > 5) xlbl.setAttribute("transform", `rotate(-24 ${{cx}} ${{pad.t + ch + 18}})`);
    xlbl.textContent = truncText(d.label, items.length > 6 ? 16 : 22);

    const hit = el("rect", {{
      x: pad.l + slot * i, y: pad.t, width: slot, height: ch,
      fill: "transparent", cursor: "pointer"
    }}, svg);
    hit.addEventListener("mousemove", (e) => {{
      barNodes.forEach((n, j) => n.setAttribute("opacity", j === i ? "1" : "0.62"));
      showCard(d.card, e.clientX, e.clientY);
    }});
    hit.addEventListener("mouseleave", () => {{
      barNodes.forEach((n) => n.setAttribute("opacity", "1"));
      hideCard();
    }});
  }});

  if (hasLine) {{
    const lVals = items.map(d => d.line_y).filter(v => v !== null && isFinite(v));
    if (lVals.length) {{
      const lMin = Math.min(...lVals);
      const lMax = Math.max(...lVals);
      const span = Math.max(lMax - lMin, 0.8);
      const lo = lMin - span * 1.9;
      const hi = lMax + span * 0.45;
      const lyAt = v => pad.t + ch - ((v - lo) / (hi - lo)) * ch;

      for (let i = 0; i <= 4; i++) {{
        const lv = lo + ((hi - lo) / 4) * i;
        const y = lyAt(lv);
        if (y < pad.t - 4 || y > pad.t + ch + 4) continue;
        const rt = el("text", {{ x: W - pad.r + 8, y: y + 4, "text-anchor": "start", fill: SPEC.line.color || "#E11D48", "font-size": 10.5 }}, svg);
        rt.textContent = `${{lv.toFixed(1)}}%`;
      }}

      const seg = [];
      items.forEach((d, i) => {{
        if (d.line_y !== null && isFinite(d.line_y)) seg.push([xCenter(i), lyAt(d.line_y), d]);
      }});
      if (seg.length > 1) {{
        const ld = seg.map((pt, idx) => `${{idx ? "L" : "M"}} ${{pt[0].toFixed(2)}} ${{pt[1].toFixed(2)}}`).join(" ");
        el("path", {{ d: ld, fill: "none", stroke: SPEC.line.color || "#E11D48", "stroke-width": 2.4, "stroke-linejoin": "round", "pointer-events": "none" }}, svg);
      }}
      seg.forEach(([px, py, d]) => {{
        el("circle", {{ cx: px, cy: py, r: 4.8, fill: SPEC.line.color || "#E11D48", stroke: pal.bg, "stroke-width": 2, "pointer-events": "none" }}, svg);
        if (d.line_text) {{
          const lt = el("text", {{ x: px, y: py - 10, "text-anchor": "middle", fill: SPEC.line.color || "#E11D48", "font-size": 10.5, "font-weight": 600, "pointer-events": "none" }}, svg);
          lt.textContent = d.line_text;
        }}
      }});
    }}
  }}
}}

function drawVBarGrouped() {{
  const series = SPEC.series || [];
  renderLegend(series.map(s => ({{ label: s.name, color: s.color, key: s.name }})), true, (key) => {{
    if (hiddenCats.has(key)) hiddenCats.delete(key); else if (hiddenCats.size < series.length - 1) hiddenCats.add(key);
    draw();
  }});
  const activeSeries = series.filter(s => !hiddenCats.has(s.name));
  const W = Math.max(300, svg.clientWidth || stage.clientWidth);
  const H = Math.max(200, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const cats = SPEC.categories || [];
  if (!cats.length || !activeSeries.length) return;

  const pad = {{ l: 50, r: 20, t: 24, b: 40 }};
  const cw = W - pad.l - pad.r;
  const ch = H - pad.t - pad.b;

  let maxVal = 0;
  activeSeries.forEach(s => s.values.forEach(v => {{ if (v !== null && isFinite(v)) maxVal = Math.max(maxVal, v); }}));
  const niceMax = maxVal <= 0 ? 1 : maxVal * 1.16;

  for (let i = 0; i <= 5; i++) {{
    const v = (niceMax / 5) * i;
    const y = pad.t + ch - (i / 5) * ch;
    el("line", {{ x1: pad.l, y1: y, x2: W - pad.r, y2: y, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const t = el("text", {{ x: pad.l - 9, y: y + 4, "text-anchor": "end", fill: pal.tick, "font-size": 11 }}, svg);
    t.textContent = fmtTick(v);
  }}
  el("line", {{ x1: pad.l, y1: pad.t + ch, x2: W - pad.r, y2: pad.t + ch, stroke: pal.axis, "stroke-width": 1 }}, svg);

  const slot = cw / cats.length;
  const groupW = Math.min(110, slot * 0.72);
  const gap = 6;
  const bw = Math.max(12, (groupW - gap * (activeSeries.length - 1)) / activeSeries.length);
  const yAt = v => pad.t + ch - (Math.max(0, v) / niceMax) * ch;

  const allBars = [];
  cats.forEach((cat, i) => {{
    const gx = pad.l + slot * i + (slot - (bw * activeSeries.length + gap * (activeSeries.length - 1))) / 2;
    activeSeries.forEach((s, si) => {{
      const v = s.values[i];
      if (v === null || !isFinite(v)) return;
      const x = gx + si * (bw + gap);
      const y = yAt(v);
      const bh = Math.max(0, pad.t + ch - y);
      const p = el("path", {{
        d: barRectPath(x, y, bw, bh, 7, "up"),
        fill: s.color, cursor: "pointer",
        style: "transition: opacity 0.14s ease;"
      }}, svg);
      allBars.push({{ node: p, idx: i }});
      if (s.texts && s.texts[i]) {{
        const t = el("text", {{ x: x + bw / 2, y: y - 6, "text-anchor": "middle", fill: pal.tick, "font-size": 10.5, "pointer-events": "none" }}, svg);
        t.textContent = s.texts[i];
      }}
      const card = (s.cards && s.cards[i]) || (SPEC.cards && SPEC.cards[i]);
      if (card) {{
        p.addEventListener("mousemove", (e) => {{
          allBars.forEach(b => b.node.setAttribute("opacity", b.idx === i ? "1" : "0.52"));
          showCard(card, e.clientX, e.clientY);
        }});
        p.addEventListener("mouseleave", () => {{
          allBars.forEach(b => b.node.setAttribute("opacity", "1"));
          hideCard();
        }});
      }}
    }});
    const lbl = el("text", {{ x: pad.l + slot * i + slot / 2, y: pad.t + ch + 18, "text-anchor": "middle", fill: pal.label, "font-size": 12 }}, svg);
    lbl.textContent = truncText(cat, 20);
  }});
}}

function drawVBarDiverging() {{
  renderLegend(SPEC.legend || [], false);
  const W = Math.max(300, svg.clientWidth || stage.clientWidth);
  const H = Math.max(200, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const items = SPEC.items || [];
  if (!items.length) return;

  const pad = {{ l: 52, r: 18, t: 22, b: items.length > 10 ? 50 : 34 }};
  const cw = W - pad.l - pad.r;
  const ch = H - pad.t - pad.b;

  const vals = items.map(d => d.y).filter(v => v !== null && isFinite(v));
  const minRaw = vals.length ? Math.min(...vals, 0) : -1;
  const maxRaw = vals.length ? Math.max(...vals, 0) : 1;
  const padY = Math.max((maxRaw - minRaw) * 0.14, 5);
  const yMin = minRaw < 0 ? minRaw - padY : Math.min(0, minRaw);
  const yMax = maxRaw > 0 ? maxRaw + padY : Math.max(0, maxRaw);
  const yAt = v => pad.t + ch - ((v - yMin) / (yMax - yMin || 1)) * ch;
  const y0 = yAt(0);

  for (let i = 0; i <= 5; i++) {{
    const v = yMin + ((yMax - yMin) / 5) * i;
    const y = yAt(v);
    el("line", {{ x1: pad.l, y1: y, x2: W - pad.r, y2: y, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const t = el("text", {{ x: pad.l - 9, y: y + 4, "text-anchor": "end", fill: pal.tick, "font-size": 10.5 }}, svg);
    t.textContent = `${{fmtTick(v)}}%`;
  }}
  el("line", {{ x1: pad.l, y1: y0, x2: W - pad.r, y2: y0, stroke: pal.spike, "stroke-width": 1.3 }}, svg);

  const slot = cw / items.length;
  const bw = Math.min(34, Math.max(7, slot * 0.66));
  const step = items.length > 16 ? Math.ceil(items.length / 12) : 1;
  const angle = items.length > 10 ? -32 : 0;

  const barNodes = [];
  items.forEach((d, i) => {{
    const cx = pad.l + slot * i + slot / 2;
    let node = null;
    if (d.y === null || !isFinite(d.y)) {{
      node = el("circle", {{ cx, cy: y0, r: 4, fill: pal.bg, stroke: pal.tick, "stroke-width": 1.6 }}, svg);
    }} else if (d.y === 0) {{
      node = el("circle", {{ cx, cy: y0, r: 4, fill: "#5B50A3", stroke: pal.bg, "stroke-width": 1.5 }}, svg);
    }} else if (d.y > 0) {{
      const y = yAt(d.y);
      node = el("path", {{ d: barRectPath(cx - bw / 2, y, bw, Math.max(1.5, y0 - y), 5, "up"), fill: d.color || "#a29bfe", stroke: d.stroke || "#a29bfe", "stroke-width": 0.7 }}, svg);
    }} else {{
      const y = yAt(d.y);
      node = el("path", {{ d: barRectPath(cx - bw / 2, y0, bw, Math.max(1.5, y - y0), 5, "down"), fill: d.color || "#6c5ce7", stroke: d.stroke || "#6c5ce7", "stroke-width": 0.7 }}, svg);
    }}
    barNodes.push(node);

    if (items.length <= 12 && d.y !== null && isFinite(d.y)) {{
      const ty = d.y >= 0 ? yAt(d.y) - 6 : yAt(d.y) + 13;
      const t = el("text", {{ x: cx, y: ty, "text-anchor": "middle", fill: pal.tick, "font-size": 9.8, "pointer-events": "none" }}, svg);
      t.textContent = `${{d.y > 0 ? "+" : ""}}${{d.y.toFixed(1)}}%`;
    }}

    if (i % step === 0 || i === items.length - 1) {{
      const lx = cx, ly = pad.t + ch + 18;
      const xl = el("text", {{ x: lx, y: ly, "text-anchor": angle ? "end" : "middle", fill: pal.tick, "font-size": 10.5 }}, svg);
      if (angle) xl.setAttribute("transform", `rotate(${{angle}} ${{lx}} ${{ly}})`);
      xl.textContent = d.label;
    }}

    const hit = el("rect", {{ x: pad.l + slot * i, y: pad.t, width: slot, height: ch, fill: "transparent", cursor: "pointer" }}, svg);
    hit.addEventListener("mousemove", (e) => {{
      barNodes.forEach((n, j) => n.setAttribute("opacity", j === i ? "1" : "0.55"));
      showCard(d.card, e.clientX, e.clientY);
    }});
    hit.addEventListener("mouseleave", () => {{
      barNodes.forEach((n) => n.setAttribute("opacity", "1"));
      hideCard();
    }});
  }});
}}

function drawHBar() {{
  renderLegend([], false);
  const W = Math.max(320, svg.clientWidth || stage.clientWidth);
  const H = Math.max(180, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const items = SPEC.items || [];
  if (!items.length) return;

  const maxLabelLen = Math.max(...items.map(d => String(d.label || "").length), 8);
  const leftPad = Math.min(205, Math.max(108, maxLabelLen * 6.9 + 18));
  const maxTextLen = Math.max(...items.map(d => String(d.text || "").length), 4);
  const rightPad = Math.min(110, Math.max(56, maxTextLen * 6.8 + 16));
  const pad = {{ l: leftPad, r: rightPad, t: 10, b: 30 }};
  const cw = Math.max(60, W - pad.l - pad.r);
  const ch = Math.max(60, H - pad.t - pad.b);

  const vals = items.map(d => d.x).filter(v => v !== null && isFinite(v));
  const maxX = vals.length ? Math.max(...vals, 0) : 1;
  const niceMax = maxX <= 0 ? 1 : maxX * 1.12;

  for (let i = 0; i <= 4; i++) {{
    const v = (niceMax / 4) * i;
    const x = pad.l + (i / 4) * cw;
    el("line", {{ x1: x, y1: pad.t, x2: x, y2: pad.t + ch, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const t = el("text", {{ x, y: pad.t + ch + 18, "text-anchor": "middle", fill: pal.tick, "font-size": 10.5 }}, svg);
    t.textContent = fmtTick(v);
  }}
  el("line", {{ x1: pad.l, y1: pad.t, x2: pad.l, y2: pad.t + ch, stroke: pal.axis, "stroke-width": 1 }}, svg);

  const slot = ch / items.length;
  const bh = Math.min(28, Math.max(12, slot * 0.64));
  const nodes = [];
  items.forEach((d, i) => {{
    const cy = pad.t + slot * i + slot / 2;
    const bw = d.x === null || !isFinite(d.x) ? 0 : Math.max(0, (d.x / niceMax) * cw);
    const p = el("path", {{
      d: barRectPath(pad.l, cy - bh / 2, bw, bh, 7, "right"),
      fill: d.color || "#5B50A3",
      style: "transition: opacity 0.14s ease;"
    }}, svg);
    nodes.push(p);

    const lbl = el("text", {{
      x: pad.l - 10, y: cy + 4, "text-anchor": "end",
      fill: pal.label, "font-size": 11.5
    }}, svg);
    lbl.textContent = truncText(d.label, Math.max(12, Math.floor((leftPad - 18) / 6.7)));

    if (d.text) {{
      const vt = el("text", {{
        x: pad.l + bw + 7, y: cy + 4, "text-anchor": "start",
        fill: pal.tick, "font-size": 10.8, "pointer-events": "none"
      }}, svg);
      vt.textContent = d.text;
    }}

    const hit = el("rect", {{ x: 0, y: pad.t + slot * i, width: W, height: slot, fill: "transparent", cursor: "pointer" }}, svg);
    hit.addEventListener("mousemove", (e) => {{
      nodes.forEach((n, j) => n.setAttribute("opacity", j === i ? "1" : "0.52"));
      showCard(d.card, e.clientX, e.clientY);
    }});
    hit.addEventListener("mouseleave", () => {{
      nodes.forEach((n) => n.setAttribute("opacity", "1"));
      hideCard();
    }});
  }});
}}

function drawHBarGrouped() {{
  const series = SPEC.series || [];
  renderLegend(series.map(s => ({{ label: s.name, color: s.color, key: s.name }})), true, (key) => {{
    if (hiddenCats.has(key)) hiddenCats.delete(key); else if (hiddenCats.size < series.length - 1) hiddenCats.add(key);
    draw();
  }});
  const activeSeries = series.filter(s => !hiddenCats.has(s.name));
  const W = Math.max(320, svg.clientWidth || stage.clientWidth);
  const H = Math.max(180, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const cats = SPEC.categories || [];
  if (!cats.length || !activeSeries.length) return;

  const maxLabelLen = Math.max(...cats.map(c => String(c || "").length), 8);
  const leftPad = Math.min(205, Math.max(106, maxLabelLen * 6.9 + 18));
  const pad = {{ l: leftPad, r: 58, t: 10, b: 30 }};
  const cw = Math.max(60, W - pad.l - pad.r);
  const ch = Math.max(60, H - pad.t - pad.b);

  let maxX = 0;
  activeSeries.forEach(s => s.values.forEach(v => {{ if (v !== null && isFinite(v)) maxX = Math.max(maxX, v); }}));
  const niceMax = maxX <= 0 ? 1 : maxX * 1.14;

  for (let i = 0; i <= 4; i++) {{
    const v = (niceMax / 4) * i;
    const x = pad.l + (i / 4) * cw;
    el("line", {{ x1: x, y1: pad.t, x2: x, y2: pad.t + ch, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const t = el("text", {{ x, y: pad.t + ch + 18, "text-anchor": "middle", fill: pal.tick, "font-size": 10.5 }}, svg);
    t.textContent = fmtTick(v);
  }}
  el("line", {{ x1: pad.l, y1: pad.t, x2: pad.l, y2: pad.t + ch, stroke: pal.axis, "stroke-width": 1 }}, svg);

  const slot = ch / cats.length;
  const gap = 3;
  const groupH = Math.min(34, Math.max(16, slot * 0.72));
  const bh = Math.max(6, (groupH - gap * (activeSeries.length - 1)) / activeSeries.length);
  const nodes = [];

  cats.forEach((cat, i) => {{
    const gy = pad.t + slot * i + (slot - (bh * activeSeries.length + gap * (activeSeries.length - 1))) / 2;
    const cy = pad.t + slot * i + slot / 2;

    const lbl = el("text", {{
      x: pad.l - 10, y: cy + 4, "text-anchor": "end",
      fill: pal.label, "font-size": 11.3
    }}, svg);
    lbl.textContent = truncText(cat, Math.max(12, Math.floor((leftPad - 18) / 6.7)));

    activeSeries.forEach((s, si) => {{
      const v = s.values[i];
      if (v === null || !isFinite(v)) return;
      const bw = Math.max(0, (v / niceMax) * cw);
      const y = gy + si * (bh + gap);
      const p = el("path", {{
        d: barRectPath(pad.l, y, bw, bh, 5, "right"),
        fill: s.color, style: "transition: opacity 0.14s ease;"
      }}, svg);
      nodes.push({{ node: p, idx: i }});
      if (s.texts && s.texts[i] && bh >= 10) {{
        const vt = el("text", {{ x: pad.l + bw + 6, y: y + bh / 2 + 3.5, "text-anchor": "start", fill: pal.tick, "font-size": 9.8, "pointer-events": "none" }}, svg);
        vt.textContent = s.texts[i];
      }}
    }});

    const card = SPEC.cards && SPEC.cards[i];
    if (card) {{
      const hit = el("rect", {{ x: 0, y: pad.t + slot * i, width: W, height: slot, fill: "transparent", cursor: "pointer" }}, svg);
      hit.addEventListener("mousemove", (e) => {{
        nodes.forEach(n => n.node.setAttribute("opacity", n.idx === i ? "1" : "0.45"));
        showCard(card, e.clientX, e.clientY);
      }});
      hit.addEventListener("mouseleave", () => {{
        nodes.forEach(n => n.node.setAttribute("opacity", "1"));
        hideCard();
      }});
    }}
  }});
}}

function drawBubble() {{
  const cats = SPEC.categories || [];
  renderLegend(cats.map(c => ({{ label: c.name, color: c.color, key: c.name }})), true, (key) => {{
    if (hiddenCats.has(key)) hiddenCats.delete(key); else if (hiddenCats.size < cats.length - 1) hiddenCats.add(key);
    draw();
  }});
  const W = Math.max(320, svg.clientWidth || stage.clientWidth);
  const H = Math.max(240, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const pts = (SPEC.points || []).filter(p => !hiddenCats.has(p.category));
  if (!pts.length) return;

  const pad = {{ l: 54, r: 26, t: 24, b: 44 }};
  const cw = W - pad.l - pad.r;
  const ch = H - pad.t - pad.b;

  const allX = (SPEC.points || []).map(p => p.x);
  const allY = (SPEC.points || []).map(p => p.y);
  const xMinRaw = Math.min(...allX), xMaxRaw = Math.max(...allX);
  const yMinRaw = Math.min(...allY), yMaxRaw = Math.max(...allY);
  const xPad = Math.max((xMaxRaw - xMinRaw) * 0.08, 10);
  const yPad = Math.max((yMaxRaw - yMinRaw) * 0.18, 0.5);
  const xMin = Math.max(0, xMinRaw - xPad), xMax = xMaxRaw + xPad;
  const yMin = yMinRaw - yPad, yMax = yMaxRaw + yPad;

  const xAt = v => pad.l + ((v - xMin) / (xMax - xMin || 1)) * cw;
  const yAt = v => pad.t + ch - ((v - yMin) / (yMax - yMin || 1)) * ch;

  for (let i = 0; i <= 5; i++) {{
    const xv = xMin + ((xMax - xMin) / 5) * i;
    const x = xAt(xv);
    el("line", {{ x1: x, y1: pad.t, x2: x, y2: pad.t + ch, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const xt = el("text", {{ x, y: pad.t + ch + 18, "text-anchor": "middle", fill: pal.tick, "font-size": 10.5 }}, svg);
    xt.textContent = Math.round(xv).toLocaleString();
  }}
  for (let i = 0; i <= 5; i++) {{
    const yv = yMin + ((yMax - yMin) / 5) * i;
    const y = yAt(yv);
    el("line", {{ x1: pad.l, y1: y, x2: W - pad.r, y2: y, stroke: pal.grid, "stroke-width": 1 }}, svg);
    const yt = el("text", {{ x: pad.l - 9, y: y + 4, "text-anchor": "end", fill: pal.tick, "font-size": 10.5 }}, svg);
    yt.textContent = `${{yv.toFixed(1)}}%`;
  }}

  const xTitle = el("text", {{ x: pad.l + cw / 2, y: pad.t + ch + 36, "text-anchor": "middle", fill: pal.text_muted, "font-size": 11 }}, svg);
  xTitle.textContent = SPEC.xTitle || "Units Sold";

  // Median crosshairs
  if (SPEC.medianX !== null && SPEC.medianX !== undefined && isFinite(SPEC.medianX)) {{
    const mx = xAt(SPEC.medianX);
    el("line", {{ x1: mx, y1: pad.t, x2: mx, y2: pad.t + ch, stroke: pal.spike, "stroke-width": 1.2, "stroke-dasharray": "4 4" }}, svg);
    const ml = el("text", {{ x: mx + 4, y: pad.t - 6, fill: pal.tick, "font-size": 10 }}, svg);
    ml.textContent = `Median Qty: ${{Math.round(SPEC.medianX).toLocaleString()}}`;
  }}
  if (SPEC.medianY !== null && SPEC.medianY !== undefined && isFinite(SPEC.medianY)) {{
    const my = yAt(SPEC.medianY);
    el("line", {{ x1: pad.l, y1: my, x2: W - pad.r, y2: my, stroke: pal.spike, "stroke-width": 1.2, "stroke-dasharray": "4 4" }}, svg);
    const ml = el("text", {{ x: W - pad.r - 4, y: my - 5, "text-anchor": "end", fill: pal.tick, "font-size": 10 }}, svg);
    ml.textContent = `Median Margin: ${{SPEC.medianY.toFixed(2)}}%`;
  }}

  // Conditional thresholds
  if (yMinRaw < 0 && 0 >= yMin && 0 <= yMax) {{
    const zy = yAt(0);
    el("line", {{ x1: pad.l, y1: zy, x2: W - pad.r, y2: zy, stroke: "#B42318", "stroke-width": 1.2, "stroke-dasharray": "3 3" }}, svg);
  }} else if (yMinRaw < 10 && 10 >= yMin && 10 <= yMax) {{
    const ty = yAt(10);
    el("line", {{ x1: pad.l, y1: ty, x2: W - pad.r, y2: ty, stroke: "#D97706", "stroke-width": 1.2, "stroke-dasharray": "3 3" }}, svg);
  }}

  // Quadrant hint labels
  const qStyle = {{ fill: pal.tick, "font-size": 9.8, opacity: 0.72, "pointer-events": "none" }};
  const q1 = el("text", {{ x: pad.l + 8, y: pad.t + 14, ...qStyle }}, svg); q1.textContent = "Low Vol • High Margin";
  const q2 = el("text", {{ x: W - pad.r - 8, y: pad.t + 14, "text-anchor": "end", ...qStyle }}, svg); q2.textContent = "Stars (High Vol • High Margin)";
  const q3 = el("text", {{ x: pad.l + 8, y: pad.t + ch - 8, ...qStyle }}, svg); q3.textContent = "Review (Low Vol • Low Margin)";
  const q4 = el("text", {{ x: W - pad.r - 8, y: pad.t + ch - 8, "text-anchor": "end", ...qStyle }}, svg); q4.textContent = "Volume Drivers (Low Margin)";

  const maxRev = Math.max(...(SPEC.points || []).map(p => Math.max(0, p.size || 0)), 1);
  const sortedPts = [...pts].sort((a, b) => (b.size || 0) - (a.size || 0));
  const circles = [];
  sortedPts.forEach((p, idx) => {{
    const r = Math.max(5.5, Math.min(26, Math.sqrt(Math.max(0, p.size || 0) / maxRev) * 26));
    const c = el("circle", {{
      cx: xAt(p.x), cy: yAt(p.y), r,
      fill: p.color || "#5B50A3", "fill-opacity": 0.72,
      stroke: pal.bg, "stroke-width": 1.3, cursor: "pointer",
      style: "transition: fill-opacity 0.14s ease, stroke-width 0.14s ease;"
    }}, svg);
    circles.push(c);
    c.addEventListener("mousemove", (e) => {{
      circles.forEach((o, j) => {{
        o.setAttribute("fill-opacity", j === idx ? "0.96" : "0.28");
        o.setAttribute("stroke-width", j === idx ? "2.4" : "1.1");
      }});
      showCard(p.card, e.clientX, e.clientY);
    }});
    c.addEventListener("mouseleave", () => {{
      circles.forEach((o) => {{
        o.setAttribute("fill-opacity", "0.72");
        o.setAttribute("stroke-width", "1.3");
      }});
      hideCard();
    }});
  }});
}}

function drawHeatmap() {{
  renderLegend([], false);
  const W = Math.max(320, svg.clientWidth || stage.clientWidth);
  const H = Math.max(200, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  const rows = SPEC.rows || [];
  const cols = SPEC.cols || [];
  const matrix = SPEC.matrix || [];
  const texts = SPEC.texts || [];
  const cards = SPEC.cards || [];
  if (!rows.length || !cols.length) return;

  const maxRowLen = Math.max(...rows.map(r => String(r).length), 6);
  const leftPad = Math.min(130, Math.max(88, maxRowLen * 7.6 + 20));
  const pad = {{ l: leftPad, r: 68, t: 10, b: 36 }};
  const cw = Math.max(80, W - pad.l - pad.r);
  const ch = Math.max(80, H - pad.t - pad.b);

  let minV = Infinity, maxV = -Infinity;
  matrix.forEach(r => r.forEach(v => {{ if (v !== null && isFinite(v)) {{ minV = Math.min(minV, v); maxV = Math.max(maxV, v); }} }}));
  if (!isFinite(minV)) {{ minV = 0; maxV = 1; }}
  const span = Math.max(maxV - minV, 1e-9);

  function cellColor(t) {{
    if (t < 0.5) return lerpHex(pal.heat_low, pal.heat_mid, t * 2);
    return lerpHex(pal.heat_mid, pal.heat_high, (t - 0.5) * 2);
  }}

  const cellW = cw / cols.length;
  const cellH = ch / rows.length;
  const gap = 3;
  const rects = [];

  rows.forEach((rName, ri) => {{
    const rl = el("text", {{ x: pad.l - 12, y: pad.t + ri * cellH + cellH / 2 + 4, "text-anchor": "end", fill: pal.label, "font-size": 12 }}, svg);
    rl.textContent = rName;
    cols.forEach((cName, ci) => {{
      const v = (matrix[ri] || [])[ci];
      const t = v === null || !isFinite(v) ? 0 : (v - minV) / span;
      const x = pad.l + ci * cellW + gap / 2;
      const y = pad.t + ri * cellH + gap / 2;
      const w = Math.max(4, cellW - gap);
      const hh = Math.max(4, cellH - gap);
      const rect = el("rect", {{
        x, y, width: w, height: hh, rx: 6,
        fill: cellColor(t), cursor: "pointer",
        stroke: "transparent", "stroke-width": 2,
        style: "transition: stroke 0.12s ease, opacity 0.12s ease;"
      }}, svg);
      rects.push(rect);
      const txt = (texts[ri] || [])[ci] || "";
      if (txt) {{
        const tl = el("text", {{
          x: x + w / 2, y: y + hh / 2 + 4.5, "text-anchor": "middle",
          fill: t > 0.42 ? pal.heat_text_high : pal.heat_text_low,
          "font-size": 12, "font-weight": 600, "pointer-events": "none"
        }}, svg);
        tl.textContent = txt;
      }}
      const card = (cards[ri] || [])[ci];
      if (card) {{
        rect.addEventListener("mousemove", (e) => {{
          rects.forEach(o => o.setAttribute("opacity", o === rect ? "1" : "0.78"));
          rect.setAttribute("stroke", pal.title);
          showCard(card, e.clientX, e.clientY);
        }});
        rect.addEventListener("mouseleave", () => {{
          rects.forEach(o => o.setAttribute("opacity", "1"));
          rect.setAttribute("stroke", "transparent");
          hideCard();
        }});
      }}
    }});
  }});

  cols.forEach((cName, ci) => {{
    const cl = el("text", {{ x: pad.l + ci * cellW + cellW / 2, y: pad.t + ch + 20, "text-anchor": "middle", fill: pal.label, "font-size": 12 }}, svg);
    cl.textContent = truncText(cName, 16);
  }});

  // Colorbar
  const cbX = W - pad.r + 18, cbY = pad.t + 16, cbW = 12, cbH = Math.max(60, ch - 28);
  const defs = el("defs", null, svg);
  const cg = el("linearGradient", {{ id: "hmGrad", x1: 0, y1: 1, x2: 0, y2: 0 }}, defs);
  el("stop", {{ offset: 0, "stop-color": pal.heat_low }}, cg);
  el("stop", {{ offset: 0.5, "stop-color": pal.heat_mid }}, cg);
  el("stop", {{ offset: 1, "stop-color": pal.heat_high }}, cg);
  el("rect", {{ x: cbX, y: cbY, width: cbW, height: cbH, rx: 4, fill: "url(#hmGrad)" }}, svg);
  const cbTitle = el("text", {{ x: cbX + cbW / 2, y: cbY - 6, "text-anchor": "middle", fill: pal.tick, "font-size": 9.5 }}, svg);
  cbTitle.textContent = SPEC.unitShort || "";
  const cbTop = el("text", {{ x: cbX + cbW + 6, y: cbY + 7, fill: pal.tick, "font-size": 10 }}, svg);
  cbTop.textContent = fmtTick(maxV);
  const cbBot = el("text", {{ x: cbX + cbW + 6, y: cbY + cbH, fill: pal.tick, "font-size": 10 }}, svg);
  cbBot.textContent = fmtTick(minV);
}}

function drawDonut() {{
  renderLegend([], false);
  donutSide.style.display = "flex";
  donutSide.innerHTML = "";
  const allItems = SPEC.items || [];
  const active = allItems.filter(it => !hiddenCats.has(it.label) && (it.value || 0) > 0);
  const total = active.reduce((acc, it) => acc + (it.value || 0), 0);

  allItems.forEach((it) => {{
    const row = h("div", "d-leg" + (hiddenCats.has(it.label) ? " off" : ""), null, donutSide);
    const l = h("div", "d-leg-l", null, row);
    const dot = h("span", "d-leg-dot", null, l);
    dot.style.background = it.color;
    h("span", "d-leg-name", it.label, l);
    h("span", "d-leg-pct", it.pctText || "", row);
    row.addEventListener("click", () => {{
      if (hiddenCats.has(it.label)) hiddenCats.delete(it.label);
      else if (allItems.length - hiddenCats.size > 1) hiddenCats.add(it.label);
      draw();
    }});
  }});

  const W = Math.max(180, svg.clientWidth || stage.clientWidth * 0.58);
  const H = Math.max(180, svg.clientHeight || stage.clientHeight);
  svg.setAttribute("viewBox", `0 0 ${{W}} ${{H}}`);
  svg.innerHTML = "";
  if (!total) return;

  const cx = W / 2, cy = H / 2;
  const rOut = Math.min(W, H) * 0.43;
  const rIn = rOut * 0.62;
  let angle = -Math.PI / 2;

  function arcPath(a0, a1, r1, r2) {{
    if (a1 - a0 >= Math.PI * 2 - 0.001) {{
      const mid = a0 + Math.PI;
      return arcPath(a0, mid, r1, r2) + " " + arcPath(mid, a1, r1, r2);
    }}
    const large = (a1 - a0) > Math.PI ? 1 : 0;
    const x0 = cx + r2 * Math.cos(a0), y0 = cy + r2 * Math.sin(a0);
    const x1 = cx + r2 * Math.cos(a1), y1 = cy + r2 * Math.sin(a1);
    const x2 = cx + r1 * Math.cos(a1), y2 = cy + r1 * Math.sin(a1);
    const x3 = cx + r1 * Math.cos(a0), y3 = cy + r1 * Math.sin(a0);
    return `M ${{x0.toFixed(2)}} ${{y0.toFixed(2)}} A ${{r2.toFixed(2)}} ${{r2.toFixed(2)}} 0 ${{large}} 1 ${{x1.toFixed(2)}} ${{y1.toFixed(2)}} L ${{x2.toFixed(2)}} ${{y2.toFixed(2)}} A ${{r1.toFixed(2)}} ${{r1.toFixed(2)}} 0 ${{large}} 0 ${{x3.toFixed(2)}} ${{y3.toFixed(2)}} Z`;
  }}

  const slices = [];
  active.forEach((it, idx) => {{
    const frac = (it.value || 0) / total;
    const a0 = angle;
    const a1 = angle + frac * Math.PI * 2;
    const mid = (a0 + a1) / 2;
    angle = a1;
    const p = el("path", {{
      d: arcPath(a0, a1, rIn, rOut),
      fill: it.color,
      stroke: pal.bg,
      "stroke-width": 2.4,
      cursor: "pointer",
      style: "transition: transform 0.16s ease, opacity 0.14s ease;"
    }}, svg);
    slices.push(p);

    if (frac >= 0.09) {{
      const lr = (rIn + rOut) / 2;
      const lt = el("text", {{
        x: cx + lr * Math.cos(mid), y: cy + lr * Math.sin(mid) + 4,
        "text-anchor": "middle", fill: "#FFFFFF",
        "font-size": 11.5, "font-weight": 700, "pointer-events": "none"
      }}, svg);
      lt.textContent = `${{(frac * 100).toFixed(1)}}%`;
    }}

    p.addEventListener("mousemove", (e) => {{
      const dx = Math.cos(mid) * 6, dy = Math.sin(mid) * 6;
      slices.forEach((o, j) => {{
        o.setAttribute("opacity", j === idx ? "1" : "0.52");
        o.style.transform = j === idx ? `translate(${{dx.toFixed(1)}}px, ${{dy.toFixed(1)}}px)` : "";
      }});
      showCard(it.card, e.clientX, e.clientY);
    }});
    p.addEventListener("mouseleave", () => {{
      slices.forEach((o) => {{
        o.setAttribute("opacity", "1");
        o.style.transform = "";
      }});
      hideCard();
    }});
  }});

  // Centered total label
  const totalText = SPEC.centerValue || "";
  const unitText = SPEC.centerUnit || "";
  const cv = el("text", {{ x: cx, y: cy - 2, "text-anchor": "middle", fill: pal.text_main, "font-size": 21, "font-weight": 700, "pointer-events": "none" }}, svg);
  cv.textContent = totalText;
  const cu = el("text", {{ x: cx, y: cy + 16, "text-anchor": "middle", fill: pal.tick, "font-size": 11, "pointer-events": "none" }}, svg);
  cu.textContent = unitText;
}}

function draw() {{
  donutSide.style.display = "none";
  if (SPEC.type === "vbar") drawVBar();
  else if (SPEC.type === "vbar_grouped") drawVBarGrouped();
  else if (SPEC.type === "vbar_diverging") drawVBarDiverging();
  else if (SPEC.type === "hbar") drawHBar();
  else if (SPEC.type === "hbar_grouped") drawHBarGrouped();
  else if (SPEC.type === "bubble") drawBubble();
  else if (SPEC.type === "heatmap") drawHeatmap();
  else if (SPEC.type === "donut") drawDonut();
}}

draw();
new ResizeObserver(draw).observe(wrap);
</script>
</body>
</html>"""


def render_rich_chart(spec: dict[str, Any], *, height: int = 400) -> None:
    """Render an offline interactive SVG chart with a compact floating HTML card."""
    html_doc = _build_rich_chart_html(spec, height=height)
    components.html(html_doc, height=height + 4, scrolling=False)
