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

Language: English is the default and Arabic is one click on the EN / عربي
switch at the top of either page. Every user-facing string lives in
app/i18n.py, and switching re-renders the whole page in that language (LTR for
English, RTL for Arabic). Damage class names are model output and stay as the
detector reports them.

Two pages, one app: this module holds both pages and the top bar they share.
app.py registers them - the citizen page at / (report a damage, or track a
report) and the specialists' page at /specialists - so nothing here decides
which page is drawn, and there is no sidebar and no page menu to navigate with.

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
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import streamlit as st

import folium

import config
from app import detection, geolocate
from app.detection import DetectionError
from app.detection.detector import ImageInputError, ModelLoadError, ModelWeightsError
from app.i18n import DEFAULT_LANGUAGE, LANGUAGES, SWITCH_LABELS, is_rtl, t
from app.notifications import notify_new_report, specialists_prepared
from app import storage
from app.reporting import credibility_view, logic, places, places_view
from app.reports import credibility
from app.reporting.clusters_view import render_clusters
from app.reporting.defects_view import render_defects
from app.reporting.export_view import render_export
from app.reporting.import_view import render_bulk_import
from app.reporting.photos import prepare_photo
from app.reporting import spam_guard
from app.reporting.uploads import (
    MAX_UPLOAD_MB,
    discard as _discard_upload_dir,
    new_temp_dir as _new_upload_dir,
    too_large as _upload_too_large,
)
from app.reporting.report_view import (
    OPEN_KEY,
    friendly_name,
    render_report_page,
)
from app.reporting.track_view import render_track_page
from app.reporting.ui import (
    block as _block,
    card_head as _card_head,
    direction as _direction,
    html as _html,
)

# The page script app.py registers for the citizen page. The empty board links a
# specialist there, and nothing else in the app moves between the two pages.
CITIZEN_PAGE = "views/citizen.py"

# Where the pick map opens before anything is chosen, and how close it starts.
PICK_MAP_CENTER = (30.0444, 31.2357)
PICK_MAP_ZOOM = 12

# Access code for the Specialists page. Change the default here, or set
# MATAB_SPECIALISTS_CODE in the environment, to give the team a different code.
SPECIALISTS_CODE = os.environ.get("MATAB_SPECIALISTS_CODE", "matab2026")

# How long the credibility check may spend asking OpenStreetMap whether the
# marked spot is on a road, while a citizen waits for their report number. A
# lookup that does not answer inside this leaves the place unchecked, which the
# specialists' board says out loud; it never holds up the report.
SUBMIT_LOOKUP_BUDGET_SECONDS = float(os.environ.get("MATAB_SUBMIT_LOOKUP_BUDGET", "4"))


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
.st-key-page-report, .st-key-page-track{ max-width:900px; margin:0 auto; gap:1.15rem !important; }
.st-key-page-specialists{ max-width:100%; gap:1.15rem !important; }

/* --- brand --- */
.mt-brand{ display:flex; align-items:center; gap:.65rem; padding:.15rem .35rem .35rem; }
.mt-brand svg{ flex:none; border-radius:9px; }
.mt-brand-name{ display:block; font-size:1.02rem; font-weight:650; letter-spacing:-.01em; color:var(--mt-ink); line-height:1.25; }
.mt-brand-sub{ display:block; font-size:.76rem; color:var(--mt-ink-3); line-height:1.35; }

/* --- top bar: the brand and the EN / عربي switch, on both pages --- */
.st-key-topbar{ padding-bottom:.7rem; border-bottom:1px solid var(--mt-line-soft); margin-bottom:.4rem; }
.st-key-topbar .mt-brand{ padding:0; }
.st-key-lang-switch{ justify-content:flex-end; align-items:center; }
.st-key-lang-switch [data-testid="stBaseButton-secondary"],
.st-key-lang-switch [data-testid="stBaseButton-primary"]{
  min-height:1.85rem; padding:.05rem .6rem; border-radius:8px;
}
.st-key-lang-switch [data-testid="stBaseButton-secondary"] p,
.st-key-lang-switch [data-testid="stBaseButton-primary"] p{
  font-size:.78rem; font-weight:600; letter-spacing:.01em;
}
.st-key-lang-switch [data-testid="stBaseButton-secondary"] p{ color:var(--mt-ink-3); }
.st-key-lang-switch [data-testid="stBaseButton-primary"] p{ color:var(--mt-ink); }
/* The citizen's two tabs sit on the page gradient, so they need their own bar. */
.st-key-page-report [data-testid="stTabs"] [data-baseweb="tab-list"]{
  gap:.35rem; border-bottom:1px solid var(--mt-line-soft);
}
.st-key-page-report [data-testid="stTabs"] button[role="tab"]{
  padding:.45rem .85rem; font-size:.88rem; font-weight:600;
}

/* --- hero --- */
.st-key-hero, .st-key-track-hero{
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
.st-key-defects-card, .st-key-ready-card, .st-key-storage-card, .st-key-clusters-card,
.st-key-export-card,
.st-key-detail-photo, .st-key-detail-analysis, .st-key-detail-nearby,
.st-key-detail-defect, .st-key-track-card, .st-key-track-check, .st-key-track-history{
  background:var(--mt-surface); border:1px solid var(--mt-line); border-radius:var(--mt-radius);
  padding:1.35rem 1.4rem 1.4rem; box-shadow:var(--mt-shadow); gap:.75rem !important;
}
.mt-card-head{ display:flex; align-items:baseline; justify-content:space-between; gap:1rem; margin-bottom:.15rem; }
.mt-card-head h3{ margin:0; font-size:1rem; font-weight:600; color:var(--mt-ink); letter-spacing:-.01em; }
.mt-card-head .mt-side{ font-size:.78rem; color:var(--mt-ink-3); }
.mt-note{ font-size:.8rem !important; color:var(--mt-ink-3) !important; line-height:1.55 !important; margin:.35rem 0 0 !important; }
/* The repair question on the tracking page: the sentence that explains it gets
   its own line with room to wrap, and the two answers sit below it as one row
   of equal buttons. Without the bottom margin the row of buttons closed up
   against the text and the two ran into each other. */
.st-key-track-check .mt-note{ margin:.35rem 0 1rem !important; }
.st-key-track-check [data-testid="stHorizontalBlock"]{ gap:1rem !important; align-items:stretch; }
.st-key-track-check [data-testid="stColumn"] [data-testid="stElementContainer"],
.st-key-track-check [data-testid="stColumn"] [data-testid="stButton"],
.st-key-track-check [data-testid="stColumn"] button{ width:100% !important; }
/* Lines that sit on the page gradient rather than on a card - the tracking
   field's label and example, and the hint under its button. The theme's ink is
   only about 1.6:1 against the sand and cream bands, so these are set in the
   palette's darkest tone and bolded instead: plain text on the page, no box. */
.mt-hint{
  background:none; border:0; padding:0; margin:.45rem 0 0 !important;
  color:var(--mt-canvas) !important; font-size:.9rem !important;
  font-weight:600 !important; line-height:1.6 !important;
}
.st-key-track-form [data-testid="stWidgetLabel"] p{
  color:var(--mt-canvas) !important; font-weight:700 !important;
  font-size:.9rem !important; letter-spacing:.01em; line-height:1.5 !important;
}
/* The report number once a report is sent: the one thing the citizen must keep.
   Plain text on the card, set large and bold, so it reads at a glance without
   a panel of its own. */
.mt-receipt{
  display:flex; flex-direction:column; gap:.2rem; align-items:flex-start;
  margin-bottom:.35rem;
}
.mt-receipt p.mt-receipt-label{
  margin:0; font-size:.72rem; font-weight:700; letter-spacing:.1em;
  text-transform:uppercase; color:var(--mt-ink-2); line-height:1.4;
}
.mt-receipt p.mt-receipt-number{
  margin:0; font-family:var(--mt-mono); font-size:1.9rem; font-weight:700;
  letter-spacing:.03em; color:var(--mt-ink); line-height:1.2;
}
.mt-receipt p.mt-receipt-note{
  margin:0; font-size:.85rem; color:var(--mt-ink-2); line-height:1.5;
}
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
@media (max-width:900px){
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
.st-key-page-report, .st-key-page-specialists{ direction:rtl; }
/* The top bar follows the page: the brand moves right, the switch to the left. */
.st-key-topbar{ direction:rtl; }
[data-testid="stMainBlockContainer"] :is(h1,h2,h3,h4,h5,h6){ text-align:right !important; line-height:1.45; }
[data-testid="stMainBlockContainer"] h1{ font-size:1.85rem; line-height:1.85 !important; letter-spacing:0 !important; margin:0 0 .5rem; }
.mt-lede{ line-height:1.95 !important; }
[data-testid="stMetricLabel"], [data-testid="stMetricValue"], [data-testid="stCaptionContainer"]{
  text-align:right !important;
}
.mt-table th{ text-align:start; }
.mt-table td.mt-num, .mt-table td.mt-box, .mt-bar-value{ text-align:end; }
/* Streamlit's own CSS pins these blocks to text-align:left, which leaves RTL
   text hugging the wrong edge and breaks the wrap of the storage note. */
.mt-brand, .mt-brand span, .mt-brand-name, .mt-brand-sub,
.mt-note, .mt-lede, .mt-hint, .mt-card-head, .mt-steps{ text-align:start !important; }
.mt-table{ text-align:start; }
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


def _yes_no(flag: bool, lang: str) -> str:
    return t("common.yes" if flag else "common.no", lang)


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


def _clean_upload_dir() -> None:
    """Remove the temp folder the current upload was written into."""
    _discard_upload_dir(st.session_state.pop("upload_dir", None))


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
    # A new photo replaces the last one, so its temp folder goes with it.
    _clean_upload_dir()
    upload_dir = _new_upload_dir()
    st.session_state["upload_dir"] = str(upload_dir)
    source = upload_dir / f"upload_{digest[:10]}{suffix}"
    source.write_bytes(data)

    with st.spinner(t("report.spinner", lang)):
        try:
            weights = model_weights()
        except Exception as exc:
            st.error(t("error.model_download", lang, problem=str(exc)[:160]))
            _clean_upload_dir()
            return None
        try:
            # Called through the module, not a name bound at import: the
            # detector stays swappable in a test that runs after this module
            # was first imported.
            result = detection.detect_road_damage(
                source, model_path=weights, output_dir=str(ANNOTATED_DIR)
            )
        except DetectionError as exc:
            st.error(_detection_error_message(exc, lang))
            detail = str(exc).strip()
            if detail:
                # The short reason, so whoever runs the demo can act on it.
                st.caption(detail[:400])
            _clean_upload_dir()
            return None

    cached = {
        "digest": digest,
        "payload": result.to_dict(),
        "annotated": result.annotated_image_path,
        "source": str(source),
        "data": data,
        "name": uploaded.name,
    }
    st.session_state["detection"] = cached
    st.session_state.pop("saved", None)  # a new photo starts a new report
    return cached


# --- Saving --------------------------------------------------------------
# Set once when the model cannot be loaded, so a batch of photos does not
# retry the download for every row.
_IMPORT_DETECTION_PROBLEM = ""


def import_detection(data: bytes, name: str) -> dict:
    """Detect on one imported photo. Raises when the detector cannot run.

    A row whose photo cannot be analysed is still imported; the batch reports
    the failure and keeps the row's place, type and note.
    """
    global _IMPORT_DETECTION_PROBLEM
    if _IMPORT_DETECTION_PROBLEM:
        raise RuntimeError(_IMPORT_DETECTION_PROBLEM)
    try:
        weights = model_weights()
    except Exception as exc:
        _IMPORT_DETECTION_PROBLEM = f"{type(exc).__name__}: {exc}"[:200]
        raise
    suffix = Path(name or "photo.jpg").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"}:
        suffix = ".jpg"
    # The detector needs a file, so the row's photo goes through the same temp
    # folder rules as a citizen's upload: removed as soon as the detector is
    # done with it, whether it found anything or not.
    folder = _new_upload_dir()
    try:
        source = folder / f"import{suffix}"
        source.write_bytes(data)
        result = detection.detect_road_damage(
            source, model_path=weights, output_dir=str(ANNOTATED_DIR)
        )
        return result.to_dict()
    finally:
        _discard_upload_dir(folder)


def _stored_photo(data: bytes | None) -> tuple[bytes | None, str]:
    """Shrink the photo before it is stored; keep it as it came if that fails."""
    if not data:
        return None, "image/jpeg"
    try:
        return prepare_photo(data)
    except Exception:
        return data, "image/jpeg"


def save_report(
    payload: dict,
    detection: dict,
    latitude: float,
    longitude: float,
    matches: list,
    comment: str = "",
    *,
    image_bytes: bytes | None = None,
    image_mime: str | None = None,
    photo_hash: str | None = None,
    device_key: str | None = None,
    credibility_read: dict | None = None,
    place: dict | None = None,
) -> dict:
    """Store the photo and the report through database.py; returns the saved row.

    The picture goes into the database with the report (so the two can never be
    separated by a restart), and a copy stays on disk for a local run. The
    photo bytes, its fingerprint and the credibility read are passed in when
    the page has already worked them out (it needs the fingerprint before the
    row exists); anything missing is worked out here.
    """
    source_path = detection["source"]
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    stored = IMAGES_DIR / Path(source_path).name
    try:
        if not stored.exists():
            shutil.copyfile(source_path, stored)
    except OSError:
        stored = Path(source_path)
    if image_bytes is None:
        image_bytes, image_mime = _stored_photo(detection.get("data"))
    if photo_hash is None:
        photo_hash = credibility.perceptual_hash(image_bytes)
    report_data = {
        "image_path": str(stored),
        "detections": payload.get("detections") or [],
        "latitude": latitude,
        "longitude": longitude,
        "is_duplicate": bool(matches),
        "comment": comment,
        "image_width": payload.get("image_width"),
        "image_height": payload.get("image_height"),
        "photo_hash": photo_hash,
        "device_key": device_key,
        "credibility": credibility_read,
        "place": place,
    }
    report = database.create_report(
        report_data, image_bytes=image_bytes, image_mime=image_mime
    )
    if stored != Path(source_path):
        # The bytes are in the database now, so the temp copy has done its job.
        # (A failed save keeps it: the citizen can press send again, and the
        # photo they are looking at is still there.)
        _clean_upload_dir()
    return report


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


def _open_report(report_id: str) -> None:
    """Open one report on the specialists' page."""
    st.session_state[OPEN_KEY] = report_id


# --- Page 1: the visitor's report ---------------------------------------
def page_report(lang: str) -> None:
    """The citizen's page: photo, place, send. No analysis is shown here.

    The detector still runs on the photo - it is what groups the report with
    the other reports of the same damage and warns the specialists about a
    possible duplicate - but what it found is a specialist's tool. The citizen
    sees that their report was received, and nothing technical.
    """
    hero("report.title", "hero.eyebrow", "report.subtitle", lang, steps=True)

    ok, problem = storage_status(lang)
    if not ok:
        st.warning(t("report.storage_warning", lang, problem=problem))

    saved = st.session_state.get("saved")
    if saved:
        _show_saved(saved, lang)
        return

    upload_round = st.session_state.get("upload_round", 0)
    with st.container(key="upload-card"):
        _html(_card_head(t("upload.title", lang), t("upload.hint", lang)))
        uploaded = st.file_uploader(
            t("report.uploader", lang),
            type=["jpg", "jpeg", "png"],
            key=f"photo_{upload_round}",
            label_visibility="collapsed",
            # The page's own limit, stated by the widget itself: without this
            # the dropzone promises the server's 200 MB while the app refuses
            # anything over MAX_UPLOAD_MB.
            max_upload_size=MAX_UPLOAD_MB,
        )
        if uploaded is None:
            _html(empty_state(t("upload.empty_title", lang), t("upload.empty_body", lang), lang))

    if uploaded is not None and _upload_too_large(uploaded):
        # Refused here, before the photo is written out or the detector sees it.
        st.error(t("upload.too_large", lang, limit=MAX_UPLOAD_MB))
        return

    detection = run_detection(uploaded, lang) if uploaded is not None else None
    if detection is None:
        return

    payload = detection["payload"]

    with st.container(key="ready-card"):
        _html(_card_head(t("report.photo_ready", lang)))
        photo_column, note_column = st.columns([1, 1.1], gap="medium")
        with photo_column:
            st.image(detection["source"], width=320)
        with note_column:
            _html(
                f"<p class='mt-note' dir='{_direction(lang)}'>"
                f"{escape(t('report.analysis_elsewhere', lang))}</p>"
            )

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
            # Too many reports from one device in a short time is spam; the
            # message says how long to wait. Nothing about the report's content
            # is looked at, so a second report of another pothole counts the same.
            if spam_guard.blocked(lang):
                return

            existing, _ = load_reports()
            candidate = {
                "detections": payload.get("detections") or [],
                "latitude": latitude,
                "longitude": longitude,
            }
            matches = logic.find_possible_duplicates(candidate, existing)

            # What about this report is worth a second look, worked out before
            # the save so it is stored with the report (app/reports/
            # credibility.py). Nothing here can refuse the report: the citizen
            # gets a number either way, and the specialists get the reasons.
            stored_bytes, stored_mime = _stored_photo(detection.get("data"))
            photo_hash = credibility.perceptual_hash(stored_bytes)
            # The street and area, in both languages, so the specialists' table
            # and the CSV can be acted on without opening a map. Bounded: a
            # service that is slow leaves the coordinates alone on the row.
            place = places.for_point(
                latitude, longitude, budget=SUBMIT_LOOKUP_BUDGET_SECONDS
            )
            device = spam_guard.device_key()
            read = credibility.assess(
                {
                    "photo_hash": photo_hash,
                    "device_key": device,
                    "latitude": latitude,
                    "longitude": longitude,
                    "comment": comment,
                    "detections": payload.get("detections") or [],
                    "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                },
                existing,
                on_a_road=credibility_view.road_presence_at(
                    [(latitude, longitude)], budget=SUBMIT_LOOKUP_BUDGET_SECONDS
                )[0],
            )

            try:
                report = save_report(
                    payload,
                    detection,
                    latitude,
                    longitude,
                    matches,
                    comment,
                    image_bytes=stored_bytes,
                    image_mime=stored_mime,
                    photo_hash=photo_hash,
                    device_key=device,
                    credibility_read=read,
                    place=place,
                )
            except Exception as exc:
                st.error(t("report.save_failed", lang, problem=str(exc)[:200]))
                return

            spam_guard.note_sent()
            results = notify_new_report(report, config.settings(), lang)
            st.session_state["saved"] = {
                "report": report,
                "matches": matches,
                "notifications": results,
                "specialists": specialists_prepared(report, config.settings(), lang),
            }
            st.rerun()


def _show_saved(saved: dict, lang: str) -> None:
    """What the citizen sees after sending: received, and what happens next."""
    report = saved["report"]
    with st.container(key="saved-card"):
        _html(
            f"<div class='mt-receipt' dir='{_direction(lang)}'>"
            f"<p class='mt-receipt-label'>{escape(t('report.number_label', lang))}</p>"
            f"<p class='mt-receipt-number'>"
            f"{escape(logic.ltr(logic.report_label(report)))}</p>"
            f"<p class='mt-receipt-note'>{escape(t('report.keep_number', lang))}</p>"
            "</div>"
        )
        st.success(t("report.saved", lang))
        st.caption(
            t(
                "report.saved_at",
                lang,
                time=logic.ltr(logic.format_local_time(report.get("timestamp"))),
            )
        )
        st.markdown(t("report.thanks", lang))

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


def _selected_rows(event) -> list[int]:
    """Row indices from a selectable dataframe, on every Streamlit shape."""
    selection = getattr(event, "selection", None)
    if selection is None and isinstance(event, dict):
        selection = event.get("selection")
    if selection is None:
        return []
    rows = getattr(selection, "rows", None)
    if rows is None and isinstance(selection, dict):
        rows = selection.get("rows")
    return [int(index) for index in (rows or [])]


def _remote_storage() -> bool:
    """True when reports live in the remote database, not in a file in the app."""
    return database is not None and database.storage_backend() == "postgres"


def _storage_card(lang: str) -> None:
    """Say where the reports are kept, in words the team can act on."""
    with st.container(key="storage-card"):
        _html(_card_head(t("storage.title", lang)))
        if _remote_storage():
            host = storage.host_of(storage.database_url()) or "remote"
            st.caption(t("storage.postgres", lang, host=logic.ltr(host)))
        else:
            st.caption(t("storage.sqlite", lang))


def page_specialists(lang: str) -> None:
    if not _specialists_gate(lang):
        return

    reports, error = load_reports()

    # One report, opened from either table: photo, analysis, history, undo.
    open_id = st.session_state.get(OPEN_KEY)
    if open_id:
        report = next((row for row in reports if row.get("report_id") == open_id), None)
        if report is not None:
            render_report_page(
                report,
                lang,
                image_bytes=(
                    database.load_report_image(open_id) if database is not None else None
                ),
                others=[row for row in reports if row.get("report_id") != open_id],
                defects=database.get_defects() if database is not None else [],
            )
            return
        st.session_state.pop(OPEN_KEY, None)

    hero("spec.title", "spec.eyebrow", "spec.lede", lang)
    if not _remote_storage():
        # Only true for the local file: the remote database keeps them for good.
        with st.container(key="demo-note"):
            st.caption(t("spec.demo_note", lang))

    if error:
        st.warning(t("spec.load_error", lang, problem=error))

    if not reports:
        with st.container(key="empty-card"):
            _html(empty_state(t("spec.empty_title", lang), t("spec.empty_body", lang), lang, "pin"))
            # A link, not a button: the pages are registered with
            # st.navigation, and a page link is the one navigation call that
            # resolves a registered page.
            st.page_link(CITIZEN_PAGE, label=t("spec.empty_cta", lang))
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

        _storage_card(lang)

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
            images = (
                database.load_report_images([row.get("report_id") for row in reports])
                if database is not None
                else {}
            )
            _render_map(logic.map_html(reports, lang, images=images), 520)
            if database is None or database.storage_backend() != "postgres":
                _html(
                    f"<p class='mt-note' dir='{_direction(lang)}'>"
                    f"{escape(t('spec.storage_note', lang))}</p>"
                )

        # The street and area of each report, named once and stored: a row
        # nobody has named yet shows its coordinates until the next render.
        named = places_view.ensure(reports)
        rows = logic.report_rows(
            reports, lang, label=lambda name: friendly_name(name, lang), places=named
        )
        # The table shows MTB-0007; opening a report needs its stored id.
        row_ids = logic.report_ids(reports)
        if rows:
            with st.container(key="table-card"):
                _html(_card_head(t("spec.table_title", lang), str(len(rows))))
                picked_event = st.dataframe(
                    rows,
                    hide_index=True,
                    use_container_width=True,
                    height=min(430, 40 + 35 * len(rows)),
                    on_select="rerun",
                    selection_mode="single-row",
                    key="reports-table",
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
                picked = _selected_rows(picked_event)
                if picked and 0 <= picked[0] < len(row_ids):
                    chosen = row_ids[picked[0]]
                    if chosen:
                        # Clear the tick first, so coming back to the list does
                        # not reopen the same report on the next rerun.
                        st.session_state.pop("reports-table", None)
                        st.session_state[OPEN_KEY] = str(chosen)
                        st.rerun()
                st.caption(t("detail.pick", lang))

        render_export(
            lang,
            reports,
            database.get_defects() if database is not None else [],
            named=named,
        )

        with st.container(key="defects-card"):
            _html(_card_head(t("defects.title", lang)))
            render_defects(lang, reports, images)

        render_clusters(
            lang,
            reports,
            database.get_defects() if database is not None else [],
            open_report=_open_report,
        )

    render_bulk_import(
        lang, detect=import_detection, image_dir=IMAGES_DIR
    )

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
# app.py registers the two page functions below as the app's pages, so the
# shell here only draws what both pages share: the stylesheet, the brand, and
# the EN / عربي switch. There is no sidebar and no page menu anywhere.
def _set_language(code: str) -> None:
    """The EN / عربي switch: the one control that changes the language."""
    st.session_state["language_choice"] = code


def _current_language() -> str:
    """The language picked on either page; English until someone picks."""
    lang = st.session_state.get("language_choice", DEFAULT_LANGUAGE)
    return lang if lang in LANGUAGES else DEFAULT_LANGUAGE


def _brand_html(lang: str) -> str:
    return (
        f"<div class='mt-brand' dir='{_direction(lang)}'>{MARK_SVG}<span>"
        f"<span class='mt-brand-name'>{escape(t('app.name', lang))}</span>"
        f"<span class='mt-brand-sub'>{escape(t('brand.sub', lang))}</span>"
        "</span></div>"
    )


def _top_bar(lang: str) -> None:
    """The brand and the EN / عربي switch, at the top of both pages.

    Each language names itself on the switch, so it reads the same in both.
    """
    with st.container(key="topbar"):
        brand, switch = st.columns([4, 1], vertical_alignment="center")
        with brand:
            _html(_brand_html(lang))
        with switch:
            with st.container(
                key="lang-switch",
                horizontal=True,
                horizontal_alignment="right",
                gap="small",
            ):
                for code, label in SWITCH_LABELS.items():
                    st.button(
                        label,
                        key=f"lang-{code}",
                        type="primary" if code == lang else "secondary",
                        on_click=_set_language,
                        args=(code,),
                    )


def citizen_page() -> None:
    """The citizen page at the app's root: report the damage, or track a report.

    Both citizen jobs live here, in two tabs: the report flow the public already
    uses, and the lookup that tells someone where their report got to.
    """
    lang = _current_language()
    _style(lang)
    _top_bar(lang)
    with st.container(key="page-report"):
        report_tab, track_tab = st.tabs([t("nav.report", lang), t("nav.track", lang)])
        with report_tab:
            page_report(lang)
            st.caption(t("footer.note", lang))
        with track_tab:
            render_track_page(lang)


def specialists_page() -> None:
    """The specialists' page at /specialists: the access code, then the board."""
    lang = _current_language()
    _style(lang)
    _top_bar(lang)
    with st.container(key="page-specialists"):
        page_specialists(lang)
