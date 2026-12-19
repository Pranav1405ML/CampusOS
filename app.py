"""Streamlit dashboard for the existing timetable agent. Keeps the current DB and Gemini tool flow."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from db import PROJECT_DIR, SessionLocal
from models import Faculty, Room, TimetableEntry
from agent import ask_agent, MODEL
from setup_db import import_workbook

load_dotenv(PROJECT_DIR / ".env")
st.set_page_config(page_title="CampusIQ | Timetable Assistant", page_icon="🎓", layout="wide", initial_sidebar_state="expanded")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

/* Global light theme: explicitly set foreground colors so dark-theme
   browser/Streamlit defaults cannot make text disappear on white cards. */
:root {
  color-scheme: light;
  --campus-ink: #17243b;
  --campus-muted: #53627a;
  --campus-soft: #6b7890;
  --campus-border: #dce3ee;
  --campus-surface: #ffffff;
}
html, body, [class*="css"], .stApp {
  font-family: 'DM Sans', sans-serif !important;
}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
  background: #f4f6fb !important;
  color: var(--campus-ink) !important;
}
[data-testid="stMain"] .block-container {
  color: var(--campus-ink) !important;
  padding-top: 2rem;
  padding-bottom: 3rem;
  max-width: 1440px;
}

/* Main content typography */
[data-testid="stMain"] h1, [data-testid="stMain"] h2,
[data-testid="stMain"] h3, [data-testid="stMain"] h4,
[data-testid="stMain"] [data-testid="stMarkdown"] h1,
[data-testid="stMain"] [data-testid="stMarkdown"] h2,
[data-testid="stMain"] [data-testid="stMarkdown"] h3 {
  color: #17243b !important;
  font-family: 'Manrope', sans-serif !important;
  font-weight: 800 !important;
  letter-spacing: -0.025em;
  opacity: 1 !important;
}
[data-testid="stMain"] p, [data-testid="stMain"] li,
[data-testid="stMain"] label, [data-testid="stMain"] span,
[data-testid="stMain"] [data-testid="stMarkdown"] {
  opacity: 1 !important;
}
[data-testid="stMain"] p, [data-testid="stMain"] li {
  color: #34435b !important;
}
[data-testid="stMain"] label,
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {
  color: #293951 !important;
  font-weight: 600 !important;
}
[data-testid="stMain"] [data-testid="stCaptionContainer"],
[data-testid="stMain"] .small-muted {
  color: #596982 !important;
}

/* Sidebar */
[data-testid="stSidebar"] {
  background: #101a32 !important;
  border-right: 1px solid #263452;
}
[data-testid="stSidebar"] * { color: #eef3ff !important; opacity: 1 !important; }
[data-testid="stSidebar"] .stButton button {
  background: #1b2948 !important;
  border: 1px solid #344565 !important;
  color: #fff !important;
  border-radius: 10px;
}
[data-testid="stSidebar"] .stButton button:hover {
  background: #26395f !important;
  border-color: #819ac8 !important;
}

/* Dashboard surfaces */
.eyebrow {
  color: #536784 !important;
  text-transform: uppercase;
  letter-spacing: .13em;
  font-size: .72rem;
  font-weight: 800;
}
.hero {
  background: linear-gradient(115deg,#14213d 0%,#243d68 100%);
  padding: 28px 32px;
  border-radius: 20px;
  color: #ffffff !important;
  margin-bottom: 24px;
  box-shadow: 0 12px 32px rgba(23,42,78,.13);
}
[data-testid="stMain"] .hero h1 { color: #ffffff !important; margin: 5px 0 7px; font-size: 2rem; }
[data-testid="stMain"] .hero p { color: #e5edfb !important; margin: 0; }
.metric, .section-card {
  background: #ffffff !important;
  color: #17243b !important;
  border: 1px solid #dce3ee;
  border-radius: 16px;
  box-shadow: 0 4px 14px rgba(23,42,78,.045);
}
.metric { padding: 18px 20px; }
.section-card { padding: 20px 22px; }
.metric-label { color: #53627a !important; font-size: .85rem; font-weight: 700; }
.metric-value {
  color: #14213d !important;
  font-family: 'Manrope', sans-serif;
  font-weight: 800;
  font-size: 1.9rem;
  margin-top: 4px;
}
.metric-note { color: #596982 !important; font-size: .78rem; margin-top: 2px; }
.section-card b { color: #17243b !important; }
.section-card .small-muted { color: #53627a !important; }

/* Chat messages and chat input: avoid white-on-white text */
[data-testid="stChatMessage"] {
  background: #ffffff !important;
  color: #17243b !important;
  border: 1px solid #dce3ee !important;
  border-radius: 14px;
  padding: 14px;
}
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li,
[data-testid="stChatMessage"] div,
[data-testid="stChatMessage"] span {
  color: #26364e !important;
  opacity: 1 !important;
}
[data-testid="stChatInput"] textarea,
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea,
[data-testid="stSelectbox"] [data-baseweb="select"] *,
[data-testid="stMultiSelect"] [data-baseweb="select"] * {
  color: #17243b !important;
  -webkit-text-fill-color: #17243b !important;
  background-color: #ffffff !important;
}
[data-testid="stChatInput"] textarea::placeholder,
[data-testid="stTextInput"] input::placeholder,
[data-testid="stTextArea"] textarea::placeholder {
  color: #687790 !important;
  -webkit-text-fill-color: #687790 !important;
  opacity: 1 !important;
}
[data-testid="stChatInput"] {
  background: #ffffff !important;
  border: 1px solid #cbd5e3 !important;
  border-radius: 14px !important;
}

/* Buttons, tables, expanders, alerts */
.stButton button, .stDownloadButton button,
.stFormSubmitButton button {
  color: #ffffff !important;
  background: #315fbd !important;
  border: 1px solid #315fbd !important;
  border-radius: 10px !important;
  font-weight: 700 !important;
}
.stButton button:hover, .stDownloadButton button:hover {
  background: #244f9f !important;
  border-color: #244f9f !important;
}
[data-testid="stDataFrame"] {
  border: 1px solid #dce3ee;
  border-radius: 12px;
  overflow: hidden;
}

[data-testid="stMain"] [data-testid="stExpander"],
[data-testid="stMain"] [data-testid="stExpander"] details {
    background: #ffffff !important;
    border: 1px solid #dce3ee !important;
    border-radius: 12px !important;
}

[data-testid="stMain"] [data-testid="stExpander"] summary,
[data-testid="stMain"] [data-testid="stExpander"] summary *,
[data-testid="stMain"] [data-testid="stExpander"] summary svg {
    color: #17243b !important;
    fill: #17243b !important;
    font-weight: 700 !important;
    opacity: 1 !important;
}


[data-testid="stAlert"] * { opacity: 1 !important; }
hr { border-color: #dce3ee !important; }
.small-muted { color: #596982 !important; font-size: .86rem; }
</style>
""", unsafe_allow_html=True)


def db_stats():
    with SessionLocal() as s:
        return {
            "faculty": s.scalar(select(func.count()).select_from(Faculty)) or 0,
            "rooms": s.scalar(select(func.count()).select_from(Room)) or 0,
            "sessions": s.scalar(select(func.count()).select_from(TimetableEntry)) or 0,
            "divisions": len(s.scalars(select(TimetableEntry.division).distinct()).all()),
        }


def schedule_frame(day: str | None = None, division: str | None = None):
    with SessionLocal() as s:
        stmt = select(TimetableEntry).order_by(TimetableEntry.day, TimetableEntry.start_period, TimetableEntry.division)
        if day and day != "All days": stmt = stmt.where(TimetableEntry.day == day)
        if division and division != "All divisions": stmt = stmt.where(TimetableEntry.division == division)
        rows = s.scalars(stmt).all()
        result = []
        for e in rows:
            f = s.get(Faculty, e.faculty_id) if e.faculty_id else None
            result.append({"Day":e.day,"Division":e.division,"Periods":f"{e.start_period}" if e.start_period == e.end_period else f"{e.start_period}–{e.end_period}","Subject":e.subject,"Type":e.activity_type,"Faculty":f.abbr if f else "—","Room":e.room_code or "—","Batch":e.batch or "—"})
        return pd.DataFrame(result)


def ensure_client():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key or key == "replace_me": return None
    from google import genai
    return genai.Client(api_key=key)


with st.sidebar:
    st.markdown("<div style='padding:10px 4px 22px'><div style='font-size:1.8rem'>◈</div><div style='font-family:Manrope;font-size:1.25rem;font-weight:800'>CampusIQ</div><div style='font-size:.75rem;color:#9eacc8'>TIMETABLE INTELLIGENCE</div></div>", unsafe_allow_html=True)
    page = st.radio("WORKSPACE", ["Overview", "AI Assistant", "Timetable", "Data & Upload"], label_visibility="visible")
    st.markdown("---")
    st.markdown(f"<div class='small-muted'>ACTIVE MODEL</div><div style='font-weight:700'>{MODEL}</div>", unsafe_allow_html=True)
    st.markdown("<div style='margin-top:18px;font-size:.75rem;color:#91a0bd'>Availability is calculated from the currently imported timetable. Periods are numbered; no clock-time mapping is configured.</div>", unsafe_allow_html=True)

try:
    stats = db_stats()
    db_ready = stats["sessions"] > 0
except SQLAlchemyError:
    stats = {"faculty":0,"rooms":0,"sessions":0,"divisions":0}; db_ready = False

if page == "Overview":
    st.markdown("<div class='hero'><div class='eyebrow' style='color:#a9bee7'>COLLEGE RESOURCE INTELLIGENCE</div><h1>Your timetable, understood.</h1><p>Ask natural-language questions. Find availability. Explore schedules with confidence.</p></div>", unsafe_allow_html=True)
    st.markdown("### Workspace overview")
    cols = st.columns(4)
    for col, label, key, note in zip(cols, ["Faculty members","Rooms & labs","Scheduled sessions","Divisions"], ["faculty","rooms","sessions","divisions"], ["Imported faculty directory","Available spaces tracked","Across the imported workbook","Unique class divisions"]):
        col.markdown(f"<div class='metric'><div class='metric-label'>{label}</div><div class='metric-value'>{stats[key]:,}</div><div class='metric-note'>{note}</div></div>", unsafe_allow_html=True)
    st.write("")
    left, right = st.columns([1.25, .75], gap="large")
    with left:
        st.markdown("### Ask CampusIQ")
        st.markdown("<div class='section-card'><b>Turn timetable questions into clear answers.</b><p class='small-muted'>Use the AI Assistant to check a faculty member, room, or division schedule. Results are grounded in your imported database.</p></div>", unsafe_allow_html=True)
        if st.button("Open AI Assistant →", type="primary", use_container_width=True): st.session_state["nav_to_chat"] = True; st.rerun()
    with right:
        st.markdown("### Quick examples")
        for q in ["Is Professor Pramod free on Monday during period 3?", "Is room H309 free on Tuesday during periods 4 to 5?", "Show me the timetable for SY A on Monday."]:
            st.markdown(f"<div class='section-card' style='padding:12px 15px;margin-bottom:9px;font-size:.87rem'>“{q}”</div>", unsafe_allow_html=True)
    st.markdown("### Recent timetable snapshot")
    df = schedule_frame()
    if not df.empty: st.dataframe(df.head(8), use_container_width=True, hide_index=True)
    else: st.info("No timetable has been imported yet. Open Data & Upload to get started.")

elif page == "AI Assistant" or st.session_state.pop("nav_to_chat", False):
    st.markdown("<div class='eyebrow'>NATURAL-LANGUAGE QUERY</div><h1>AI Assistant</h1><p class='small-muted'>Ask about schedules, faculty availability, or room availability. Try “What about Tuesday?” after a schedule or room question. Follow-ups use up to four recent exchanges.</p>", unsafe_allow_html=True)
    if not db_ready:
        st.warning("The timetable database is empty. Import a validated Excel workbook in Data & Upload first.")
    client = ensure_client()
    if client is None: st.info("Schedule, room and lab examples work offline. Other questions require GEMINI_API_KEY.")
    if "chat_history" not in st.session_state: st.session_state.chat_history = []
    for item in st.session_state.chat_history:
        with st.chat_message(item["role"]): st.markdown(item["content"])
    prompts = ["Show me the timetable for SY A on Monday.","Is Professor Pramod free on Monday during period 3?","Is room H309 free on Tuesday during periods 4 to 5.","Find available labs on Wednesday during period 7."]
    with st.expander("Try an example question", expanded=not st.session_state.chat_history):
        pcols = st.columns(2)
        for i, prompt in enumerate(prompts):
            if pcols[i%2].button(prompt, key=f"example_{i}", use_container_width=True):
                st.session_state.pending_prompt = prompt; st.rerun()
    prompt = st.chat_input("Ask about faculty, classrooms, labs, or divisions…", disabled=not db_ready)
    prompt = prompt or st.session_state.pop("pending_prompt", None)
    if prompt:
        st.session_state.chat_history.append({"role":"user","content":prompt})
        with st.chat_message("user"): st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Checking the timetable database…"):
                turns = st.session_state.get("assistant_turns", [])
                try:
                    answer = ask_agent(client, prompt, turns)
                except ValueError as exc:
                    answer = str(exc)
                except Exception:
                    answer = "I couldn't complete that request. Check your API key, model access, and connection."
                else:
                    st.session_state.assistant_turns = (turns + [{"question": prompt, "answer": answer}])[-4:]
            st.markdown(answer)
        st.session_state.chat_history.append({"role":"assistant","content":answer})
    if st.session_state.chat_history and st.button("Clear conversation"):
        st.session_state.chat_history = []
        st.session_state.assistant_turns = []
        st.rerun()

elif page == "Timetable":
    st.markdown("<div class='eyebrow'>SCHEDULE EXPLORER</div><h1>Timetable</h1><p class='small-muted'>Browse the currently imported schedule. Period numbers follow the source workbook.</p>", unsafe_allow_html=True)
    if not db_ready: st.info("No timetable data found. Import a workbook in Data & Upload.")
    else:
        all_df = schedule_frame()
        days = ["All days"] + sorted(all_df["Day"].dropna().unique().tolist())
        divisions = ["All divisions"] + sorted(all_df["Division"].dropna().unique().tolist())
        f1,f2 = st.columns(2)
        day = f1.selectbox("Day", days)
        division = f2.selectbox("Division", divisions)
        df = schedule_frame(day, division)
        st.markdown(f"**{len(df)} scheduled entries**")
        st.dataframe(df, use_container_width=True, hide_index=True, height=520)
        st.download_button("Download filtered timetable (CSV)", df.to_csv(index=False).encode("utf-8"), file_name="timetable_export.csv", mime="text/csv")

elif page == "Data & Upload":
    st.markdown("<div class='eyebrow'>DATA MANAGEMENT</div><h1>Timetable data</h1><p class='small-muted'>Validate and import the flat Excel workbook used by the existing MVP.</p>", unsafe_allow_html=True)
    st.info("Expected workbook structure: Faculty, Rooms, and Timetable sheets. The importer validates the workbook before replacing imported records.")
    uploaded = st.file_uploader("Upload timetable workbook (.xlsx)", type=["xlsx"], help="Uses the existing excel_ingestion.py validation and transactional importer.")
    if uploaded and st.button("Validate & import workbook", type="primary"):
        suffix = Path(uploaded.name).suffix or ".xlsx"
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(uploaded.getvalue()); temp_path = Path(tmp.name)
            with st.spinner("Validating workbook and importing records…"):
                import_workbook(temp_path, validate_only=False)
            st.session_state.chat_history = []
            st.session_state.assistant_turns = []
            st.success("Workbook imported successfully. Dashboard data has been refreshed.")
            st.rerun()
        except Exception as exc: st.error(f"Import failed. Existing imported records were not partially replaced.\n\n{exc}")
        finally:
            if temp_path and temp_path.exists(): temp_path.unlink()
    st.markdown("### Current imported data")
    if db_ready:
        c1,c2,c3,c4=st.columns(4)
        for col,label,key in zip([c1,c2,c3,c4],["Faculty","Rooms","Sessions","Divisions"],["faculty","rooms","sessions","divisions"]):
            col.metric(label, stats[key])
        with SessionLocal() as s:
            unverified = s.scalars(select(Faculty).where(Faculty.verified == False).order_by(Faculty.abbr)).all()  # noqa: E712
            if unverified:
                st.warning("Some faculty name mappings are unverified in the source workbook. Person-specific availability must not be treated as confirmed for these entries.")
                st.dataframe(pd.DataFrame([{"Abbreviation":x.abbr,"Workbook name":x.full_name,"Verified":x.verified} for x in unverified]), hide_index=True, use_container_width=True)
        df = schedule_frame()
        st.download_button("Export full timetable (CSV)", df.to_csv(index=False).encode("utf-8"), file_name="full_timetable.csv", mime="text/csv")
    else: st.caption("No records currently imported.")

st.markdown("<div style='text-align:center;color:#9aa6b8;font-size:.75rem;padding-top:32px'>CampusIQ · AI-Assisted College Timetable & Academic Resource Decision Support</div>", unsafe_allow_html=True)
