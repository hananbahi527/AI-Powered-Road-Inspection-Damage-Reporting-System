"""Matab — the dashboard that ties the MVP together.

Run it locally:

    streamlit run app.py

What it does, in order:
  1. the visitor uploads a road photo (no account, no login);
  2. the YOLO detector from app/detection finds the damage and the page shows
     the annotated photo, one plain sentence, and a table of what was found;
  3. the visitor types the location by hand; the coordinates are validated
     before anything is written (issue #2);
  4. the report is saved through database.py (issue #5);
  5. the same report appears on the specialists' map (issue #3), and a nearby
     report with the same damage type is flagged as a possible duplicate for
     human review (issue #4) — nothing is ever merged or deleted;
  6. specialists are notified through the channels switched on in config.py.
     The dashboard channel needs no setup; Telegram and email are off by
     default. A notification that fails never blocks or undoes the save.

Language: English is the default and Arabic is one click away in the sidebar.
Every user-facing string lives in app/i18n.py, and switching re-renders the
whole page in that language (LTR for English, RTL for Arabic). Damage class
names are model output and stay as the detector reports them.

Presentation: this file also carries the design system (the CSS block below and
the small HTML builders). It is styling only: detection, storage, the duplicate
rule, notifications and the map are untouched, and every behaviour still goes
through the same functions as before.

Storage note: the SQLite file is local. Reports survive closing and restarting
the app on your machine. A hosted platform with an ephemeral disk (Streamlit
Community Cloud) starts empty again when the server is replaced; the page says
so instead of pretending otherwise.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from html import escape
from pathlib import Path

import streamlit as st

import folium

import config
from app.detection import DetectionError, detect_road_damage
from app import geolocate
from app.detection.detector import ImageInputError, ModelLoadError, ModelWeightsError
from app.i18n import DEFAULT_LANGUAGE, LANGUAGES, is_rtl, t
from app.notifications import notify_new_report, specialists_prepared
from app.reporting import logic
from app.reporting.defects_view import render_defects

# Where the pick map opens before anything is chosen, and how close it starts.
PICK_MAP_CENTER = (30.0444, 31.2357)
PICK_MAP_ZOOM = 12

# Access code for the Specialists page. Change the default here, or set
# MATAB_SPECIALISTS_CODE in the environment, to give the team a different code.
SPECIALISTS_CODE = os.environ.get("MATAB_SPECIALISTS_CODE", "matab2026")


def _access_code() -> str:
    """The team's code: Secrets first, then the environment, then the demo fallback.

    A missing secrets file must never lock the team out during the demo, so every
    lookup failure falls back to the value above.
    """
    try:
        secret = st.secrets.get("MATAB_SPECIALISTS_CODE")
    except Exception:
        secret = None
    return str(secret or SPECIALISTS_CODE)

try:  # issue #5 storage module; kept optional so the page still runs without it
    import database

    DATABASE_IMPORT_ERROR = ""
except Exception as exc:  # ImportError, or a broken module must not blank the page
    database = None
    DATABASE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

DATA_DIR = Path(os.environ.get("MATAB_DATA_DIR", "data"))
IMAGES_DIR = DATA_DIR / "reports" / "images"
ANNOTATED_DIR = DATA_DIR / "detections"
MODELS_DIR = Path("models")

st.set_page_config(page_title="Matab", page_icon="🕳️", layout="wide")


# --- Design system -------------------------------------------------------
# One accent, one neutral ramp, one radius. Everything else is spacing.
BASE_CSS = """
@import url("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Sans+Arabic:wght@400;500;600;700&display=swap");

:root{
  /* warm dark palette: #20212B canvas, #2D4354 panels, #FED7A5 ink, #9E6752 accent,
     #73766A muted, #534145 lines. Text tones below are derived from #FED7A5 and
     #73766A because #73766A alone reaches only 2.2:1 on #2D4354. */
  --mt-ink:#FED7A5; --mt-ink-2:#E2C499; --mt-ink-3:#BFAB8A;
  --mt-line:#534145; --mt-line-soft:rgba(254,215,165,.13);
  --mt-canvas:#20212B; --mt-surface:#2D4354; --mt-surface-2:#283746;
  --mt-accent:#9E6752; --mt-accent-deep:#785246; --mt-accent-soft:#554A53;
  --mt-ok:#2C4A3C; --mt-ok-soft:#2C4A3C;
  --mt-warn:#4A3A28; --mt-warn-soft:#4A3A28;
  --mt-danger:#4A2C30;
  --mt-radius:14px; --mt-radius-sm:10px;
  --mt-shadow:0 1px 2px rgba(0,0,0,.35);
  --mt-mono:"SFMono-Regular",ui-monospace,"DejaVu Sans Mono",Menlo,Consolas,monospace;
}

/* --- chrome: no menu, no footer, no deploy button, no rainbow bar --- */
#MainMenu, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stDecoration"], [data-testid="stStatusWidget"],
[data-testid="stAppDeployButton"], .stDeployButton, footer,
[data-testid="stElementToolbar"], [data-testid="stHeaderActionElements"]{ display:none !important; }
[data-testid="stSidebarCollapsedControl"]{ display:flex !important; }

/* --- type --- */
[data-testid="stAppViewContainer"] :is(h1,h2,h3,h4,h5,h6,p,span,div,label,li,a,button,input,
textarea,select,small,strong,em,b,td,th,summary,figcaption,time,code){
  font-family:"Inter","Noto Sans Arabic",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif !important;
  -webkit-font-smoothing:antialiased;
  text-rendering:optimizeLegibility;
}
[data-testid="stAppViewContainer"] :is([data-testid="stIconMaterial"],.material-symbols-rounded){
  font-family:"Material Symbols Rounded" !important;
}
[data-testid="stAppViewContainer"] :is(code,.mt-box,.mt-table td.mt-box){ font-family:var(--mt-mono) !important; }
/* The page canvas is the palette card's own gradient: warm mauve-brown at the top,
   warming through terracotta, sand and cream at the middle, cooling to blue-grey at
   the bottom. Fixed to the viewport so the bands stay soft and never band hard as
   the page grows. Cards, panels and tables stay solid --mt-surface on top of it. */
[data-testid="stAppViewContainer"]{
  background-color:var(--mt-canvas);
  background-image:linear-gradient(180deg,
    #554246 0%,
    #5F4747 5%,
    #6A4C4A 10%,
    #78534B 15%,
    #81594F 20%,
    #8F6050 25%,
    #9A6553 30%,
    #AE7B60 35%,
    #C89777 40%,
    #DFB48A 45%,
    #F7CEA0 50%,
    #E8C79C 55%,
    #C9B18D 60%,
    #A99B80 65%,
    #8B8673 70%,
    #717469 75%,
    #636965 80%,
    #566061 85%,
    #47565D 90%,
    #3A4C58 95%,
    #2E4354 100%);
  background-repeat:no-repeat;
  background-attachment:fixed;
  background-size:100% 100%;
}
[data-testid="stMainBlockContainer"]{ max-width:1240px; padding:2.5rem 2.5rem 5rem; margin:0 auto; }
[data-testid="stMainBlockContainer"] h1{
  font-size:2.15rem; line-height:1.22; font-weight:650; letter-spacing:-.025em;
  color:var(--mt-ink); padding:0; margin:0 0 .15rem;
}
[data-testid="stMainBlockContainer"] h2{ font-size:1.15rem; font-weight:600; letter-spacing:-.01em; color:var(--mt-ink); }
[data-testid="stMainBlockContainer"] h3{ font-size:1rem; font-weight:600; color:var(--mt-ink); }
[data-testid="stHeading"]{ padding:0 !important; margin:0 !important; }
[data-testid="stMarkdownContainer"] p{ color:var(--mt-ink-2); font-size:.95rem; line-height:1.65; }
[data-testid="stCaptionContainer"] p{ color:var(--mt-ink-3); font-size:.82rem; line-height:1.55; }

/* --- page wrappers: the citizen page reads as a form, the board as a board --- */
.st-key-page-report{ max-width:900px; margin:0 auto; gap:1.15rem !important; }
.st-key-page-specialists{ max-width:100%; gap:1.15rem !important; }

/* --- sidebar --- */
[data-testid="stSidebar"]{ background:var(--mt-surface); border-right:1px solid var(--mt-line); }
[data-testid="stSidebarHeader"]{ padding:.5rem .75rem 0; height:auto; }
[data-testid="stSidebarUserContent"]{ padding:1.1rem 1.15rem 2rem; }
[data-testid="stSidebarUserContent"] [data-testid="stWidgetLabel"] p{
  font-size:.7rem; font-weight:600; letter-spacing:.1em; text-transform:uppercase;
  color:var(--mt-ink-3); margin:0 0 .1rem;
}
[data-testid="stSidebarUserContent"] [data-testid="stRadioGroup"]{ gap:.1rem; }
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"]{
  padding:.46rem .6rem; border-radius:9px; margin:0; transition:background .12s ease;
}
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"]:hover{ background:var(--mt-line-soft); }
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"] > div > div:first-child{ display:none; }
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"] p{
  font-size:.9rem; font-weight:500; color:var(--mt-ink-2); margin:0;
}
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"][data-selected="true"]{
  background:var(--mt-accent-soft);
}
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"][data-selected="true"] p{
  color:var(--mt-ink); font-weight:600;
}
[data-testid="stSidebarUserContent"] hr{ margin:.9rem 0; border-color:var(--mt-line); }

/* --- brand --- */
.mt-brand{ display:flex; align-items:center; gap:.65rem; padding:.15rem .35rem .35rem; }
.mt-brand svg{ flex:none; border-radius:9px; }
.mt-brand-name{ display:block; font-size:1.02rem; font-weight:650; letter-spacing:-.01em; color:var(--mt-ink); line-height:1.25; }
.mt-brand-sub{ display:block; font-size:.76rem; color:var(--mt-ink-3); line-height:1.35; }

/* --- hero --- */
.st-key-hero{
  background:linear-gradient(180deg,#31465A 0%,#2D4354 100%);
  border:1px solid var(--mt-line); border-radius:18px;
  padding:1.9rem 2rem 1.7rem; box-shadow:var(--mt-shadow); gap:.5rem !important;
}
.mt-eyebrow{
  display:flex; width:fit-content; margin-inline-end:auto;
  align-items:center; gap:.45rem; text-align:start;
  font-size:.72rem; font-weight:600; letter-spacing:.11em; text-transform:uppercase;
  color:var(--mt-ink);
}
.mt-eyebrow .mt-dot{ width:6px; height:6px; border-radius:50%; background:var(--mt-accent); display:inline-block; }
.mt-lede{ font-size:1.02rem !important; line-height:1.6 !important; color:var(--mt-ink-2) !important; max-width:66ch; margin:0 !important; }
.mt-steps{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1.1rem; margin-top:1.35rem; padding-top:1.3rem; border-top:1px solid var(--mt-line-soft); }
.mt-step{ display:flex; gap:.6rem; align-items:flex-start; }
.mt-step-n{
  flex:none; width:1.45rem; height:1.45rem; border-radius:50%;
  background:var(--mt-accent-soft); color:var(--mt-ink);
  font-size:.75rem; font-weight:600; display:flex; align-items:center; justify-content:center;
}
.mt-step-t{ font-size:.88rem; font-weight:600; color:var(--mt-ink); line-height:1.35; }
.mt-step-d{ font-size:.82rem; color:var(--mt-ink-3); line-height:1.45; margin-top:.1rem; }

/* --- cards --- */
.st-key-upload-card, .st-key-result-card, .st-key-location-card, .st-key-saved-card,
.st-key-map-card, .st-key-table-card, .st-key-breakdown-card, .st-key-empty-card,
.st-key-defects-card{
  background:var(--mt-surface); border:1px solid var(--mt-line); border-radius:var(--mt-radius);
  padding:1.35rem 1.4rem 1.4rem; box-shadow:var(--mt-shadow); gap:.75rem !important;
}
.mt-card-head{ display:flex; align-items:baseline; justify-content:space-between; gap:1rem; margin-bottom:.15rem; }
.mt-card-head h3{ margin:0; font-size:1rem; font-weight:600; color:var(--mt-ink); letter-spacing:-.01em; }
.mt-card-head .mt-side{ font-size:.78rem; color:var(--mt-ink-3); }
.mt-note{ font-size:.8rem !important; color:var(--mt-ink-3) !important; line-height:1.55 !important; margin:.35rem 0 0 !important; }
/* This one caption sits on the page gradient instead of on a card, so it carries
   its own soft dark backing and a lighter tone to stay readable over any band. */
.st-key-demo-note [data-testid="stCaptionContainer"]{
  display:inline-block; background:rgba(32,33,43,.78);
  padding:.3rem .65rem !important; border-radius:6px;
}
.st-key-demo-note [data-testid="stCaptionContainer"] p{
  color:var(--mt-ink-2) !important; font-size:.8rem !important;
}

/* --- stat cards --- */
.st-key-stat-total, .st-key-stat-today, .st-key-stat-dupes, .st-key-stat-latest{
  background:var(--mt-surface); border:1px solid var(--mt-line); border-radius:var(--mt-radius);
  padding:1rem 1.1rem; box-shadow:var(--mt-shadow); min-height:104px; justify-content:center; gap:.1rem !important;
}
[data-testid="stMetricLabel"] p, [data-testid="stMetricLabel"] div{
  font-size:.72rem !important; font-weight:600; letter-spacing:.09em; text-transform:uppercase;
  color:var(--mt-ink-3) !important; white-space:normal !important;
}
[data-testid="stMetricValue"]{
  font-size:1.85rem; font-weight:650; letter-spacing:-.03em; color:var(--mt-ink);
  font-variant-numeric:tabular-nums;
}
.st-key-stat-latest [data-testid="stMetricValue"]{ font-size:1.2rem; font-weight:600; letter-spacing:-.01em; }
.st-key-stat-dupes [data-testid="stMetricValue"]{ color:var(--mt-ink); }

/* --- widgets --- */
[data-testid="stFileUploaderDropzone"]{
  background:var(--mt-surface-2); border:1.5px dashed var(--mt-line); border-radius:12px; padding:1.1rem 1rem;
}
[data-testid="stFileUploaderDropzone"]:hover{ border-color:var(--mt-accent); background:var(--mt-accent-soft); }
[data-testid="stFileUploaderDropzone"] span, [data-testid="stFileUploaderDropzone"] small{ color:var(--mt-ink-3); }
[data-testid="stFileUploaderDropzone"] button{
  border-radius:9px; border:1px solid var(--mt-line); background:var(--mt-surface); color:var(--mt-ink);
  font-weight:600; font-size:.85rem;
}
[data-testid="stTextInput"] input{
  border-radius:var(--mt-radius-sm); border:1px solid var(--mt-line); background:var(--mt-surface-2);
  padding:.62rem .75rem; font-size:.95rem; color:var(--mt-ink);
}
[data-testid="stTextInput"] input:focus{ border-color:var(--mt-accent); box-shadow:0 0 0 3px var(--mt-accent-soft); }
[data-testid="stWidgetLabel"] p{ font-size:.82rem; font-weight:600; color:var(--mt-ink-2); }
.stButton > button, .stDownloadButton > button{
  border-radius:var(--mt-radius-sm); font-weight:600; font-size:.92rem; padding:.55rem 1.15rem;
  border:1px solid var(--mt-line); background:var(--mt-surface-2); color:var(--mt-ink); transition:all .12s ease;
}
.stButton > button:hover{ border-color:var(--mt-accent); background:#31414F; color:var(--mt-ink); }
.stButton > button[data-testid="stBaseButton-primary"]{
  background:var(--mt-accent-deep); border-color:var(--mt-accent-deep); color:var(--mt-ink);
}
.stButton > button[data-testid="stBaseButton-primary"]:hover{
  background:#6E4A3F; border-color:#6E4A3F; color:var(--mt-ink);
}
[data-testid="stAlert"]{ border-radius:12px; border:1px solid var(--mt-line); box-shadow:none;
  background:var(--mt-surface-2) !important; }
[data-testid="stAlert"] :is(p,span,div,li,strong,em,code){ color:var(--mt-ink) !important; }
[data-testid="stAlert"] svg{ fill:var(--mt-ink) !important; color:var(--mt-ink) !important; }
[data-testid="stAlertContentSuccess"]{ background:var(--mt-ok) !important; }
[data-testid="stAlertContentWarning"]{ background:var(--mt-warn) !important; }
[data-testid="stAlertContentError"]{ background:var(--mt-danger) !important; }
[data-testid="stAlertContentInfo"]{ background:var(--mt-surface-2) !important; }
[data-testid="stAlertContentSuccess"], [data-testid="stAlertContentWarning"],
[data-testid="stAlertContentError"], [data-testid="stAlertContentInfo"]{
  border-radius:10px; }
[data-testid="stTextInput"] input::placeholder, textarea::placeholder,
[data-testid="stTextArea"] textarea::placeholder{ color:var(--mt-ink-3) !important; opacity:1; }
[data-testid="stTextArea"] textarea{ background:var(--mt-surface-2); color:var(--mt-ink);
  border:1px solid var(--mt-line); border-radius:var(--mt-radius-sm); }
[data-testid="stTextArea"] textarea:focus{ border-color:var(--mt-accent); }
[data-testid="stExpander"]{ border:1px solid var(--mt-line); border-radius:12px; background:var(--mt-surface); }
[data-testid="stExpander"] summary{ font-size:.88rem; font-weight:600; color:var(--mt-ink-2); }
[data-testid="stDataFrame"]{ border:1px solid var(--mt-line-soft); border-radius:10px; overflow:hidden; }
[data-testid="stIFrame"] iframe{ border-radius:12px; border:1px solid var(--mt-line-soft); }
/* The location button is a component in its own frame: give it room above and
   below instead of butting against the instruction text. */
.st-key-location-card [data-testid="stCustomComponentV1"]{ margin:.85rem 0 .7rem; }
/* The picker map must fill the card, never leave a dead strip beside it. */
.st-key-location-card [data-testid="stIFrame"]{ width:100% !important; }
.st-key-location-card [data-testid="stIFrame"] iframe{ width:100% !important; display:block; }

/* --- the detection table (hand-built: no index, numbers aligned) --- */
.mt-table{ width:100%; max-width:100%; border-collapse:separate; border-spacing:0; font-size:.88rem; margin-top:.35rem; table-layout:fixed; }
.mt-table th, .mt-table td{ overflow-wrap:anywhere; word-break:break-word; }
/* The confidence column keeps its own width on a phone; see the small-screen block. */
/* The raw table keeps its natural widths; it stacks on a phone instead. */
.mt-table-raw{ table-layout:auto; }
.mt-table th{
  text-align:start; font-size:.7rem; font-weight:600; letter-spacing:.08em; text-transform:uppercase;
  color:var(--mt-ink-3); padding:.45rem .6rem; border-bottom:1px solid var(--mt-line);
}
.mt-table td{ padding:.62rem .6rem; border-bottom:1px solid var(--mt-line-soft); color:var(--mt-ink-2); vertical-align:middle; }
.mt-table tr:last-child td{ border-bottom:0; }
.mt-table td.mt-num{ text-align:end; font-variant-numeric:tabular-nums; font-weight:600; color:var(--mt-ink); white-space:nowrap; }
.mt-table td.mt-box{ font-family:var(--mt-mono); font-size:.78rem; color:var(--mt-ink-3); text-align:end; white-space:normal; }
.mt-type{ display:inline-flex; align-items:center; gap:.5rem; }
.mt-type .mt-dot{ width:7px; height:7px; border-radius:50%; background:var(--mt-accent); flex:none; }
.mt-type code{ font-family:var(--mt-mono); font-size:.8rem; color:var(--mt-ink); background:transparent; }

/* --- verdict block --- */
.mt-verdict{ font-size:1.02rem; line-height:1.6; color:var(--mt-ink); margin:.2rem 0 0; }
.mt-verdict-meta{ margin-top:.9rem; display:flex; flex-wrap:wrap; gap:.4rem; }
.mt-chip{
  display:inline-flex; align-items:center; gap:.35rem; font-size:.76rem; font-weight:500;
  color:var(--mt-ink-2); background:var(--mt-line-soft); border-radius:999px; padding:.24rem .6rem;
}
.mt-chip.is-accent{ background:var(--mt-accent-soft); color:var(--mt-accent-deep); }

/* --- breakdown bars --- */
.mt-bars{ display:flex; flex-direction:column; gap:.62rem; margin-top:.5rem; }
.mt-bar-row{ display:grid; grid-template-columns:minmax(9rem,1.1fr) 3fr 2.6rem; align-items:center; gap:.75rem; }
.mt-bar-label{ display:flex; align-items:center; gap:.5rem; font-size:.85rem; color:var(--mt-ink-2); }
.mt-bar-label .mt-dot{ width:7px; height:7px; border-radius:50%; flex:none; }
.mt-bar-track{ height:8px; border-radius:999px; background:var(--mt-line-soft); overflow:hidden; }
.mt-bar-fill{ height:100%; border-radius:999px; }
.mt-bar-value{ font-size:.85rem; font-weight:600; color:var(--mt-ink); text-align:end; font-variant-numeric:tabular-nums; }

.st-key-empty-card .stButton{ display:flex; justify-content:center; }

/* --- empty states --- */
.mt-empty{ display:flex; flex-direction:column; align-items:center; text-align:center; padding:1.5rem 1rem 1.2rem; }
.mt-empty .mt-empty-icon{
  width:2.5rem; height:2.5rem; border-radius:50%; background:var(--mt-accent-soft);
  display:flex; align-items:center; justify-content:center; margin-bottom:.75rem;
}
.mt-empty h3{ margin:0 0 .3rem; font-size:.98rem; font-weight:600; color:var(--mt-ink); }
.mt-empty p{ margin:0; font-size:.86rem; color:var(--mt-ink-3); line-height:1.6; max-width:44ch; }
.mt-saved-id{ font-family:var(--mt-mono); font-size:.82rem; background:var(--mt-line-soft); padding:.12rem .4rem; border-radius:5px; }

/* --- small screens --- */
@media (min-width:901px){
  /* On a laptop the header is hidden, and the only control that reopens a
     collapsed sidebar lives in it. Hide the collapse button instead, so the
     sidebar (and the language switch inside it) is always reachable. */
  [data-testid="stSidebarCollapseButton"]{ display:none !important; }
}
@media (max-width:900px){
  /* Streamlit moves the sidebar toggle into the header on narrow screens, and the
     chrome rule above hides that header, which leaves phones with no way to reach
     the language switch or the page nav. Bring back the header and its toggle only. */
  header[data-testid="stHeader"], [data-testid="stToolbar"]{ display:flex !important; background:transparent !important; }
  header[data-testid="stHeader"]{ height:auto !important; }
  [data-testid="stHeader"] [data-testid="stBaseButton-header"],
  [data-testid="stHeader"] [data-testid="stMainMenuButton"],
  [data-testid="stHeader"] [data-testid="stStatusWidget"],
  [data-testid="stHeader"] [data-testid="stAppDeployButton"]{ display:none !important; }
  [data-testid="stMainBlockContainer"]{ padding:1.6rem 1.1rem 3rem; }
  .mt-steps{ grid-template-columns:1fr; gap:.85rem; }
  .mt-bar-row{ grid-template-columns:minmax(7rem,1fr) 2fr 2.2rem; }
}
@media (max-width:600px){
  [data-testid="stMainBlockContainer"]{ padding:1.1rem .7rem 2.4rem; }
  [data-testid="stMainBlockContainer"] h1{ font-size:1.5rem; }
  .mt-table{ font-size:.76rem; }
  .mt-table th, .mt-table td{ padding:.42rem .35rem; }
  /* The column header must not break mid-word on a phone: let the two text
     columns size themselves and keep the confidence column on one line. */
  .mt-table th{ font-size:.62rem; letter-spacing:.04em; }
  .mt-table-detect{ table-layout:auto; }
  .mt-table-detect th:nth-child(3), .mt-table-detect td:nth-child(3){
    width:auto; white-space:nowrap;
  }
  .mt-brand-name{ font-size:.95rem; }
  .mt-brand-sub{ font-size:.72rem; }
  /* The raw output is the widest thing on the page: one labelled block per
     detection beats a table that cannot fit in 390px. */
  .mt-table-raw thead{ display:none; }
  .mt-table-raw, .mt-table-raw tbody, .mt-table-raw tr, .mt-table-raw td{ display:block; width:auto; }
  .mt-table-raw tr{ padding:.45rem 0; border-bottom:1px solid var(--mt-line-soft); }
  .mt-table-raw tr:last-child{ border-bottom:0; }
  .mt-table-raw td{
    display:flex; gap:.6rem; align-items:baseline; justify-content:space-between;
    text-align:start !important; border:0; padding:.15rem 0;
  }
  .mt-table-raw td::before{
    content:attr(data-label); flex:0 0 auto; color:var(--mt-ink-3);
    font-size:.66rem; letter-spacing:.06em; text-transform:uppercase;
  }
  .mt-table-raw td.mt-box{ white-space:normal; overflow-wrap:anywhere; text-align:end !important; }
}
"""

RTL_CSS = """
[data-testid="stSidebarUserContent"], .st-key-page-report, .st-key-page-specialists{ direction:rtl; }
[data-testid="stSidebar"]{ border-right:0; border-left:1px solid var(--mt-line); }
[data-testid="stMainBlockContainer"] :is(h1,h2,h3,h4,h5,h6){ text-align:right !important; line-height:1.45; }
[data-testid="stMainBlockContainer"] h1{ font-size:1.85rem; line-height:1.85 !important; letter-spacing:0 !important; margin:0 0 .5rem; }
.mt-lede{ line-height:1.95 !important; }
[data-testid="stMetricLabel"], [data-testid="stMetricValue"], [data-testid="stCaptionContainer"]{
  text-align:right !important;
}
.mt-table th{ text-align:start; }
.mt-table td.mt-num, .mt-table td.mt-box, .mt-bar-value{ text-align:end; }
[data-testid="stSidebarUserContent"] [data-testid="stRadioOption"]{ padding-inline:.6rem; }
/* Streamlit's own CSS pins these blocks to text-align:left, which leaves RTL
   text hugging the wrong edge and breaks the wrap of the storage note. */
.mt-brand, .mt-brand span, .mt-brand-name, .mt-brand-sub,
.mt-note, .mt-lede, .mt-card-head, .mt-steps{ text-align:start !important; }
.mt-table{ text-align:start; }
[data-testid="stSidebarUserContent"] [data-testid="stCaptionContainer"]{ text-align:right !important; }
"""

MARK_SVG = (
    '<svg width="30" height="30" viewBox="0 0 32 32" role="img" aria-hidden="true">'
    '<rect width="32" height="32" rx="9" fill="#9E6752"/>'
    '<path d="M11.2 24.5 14.4 8.2M20.8 24.5 17.6 8.2" stroke="#FED7A5" stroke-width="2.1" '
    'stroke-linecap="round"/>'
    '<path d="M16 13.6v2.6M16 19.2v2.6" stroke="#FED7A5" stroke-width="2.1" stroke-linecap="round" '
    'stroke-dasharray="0.1 4.4"/>'
    "</svg>"
)


def _style(lang: str) -> None:
    css = BASE_CSS + (RTL_CSS if is_rtl(lang) else "")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def _direction(lang: str) -> str:
    return "rtl" if is_rtl(lang) else "ltr"


def _html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def _block(text: str, lang: str, size: str = "1.05rem") -> None:
    """A paragraph that follows the page direction instead of the widget's."""
    st.markdown(
        f"<div dir='{_direction(lang)}' style='font-size:{size};line-height:1.7'>{text}</div>",
        unsafe_allow_html=True,
    )


def _yes_no(flag: bool, lang: str) -> str:
    return t("common.yes" if flag else "common.no", lang)


def _card_head(title: str, side: str = "") -> str:
    side_html = f'<span class="mt-side">{escape(side)}</span>' if side else ""
    return f'<div class="mt-card-head"><h3>{escape(title)}</h3>{side_html}</div>'


def _eyebrow(text: str, lang: str) -> str:
    return (
        f'<div class="mt-eyebrow" dir="{_direction(lang)}">'
        f'<span class="mt-dot"></span>{escape(text)}</div>'
    )


# --- Cached resources ----------------------------------------------------
@st.cache_resource(show_spinner=False)
def model_weights() -> str:
    """Download the pinned checkpoint once per running app."""
    return str(logic.ensure_model_weights(MODELS_DIR))


def storage_status(lang: str = DEFAULT_LANGUAGE) -> tuple[bool, str]:
    """init_db() is a cheap CREATE TABLE IF NOT EXISTS, so this runs every rerun."""
    if database is None:
        return False, DATABASE_IMPORT_ERROR or t("error.storage_missing", lang)
    try:
        database.init_db()
        return True, ""
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def load_reports() -> tuple[list[dict], str]:
    """Read every saved report; returns (reports, technical error message)."""
    if database is None:
        return [], DATABASE_IMPORT_ERROR or "database.py is missing"
    try:
        return [logic.normalize_report(row) for row in database.get_all_reports()], ""
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"


# --- Detection -----------------------------------------------------------
def _detection_error_message(exc: DetectionError, lang: str) -> str:
    if isinstance(exc, ImageInputError):
        return t("error.image", lang)
    if isinstance(exc, (ModelWeightsError, ModelLoadError)):
        return t("error.model", lang)
    return t("error.detection", lang, problem=str(exc)[:200])


def run_detection(uploaded, lang: str) -> dict | None:
    """Detect once per uploaded image and keep the result across reruns."""
    data = uploaded.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    cached = st.session_state.get("detection")
    if cached and cached.get("digest") == digest:
        return cached

    suffix = Path(uploaded.name).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"}:
        suffix = ".jpg"
    upload_dir = Path(tempfile.mkdtemp(prefix="matab-upload-"))
    source = upload_dir / f"upload_{digest[:10]}{suffix}"
    source.write_bytes(data)

    with st.spinner(t("report.spinner", lang)):
        try:
            weights = model_weights()
        except Exception as exc:
            st.error(t("error.model_download", lang, problem=str(exc)[:160]))
            return None
        try:
            result = detect_road_damage(
                source, model_path=weights, output_dir=str(ANNOTATED_DIR)
            )
        except DetectionError as exc:
            st.error(_detection_error_message(exc, lang))
            detail = str(exc).strip()
            if detail:
                # The short reason, so whoever runs the demo can act on it.
                st.caption(detail[:400])
            return None

    cached = {
        "digest": digest,
        "payload": result.to_dict(),
        "annotated": result.annotated_image_path,
        "source": str(source),
        "name": uploaded.name,
    }
    st.session_state["detection"] = cached
    st.session_state.pop("saved", None)  # a new photo starts a new report
    return cached


def detection_rows(payload: dict, lang: str) -> list[dict]:
    rows = []
    for index, detection in enumerate(payload.get("detections") or [], start=1):
        confidence = detection.get("confidence")
        box = detection.get("bbox") or {}
        rows.append(
            {
                t("report.table.no", lang): index,
                t("report.table.type", lang): detection.get("class_name") or "—",
                t("report.table.confidence", lang): (
                    f"{float(confidence) * 100:.0f}%" if confidence is not None else "—"
                ),
                t("report.table.box", lang): (
                    f"{box.get('x1')}, {box.get('y1')} → {box.get('x2')}, {box.get('y2')}"
                    if box
                    else "—"
                ),
            }
        )
    return rows


def _friendly_name(class_name: str, lang: str) -> str:
    """Plain name for one model class: the damage family, in the reader's language."""
    family = logic.damage_family(class_name)
    return t(f"type.{family}", lang) if family else t("type.unknown", lang)


def detections_table_html(payload: dict, lang: str) -> str:
    """The detections a citizen can read: what it is, where it is, how sure."""
    rows = payload.get("detections") or []
    if not rows:
        return ""
    width = int(payload.get("image_width") or 0)
    height = int(payload.get("image_height") or 0)
    head = (
        f"<tr><th>{escape(t('report.table.type', lang))}</th>"
        f"<th>{escape(t('report.table.where', lang))}</th>"
        f"<th style='text-align:end'>{escape(t('report.table.confidence', lang))}</th></tr>"
    )
    body = []
    for detection in rows:
        confidence = detection.get("confidence")
        confidence_text = f"{float(confidence) * 100:.0f}%" if confidence is not None else "—"
        name = escape(_friendly_name(str(detection.get("class_name") or ""), lang))
        where = escape(
            logic.position_text(
                detection.get("bbox") or {}, width, height, lang, short=True
            )
        )
        body.append(
            "<tr>"
            f"<td><span class='mt-type'><span class='mt-dot'></span>{name}</span></td>"
            f"<td class='mt-box'>{where}</td>"
            f"<td class='mt-num'>{escape(confidence_text)}</td>"
            "</tr>"
        )
    return (
        f"<table class='mt-table mt-table-detect' dir='{_direction(lang)}'><thead>{head}</thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def raw_detections_table_html(payload: dict, lang: str) -> str:
    """The raw model output, for anyone who wants the class code and the pixel box."""
    rows = payload.get("detections") or []
    if not rows:
        return ""
    label_type = escape(t("report.table.type", lang), quote=True)
    label_conf = escape(t("report.table.confidence", lang), quote=True)
    label_box = escape(t("report.table.box", lang), quote=True)
    head = (
        f"<tr><th>{label_type}</th>"
        f"<th style='text-align:end'>{label_conf}</th>"
        f"<th style='text-align:end'>{label_box}</th></tr>"
    )
    body = []
    for detection in rows:
        confidence = detection.get("confidence")
        box = detection.get("bbox") or {}
        confidence_text = f"{float(confidence) * 100:.0f}%" if confidence is not None else "—"
        box_text = (
            f"{box.get('x1')}, {box.get('y1')} → {box.get('x2')}, {box.get('y2')}" if box else "—"
        )
        name = escape(str(detection.get("class_name") or "—"))
        body.append(
            "<tr>"
            f"<td data-label='{label_type}'>"
            f"<span class='mt-type'><span class='mt-dot'></span><code>{name}</code></span></td>"
            f"<td class='mt-num' data-label='{label_conf}'>{escape(confidence_text)}</td>"
            f"<td class='mt-box' data-label='{label_box}'>{escape(box_text)}</td>"
            "</tr>"
        )
    return (
        f"<table class='mt-table mt-table-raw' dir='{_direction(lang)}'><thead>{head}</thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
    )


# --- Saving --------------------------------------------------------------
def save_report(
    payload: dict,
    source_path: str,
    latitude: float,
    longitude: float,
    matches: list,
    comment: str = "",
) -> dict:
    """Store the photo and the report through database.py; returns the saved row."""
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    stored = IMAGES_DIR / Path(source_path).name
    if not stored.exists():
        shutil.copyfile(source_path, stored)
    report_data = {
        "image_path": str(stored),
        "detections": payload.get("detections") or [],
        "latitude": latitude,
        "longitude": longitude,
        "is_duplicate": bool(matches),
        "comment": comment,
    }
    return database.create_report(report_data)


def specialists_notice(
    notice: dict | None,
    lang: str,
    title_key: str = "notify.spec.card_title",
    key: str = "notice-card",
) -> None:
    """Who the specialist notice is for and what it says. Prepared, never sent."""
    if not notice:
        return
    count = int(notice.get("count") or 0)
    with st.container(key=key):
        _html(_card_head(t(title_key, lang)))
        if count == 1:
            st.markdown(t("notify.spec.title_one", lang))
        elif count > 1:
            st.markdown(t("notify.spec.title", lang, count=count))
        else:
            st.caption(t("notify.spec.none", lang))
        if count:
            st.caption(t("notify.spec.recipients", lang, names=", ".join(notice.get("recipients") or [])))
        mode_key = "notify.spec.smtp" if notice.get("mode") == "smtp" else "notify.spec.simulation"
        st.caption(t(mode_key, lang))
        if notice.get("subject") or notice.get("body"):
            with st.expander(t("notify.spec.body", lang)):
                if notice.get("subject"):
                    st.caption(t("notify.spec.subject", lang, subject=notice["subject"]))
                st.code(notice.get("body") or "", language=None)


# --- Shared page pieces --------------------------------------------------
def hero(headline_key: str, eyebrow_key: str, lede_key: str, lang: str, steps: bool = False) -> None:
    """Page hero: eyebrow, headline, one-line lede, optional three-step strip."""
    with st.container(key="hero"):
        _html(_eyebrow(t(eyebrow_key, lang), lang))
        st.title(t(headline_key, lang))
        _html(
            f"<p class='mt-lede' dir='{_direction(lang)}'>{escape(t(lede_key, lang))}</p>"
        )
        if steps:
            _html(_steps_html(lang))


def _steps_html(lang: str) -> str:
    items = []
    for number in (1, 2, 3):
        items.append(
            "<div class='mt-step'>"
            f"<span class='mt-step-n'>{number}</span>"
            "<div>"
            f"<div class='mt-step-t'>{escape(t(f'hero.step{number}.title', lang))}</div>"
            f"<div class='mt-step-d'>{escape(t(f'hero.step{number}.body', lang))}</div>"
            "</div></div>"
        )
    return f"<div class='mt-steps' dir='{_direction(lang)}'>{''.join(items)}</div>"


EMPTY_ICONS = {
    "photo": "<rect x='3.2' y='4.6' width='17.6' height='14.8' rx='3'/>"
    "<circle cx='9' cy='10.2' r='1.6'/><path d='M4 17.4l4.6-4.4 3.9 3.7 2.6-2.4 4.9 4.2'/>",
    "pin": "<path d='M12 21c3.6-3.9 6.4-7.1 6.4-10.4a6.4 6.4 0 1 0-12.8 0C5.6 13.9 8.4 17.1 12 21z'/>"
    "<circle cx='12' cy='10.4' r='2.4'/>",
}


def empty_state(title: str, body: str, lang: str, icon: str = "photo") -> str:
    paths = EMPTY_ICONS.get(icon, EMPTY_ICONS["photo"])
    return (
        f"<div class='mt-empty' dir='{_direction(lang)}'>"
        "<span class='mt-empty-icon'>"
        f"<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='var(--mt-ink-3)' "
        f"stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'>{paths}</svg></span>"
        f"<h3>{escape(title)}</h3><p>{escape(body)}</p></div>"
    )


def bars_html(breakdown: list[tuple[str, int]], total: int, lang: str) -> str:
    """Reports per damage type as a single-hue bar list (accent at four weights)."""
    if not breakdown or total <= 0:
        return f"<p class='mt-note' dir='{_direction(lang)}'>{escape(t('spec.breakdown_empty', lang))}</p>"
    shades = (1.0, 0.72, 0.5, 0.34, 0.22)
    rows = []
    for index, (family, count) in enumerate(breakdown):
        shade = shades[min(index, len(shades) - 1)]
        width = max(3.0, min(100.0, 100.0 * count / total))
        label = t(f"type.{family}", lang)
        rows.append(
            "<div class='mt-bar-row'>"
            f"<div class='mt-bar-label'><span class='mt-dot' style='background:rgba(254,215,165,{shade})'></span>"
            f"{escape(label)}</div>"
            f"<div class='mt-bar-track'><div class='mt-bar-fill' "
            f"style='width:{width:.1f}%;background:rgba(254,215,165,{shade})'></div></div>"
            f"<div class='mt-bar-value'>{count}</div>"
            "</div>"
        )
    return f"<div class='mt-bars' dir='{_direction(lang)}'>{''.join(rows)}</div>"


def _go(page: str) -> None:
    """Sidebar navigation from a button (runs before the rerun, so it is safe)."""
    st.session_state["page_choice"] = page


# --- Page 1: the visitor's report ---------------------------------------
def page_report(lang: str) -> None:
    hero("report.title", "hero.eyebrow", "report.subtitle", lang, steps=True)

    ok, problem = storage_status(lang)
    if not ok:
        st.warning(t("report.storage_warning", lang, problem=problem))

    upload_round = st.session_state.get("upload_round", 0)
    with st.container(key="upload-card"):
        _html(_card_head(t("upload.title", lang), t("upload.hint", lang)))
        uploaded = st.file_uploader(
            t("report.uploader", lang),
            type=["jpg", "jpeg", "png"],
            key=f"photo_{upload_round}",
            label_visibility="collapsed",
        )
        if uploaded is None:
            _html(empty_state(t("upload.empty_title", lang), t("upload.empty_body", lang), lang))

    detection = run_detection(uploaded, lang) if uploaded is not None else None
    if detection is None:
        return

    payload = detection["payload"]
    rows = detection_rows(payload, lang)
    summary = logic.summarize_detections(
        payload.get("detections") or [],
        payload.get("image_width") or 0,
        payload.get("image_height") or 0,
        lang,
    )

    with st.container(key="result-card"):
        _html(_card_head(t("result.title", lang), t("result.count", lang, n=len(rows))))
        left, right = st.columns([1.15, 1], gap="medium")
        with left:
            if detection.get("annotated") and Path(detection["annotated"]).is_file():
                st.image(detection["annotated"], use_container_width=True)
                caption = t("report.annotated_caption", lang)
            else:
                st.image(detection["source"], use_container_width=True)
                caption = t("report.original_caption", lang)
            _html(f"<p class='mt-note' dir='{_direction(lang)}'>{escape(caption)}</p>")
        with right:
            _html(
                f"<p class='mt-verdict' dir='{_direction(lang)}'>{escape(summary)}</p>"
            )
            chips = [f"<span class='mt-chip is-accent'>{escape(t('result.verdict_label', lang))}</span>"]
            if rows:
                chips.append(
                    f"<span class='mt-chip'>{escape(t('result.count', lang, n=len(rows)))}</span>"
                )
                best = max(
                    (float(item.get("confidence") or 0) for item in payload.get("detections") or []),
                    default=0.0,
                )
                if best:
                    chips.append(
                        f"<span class='mt-chip'>{escape(t('result.best', lang, value=f'{best * 100:.0f}'))}</span>"
                    )
            _html(f"<div class='mt-verdict-meta' dir='{_direction(lang)}'>{''.join(chips)}</div>")

        table = detections_table_html(payload, lang)
        if table:
            _html(table)
            with st.expander(t("result.technical", lang)):
                _html(raw_detections_table_html(payload, lang))
        else:
            _html(
                f"<p class='mt-note' dir='{_direction(lang)}'>"
                f"{escape(t('report.no_detection_table', lang))}</p>"
            )

    saved = st.session_state.get("saved")
    if saved:
        _show_saved(saved, lang)
        return

    with st.container(key="location-card"):
        _html(_card_head(t("report.location_title", lang)))
        _html(
            f"<p class='mt-note' dir='{_direction(lang)}'>{escape(t('report.location_hint', lang))}</p>"
        )
        _html(
            f"<p class='mt-note' dir='{_direction(lang)}'>{escape(t('report.location_howto', lang))}</p>"
        )
        _html(
            f"<p class='mt-note' dir='{_direction(lang)}'>{escape(t('report.pick_hint', lang))}</p>"
        )
        located = geolocate.use_location(
            lang, label=t("geo.button", lang), key="geo-pick"
        )
        point, geo_error = geolocate.parse_result(located)
        if geo_error:
            st.caption(t("geo.error." + geo_error, lang))
        elif point is not None and point != st.session_state.get("geo_applied"):
            # The browser's own position wins until the citizen moves the pin.
            st.session_state["geo_applied"] = point
            st.session_state["picked_point"] = point
            st.session_state["geo_accuracy"] = geolocate.accuracy_of(located)
        if st.session_state.get("geo_applied"):
            st.caption(
                t(
                    "geo.set",
                    lang,
                    metres=_accuracy_text(st.session_state.get("geo_accuracy"), lang),
                )
            )
        st.caption(t("geo.hint", lang))

        picked = _pick_map(lang)
        if picked is not None:
            st.session_state["picked_point"] = picked
            st.session_state["geo_applied"] = None
            st.session_state["geo_accuracy"] = None
        chosen = st.session_state.get("picked_point")

        # A form, so the note and the click are submitted together.
        with st.form("report_form", border=False, clear_on_submit=False):
            comment = st.text_area(
                t("report.comment_label", lang),
                key="input_comment",
                placeholder=t("report.comment_placeholder", lang),
                max_chars=500,
                height=110,
            )
            if chosen is None:
                st.caption(t("report.pick_required_hint", lang))
            submitted = st.form_submit_button(t("report.submit", lang), type="primary")

        if submitted:
            if chosen is None:
                st.error(t("report.location_required", lang))
                return
            latitude, longitude = float(chosen[0]), float(chosen[1])

            ok, problem = storage_status(lang)
            if not ok:
                st.error(t("report.save_failed", lang, problem=problem))
                return

            existing, _ = load_reports()
            candidate = {
                "detections": payload.get("detections") or [],
                "latitude": latitude,
                "longitude": longitude,
            }
            matches = logic.find_possible_duplicates(candidate, existing)

            try:
                report = save_report(
                    payload, detection["source"], latitude, longitude, matches, comment
                )
            except Exception as exc:
                st.error(t("report.save_failed", lang, problem=str(exc)[:200]))
                return

            results = notify_new_report(report, config.settings(), lang)
            st.session_state["saved"] = {
                "report": report,
                "matches": matches,
                "notifications": results,
                "specialists": specialists_prepared(report, config.settings(), lang),
            }
            st.rerun()


def _show_saved(saved: dict, lang: str) -> None:
    report = saved["report"]
    with st.container(key="saved-card"):
        st.success(t("report.saved", lang, id=logic.ltr(report.get("report_id"))))
        st.caption(
            t(
                "report.saved_at",
                lang,
                time=logic.ltr(logic.format_local_time(report.get("timestamp"))),
            )
        )

        matches = saved.get("matches") or []
        if matches:
            nearest = matches[0]
            distance = nearest["distance_meters"]
            distance_text = t("common.under_one", lang) if distance < 1 else f"{distance:g}"
            st.warning(
                t(
                    "report.duplicate_warning",
                    lang,
                    distance=distance_text,
                    id=logic.ltr(nearest["report_id"]),
                )
            )
            st.dataframe(
                [
                    {
                        t("report.dup.nearby", lang): item["report_id"],
                        t("report.dup.distance", lang): item["distance_meters"],
                        t("report.dup.same_type", lang): _yes_no(
                            bool(item["shared_families"]), lang
                        ),
                        t("report.dup.recorded", lang): logic.format_local_time(
                            item["timestamp"]
                        ),
                    }
                    for item in matches
                ],
                hide_index=True,
            )
        else:
            st.caption(t("report.no_duplicate", lang))

        st.markdown(t("report.thanks", lang))

        st.caption(t("report.on_map", lang))
        if st.button(t("report.new", lang)):
            st.session_state["upload_round"] = st.session_state.get("upload_round", 0) + 1
            for key in (
                "detection", "saved", "input_lat", "input_lon", "picked_point",
                "input_comment", "geo_applied", "geo_accuracy",
            ):
                st.session_state.pop(key, None)
            st.rerun()


def _accuracy_text(metres: float | None, lang: str) -> str:
    """Rounded accuracy for the sentence under the map; "?" when unknown."""
    if metres is None:
        return "?"
    if metres < 1000:
        return str(int(round(metres)))
    return str(int(round(metres / 1000)))


def _pick_map(lang: str = "en") -> tuple[float, float] | None:
    """A map the citizen can tap to set the location. None if the picker is unavailable.

    Returns the clicked point only when it is a new click, so a value typed by
    hand is never overwritten by the previous click on a later rerun.
    """
    try:
        from streamlit_folium import st_folium
    except Exception:
        return None
    picked = st.session_state.get("picked_point")
    start = picked if picked else PICK_MAP_CENTER
    pick_map = folium.Map(
        location=[start[0], start[1]],
        zoom_start=PICK_MAP_ZOOM,
        control_scale=True,
        tiles=logic.IMAGERY_TILES,
        attr=logic.IMAGERY_ATTRIBUTION,
        name=t("map.layer.imagery", lang),
    )
    folium.TileLayer(
        logic.STREET_TILES, name=t("map.layer.street", lang), show=False
    ).add_to(pick_map)
    folium.LayerControl(collapsed=True).add_to(pick_map)
    if picked:
        folium.Marker(
            location=[picked[0], picked[1]],
            icon=folium.Icon(color="red", icon="info-sign"),
        ).add_to(pick_map)
    logic.quiet_attribution(pick_map)
    state = st_folium(
        pick_map,
        height=340,
        width=None,  # container width, without the deprecated use_container_width
        key="pick_map",
        returned_objects=["last_clicked"],
    )
    clicked = (state or {}).get("last_clicked") if isinstance(state, dict) else None
    if not isinstance(clicked, dict):
        return None
    latitude, longitude = clicked.get("lat"), clicked.get("lng")
    if latitude is None or longitude is None:
        return None
    point = (float(latitude), float(longitude))
    return None if point == picked else point


# --- Page 2: the specialists' map ---------------------------------------
def _render_map(html: str, height: int) -> None:
    """Show the Folium map. st.iframe replaced st.components.v1.html in 2026."""
    renderer = getattr(st, "iframe", None)
    if callable(renderer):
        renderer(html, height=height)
    else:  # older Streamlit releases
        st.components.v1.html(html, height=height)


def _specialists_gate(lang: str) -> bool:
    """Ask for the access code. True once it has been accepted this session."""
    if st.session_state.get("specialists_unlocked"):
        return True

    with st.container(key="gate-card"):
        _html(_card_head(t("spec.gate_title", lang)))
        _html(
            f"<p class='mt-note' dir='{_direction(lang)}'>{escape(t('spec.gate_hint', lang))}</p>"
        )
        with st.form("specialists_gate", border=False, clear_on_submit=False):
            code = st.text_input(
                t("spec.gate_label", lang), type="password", key="specialists_code"
            )
            submitted = st.form_submit_button(
                t("spec.gate_button", lang), type="primary"
            )
    if submitted:
        if code.strip() == _access_code():
            st.session_state["specialists_unlocked"] = True
            st.rerun()
        else:
            st.error(t("spec.gate_wrong", lang))
    return False


def page_specialists(lang: str) -> None:
    if not _specialists_gate(lang):
        return

    hero("spec.title", "spec.eyebrow", "spec.lede", lang)
    with st.container(key="demo-note"):
        st.caption(t("spec.demo_note", lang))

    reports, error = load_reports()

    if error:
        st.warning(t("spec.load_error", lang, problem=error))

    if not reports:
        with st.container(key="empty-card"):
            _html(empty_state(t("spec.empty_title", lang), t("spec.empty_body", lang), lang, "pin"))
            st.button(t("spec.empty_cta", lang), on_click=_go, args=("report",))
    else:
        duplicates = sum(1 for report in reports if report["is_duplicate"])
        latest = max((report["timestamp"] or "" for report in reports), default="")
        today = logic.reports_today(reports)

        col_total, col_today, col_dupes, col_latest = st.columns(4, gap="small")
        with col_total:
            with st.container(key="stat-total"):
                st.metric(t("spec.metric.total", lang), len(reports))
        with col_today:
            with st.container(key="stat-today"):
                st.metric(t("spec.metric.today", lang), today)
        with col_dupes:
            with st.container(key="stat-dupes"):
                st.metric(t("spec.metric.duplicates", lang), duplicates)
        with col_latest:
            with st.container(key="stat-latest"):
                st.metric(t("spec.metric.latest", lang), logic.format_local_time(latest))

        breakdown = logic.damage_type_breakdown(reports)
        with st.container(key="breakdown-card"):
            _html(
                _card_head(
                    t("spec.breakdown_title", lang),
                    t("spec.breakdown_side", lang, n=len(reports)),
                )
            )
            _html(bars_html(breakdown, len(reports), lang))
            _html(
                f"<p class='mt-note' dir='{_direction(lang)}'>"
                f"{escape(t('spec.breakdown_note', lang))}</p>"
            )

        with st.container(key="map-card"):
            _html(_card_head(t("spec.map_title", lang), t("spec.map_side", lang)))
            _render_map(logic.map_html(reports, lang), 520)
            _html(
                f"<p class='mt-note' dir='{_direction(lang)}'>"
                f"{escape(t('spec.storage_note', lang))}</p>"
            )

        rows = logic.report_rows(
            reports, lang, label=lambda name: _friendly_name(name, lang)
        )
        if rows:
            with st.container(key="table-card"):
                _html(_card_head(t("spec.table_title", lang), str(len(rows))))
                st.dataframe(
                    rows,
                    hide_index=True,
                    use_container_width=True,
                    height=min(430, 40 + 35 * len(rows)),
                    column_config={
                        t("spec.table.id", lang): st.column_config.TextColumn(
                            t("spec.table.id", lang), width="small"
                        ),
                        t("spec.table.date", lang): st.column_config.TextColumn(
                            t("spec.table.date", lang), width="small"
                        ),
                        t("spec.table.type", lang): st.column_config.TextColumn(
                            t("spec.table.type", lang), width="medium"
                        ),
                        t("spec.table.location", lang): st.column_config.TextColumn(
                            t("spec.table.location", lang), width="small"
                        ),
                        t("spec.table.duplicate", lang): st.column_config.TextColumn(
                            t("spec.table.duplicate", lang), width="small"
                        ),
                        t("spec.table.comment", lang): st.column_config.TextColumn(
                            t("spec.table.comment", lang), width="medium"
                        ),
                    },
                )

        with st.container(key="defects-card"):
            _html(_card_head(t("defects.title", lang)))
            render_defects(lang)

    if reports:
        latest_report = max(reports, key=lambda item: item.get("timestamp") or "")
        specialists_notice(
            specialists_prepared(latest_report, config.settings(), lang),
            lang,
            title_key="spec.notice_title",
            key="notice-card-dashboard",
        )

    with st.expander(t("spec.channels_expander", lang)):
        states = config.channel_states(config.settings())
        st.dataframe(
            [
                {
                    t("spec.channels.channel", lang): t(state["label_key"], lang),
                    t("spec.channels.on", lang): _yes_no(state["on"], lang),
                    t("spec.channels.ready", lang): _yes_no(state["ready"], lang),
                    t("spec.channels.note", lang): t(state["problem_key"], lang),
                }
                for state in states
            ],
            hide_index=True,
        )
        st.caption(t("spec.channels_caption", lang))


# --- Shell ---------------------------------------------------------------
def main() -> None:
    # The widget's stored value is already in session state before this run, so
    # the whole page renders in the new language on the very rerun that changed
    # it, with no one-run lag on the sidebar.
    lang = st.session_state.get("language_choice", DEFAULT_LANGUAGE)
    if lang not in LANGUAGES:
        lang = DEFAULT_LANGUAGE

    # ?page=specialists opens the map directly, handy for a projector or a link.
    wanted = str(st.query_params.get("page", "")).strip().lower()
    start = 1 if wanted in {"specialists", "map", "dashboard"} else 0

    with st.sidebar:
        _style(lang)
        _html(
            f"<div class='mt-brand' dir='{_direction(lang)}'>{MARK_SVG}<span>"
            f"<span class='mt-brand-name'>{escape(t('app.name', lang))}</span>"
            f"<span class='mt-brand-sub'>{escape(t('brand.sub', lang))}</span>"
            "</span></div>"
        )
        st.radio(
            t("sidebar.language", lang),
            list(LANGUAGES),
            index=list(LANGUAGES).index(lang),
            format_func=lambda code: LANGUAGES[code],
            key="language_choice",
        )
        st.divider()
        page = st.radio(
            t("common.page", lang),
            ["report", "specialists"],
            index=start,
            format_func=lambda code: t(
                "nav.report" if code == "report" else "nav.specialists", lang
            ),
            key="page_choice",
        )
        st.divider()
        st.caption(t("sidebar.note", lang))

    wrapper = "page-specialists" if page == "specialists" else "page-report"
    with st.container(key=wrapper):
        if page == "specialists":
            page_specialists(lang)
        else:
            page_report(lang)


main()
