import json
import os
import time
import uuid
from pathlib import Path

import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage

from agent_core import run, classify
from tools import GENERATED_DIR, OUTPUT_DIR

st.set_page_config(page_title="Research Agent", page_icon="🔬", layout="wide")

DATA_FILE = Path(__file__).parent / "projects.json"

# Two modes:
#  - LOCAL: your own PC, with GOOGLE_API_KEY in .env. Projects are saved to projects.json.
#  - PUBLIC: a deployed copy with no key on the server. Each visitor pastes their own Gemini key, which
#    lives only in their browser session; chats and files are not stored on the server.
LOCAL = bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"))


# ======================================================================
#  Storage: every project is one conversation, saved in projects.json
# ======================================================================
def load_data() -> dict:
    if LOCAL and DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"projects": [], "active": None}


def save_data() -> None:
    if not LOCAL:
        return
    DATA_FILE.write_text(json.dumps(st.session_state.data, ensure_ascii=False, indent=2), encoding="utf-8")


def new_project() -> None:
    p = {"id": uuid.uuid4().hex[:8], "name": "New project", "messages": []}
    st.session_state.data["projects"].insert(0, p)
    st.session_state.data["active"] = p["id"]
    save_data()


def active_project():
    for p in st.session_state.data["projects"]:
        if p["id"] == st.session_state.data["active"]:
            return p
    return None


if "data" not in st.session_state:
    st.session_state.data = load_data()
if "session_id" not in st.session_state:
    st.session_state.session_id = uuid.uuid4().hex[:12]
if "api_key" not in st.session_state:
    st.session_state.api_key = ""
if "pending" not in st.session_state:
    st.session_state.pending = False
if active_project() is None:
    if st.session_state.data["projects"]:
        st.session_state.data["active"] = st.session_state.data["projects"][0]["id"]
    else:
        new_project()


# ======================================================================
#  Agent
# ======================================================================
def out_dir() -> Path:
    """Local: generated/. Public: a private folder per visitor, so nobody sees anyone else's files."""
    return GENERATED_DIR if LOCAL else GENERATED_DIR / st.session_state.session_id


def list_generated() -> set:
    d = out_dir()
    return {p.name for p in d.glob("*")} if d.exists() else set()


def ask_agent(query: str, history: list):
    """Returns (answer_text, [names of files created during this turn])."""
    OUTPUT_DIR.set(out_dir())
    before = list_generated()
    answer = run(query, history, api_key=None if LOCAL else st.session_state.api_key)
    return answer, sorted(list_generated() - before)


MIME = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
ICON = {"pptx": "📊", "docx": "📄"}
KIND = {"pptx": "PowerPoint", "docx": "Word document"}


def render_files(names: list, key_prefix: str) -> None:
    """Show each generated file under the message, with a download button. You decide whether to keep it."""
    for i, name in enumerate(names):
        path = out_dir() / name
        if not path.exists():
            st.caption(f"{name} is no longer in the generated folder.")
            continue
        ext = path.suffix.lstrip(".").lower()
        data = path.read_bytes()
        st.markdown(
            f"<div class='filecard'><span class='fileicon'>{ICON.get(ext, '📎')}</span>"
            f"<span><b>{name}</b><br><small>{KIND.get(ext, ext.upper())} · {len(data) / 1024:.0f} KB</small></span></div>",
            unsafe_allow_html=True,
        )
        st.download_button("Download", data=data, file_name=name, mime=MIME.get(ext, "application/octet-stream"),
                           key=f"dl_{key_prefix}_{i}")


# ======================================================================
#  Style: clean white + blue accents
# ======================================================================
CSS = """
<style>
/* ---- clean up Streamlit ---- */
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stToolbarActions"], [data-testid="stMainMenu"], [data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] { display: none !important; }
header[data-testid="stHeader"] { background: transparent !important; }

:root { --blue: #2563eb; --blue-dark: #1d4ed8; --blue-soft: #eff4ff; --ink: #0f172a; --muted: #64748b; --line: #e2e8f0; }

.stApp, .stApp button, .stApp textarea, .stApp input {
    font-family: "Helvetica Neue", "Segoe UI", -apple-system, system-ui, sans-serif !important; }

/* ---- background: clean white ---- */
.stApp { background: #ffffff; color: var(--ink); }

/* ---- sidebar ---- */
[data-testid="stSidebar"] { background: #f8fafc !important; border-right: 1px solid var(--line); }
[data-testid="stSidebar"] > div { padding-top: .5rem; background: transparent !important; }
.brand { font-size: 1.15rem; font-weight: 500; letter-spacing: .01em; color: var(--blue); padding: .4rem .2rem 1rem; }
.section-label { font-size: .7rem; font-weight: 500; text-transform: uppercase; letter-spacing: .14em; color: var(--muted); margin: 1.2rem 0 .45rem .25rem; }

[data-testid="stSidebar"] .stButton > button, [data-testid="stSidebar"] .stButton > button > div { justify-content: flex-start !important; text-align: left !important; }
[data-testid="stSidebar"] .stButton > button {
    width: 100%; border-radius: 12px; padding: .55rem .8rem; font-size: .93rem; font-weight: 400;
    background: #ffffff; border: 1px solid var(--line); color: var(--ink); transition: background .2s, border-color .2s; }
[data-testid="stSidebar"] .stButton > button:hover { background: var(--blue-soft); border-color: #bfd2ff; color: var(--blue-dark); }
[data-testid="stSidebar"] .stButton > button[kind="primary"] { background: var(--blue-soft); border-color: #bfd2ff; color: var(--blue-dark); font-weight: 500; }
[data-testid="stSidebar"] .stButton > button p { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: left !important; }
[data-testid="stSidebar"] [data-testid="stExpander"] details { border: 1px solid var(--line) !important; border-radius: 12px; background: #ffffff; }
[data-testid="stSidebar"] [data-testid="stExpander"] summary { color: var(--muted); font-size: .9rem; }
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover { color: var(--blue); }
[data-testid="stSidebar"] input { background: #f1f5f9 !important; color: var(--ink) !important; border-radius: 10px !important; }

/* ---- main column ---- */
.block-container { position: relative; z-index: 1; max-width: 820px; padding: 2.5rem 1rem 10rem 1rem !important; }

/* ---- hero (empty project) ---- */
.hero { text-align: center; margin-top: 20vh; }
.hero h1 { font-size: 2.6rem; font-weight: 300; letter-spacing: -0.015em; margin: 0 0 .6rem; color: var(--blue); }
.hero p { color: var(--muted); font-size: 1rem; font-weight: 300; margin: 0; }

/* ---- messages: no avatars, no boxes ---- */
[data-testid="stChatMessage"] { background: transparent !important; border: none !important; padding: .6rem 0 !important; gap: 0 !important; width: 100% !important; max-width: 100% !important; margin: 0 !important; }
[data-testid^="stChatMessageAvatar"] { display: none !important; }
[data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li { color: var(--ink); font-size: 1.02rem; font-weight: 400; line-height: 1.7; }
[data-testid="stChatMessage"] a { color: var(--blue) !important; }
[data-testid="stChatMessage"] [data-testid="stElementContainer"], [data-testid="stChatMessage"] [data-testid="stMarkdown"] { height: auto !important; min-height: fit-content !important; flex-shrink: 0 !important; }

/* generated files */
.filecard { display: flex; align-items: center; gap: .9rem; margin: .6rem 0 .4rem; padding: .8rem 1.1rem; max-width: 420px; border-radius: 16px;
    background: var(--blue-soft); border: 1px solid #cfdcff; }
.filecard .fileicon { font-size: 1.7rem; }
.filecard b { font-weight: 500; color: var(--blue-dark); word-break: break-all; }
.filecard small { color: var(--muted); }
.stDownloadButton > button { border-radius: 999px; padding: .35rem 1.3rem; font-weight: 400; color: #fff; background: var(--blue); border: 1px solid var(--blue); }
.stDownloadButton > button:hover { background: var(--blue-dark); border-color: var(--blue-dark); color: #fff; }

/* your messages: right-aligned blue bubble */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) { justify-content: flex-end; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] { flex: 0 1 auto; max-width: 80%; width: fit-content; margin: 0 0 0 auto !important; }
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p {
    display: inline-block; margin: 0 !important; line-height: 1.6; padding: .6rem 1.15rem; border-radius: 22px;
    background: var(--blue-soft); border: 1px solid #cfdcff; color: var(--blue-dark); }

/* ---- input: white pill with soft shadow ---- */
[data-testid="stBottom"], [data-testid="stBottom"] > div { background: transparent !important; }
[data-testid="stChatInput"] { background: #ffffff !important; border: 1px solid var(--line) !important; border-radius: 30px !important;
    box-shadow: 0 6px 28px rgba(37,99,235,.10); }
[data-testid="stChatInput"]:focus-within { border-color: var(--blue) !important; }
[data-testid="stChatInput"] > div { background: transparent !important; border: none !important; }
[data-testid="stChatInput"] textarea { color: var(--ink) !important; }
[data-testid="stChatInput"] textarea::placeholder { color: #94a3b8 !important; }
[data-testid="stChatInput"] button { background: var(--blue) !important; color: #fff !important; border-radius: 50% !important; }

/* ---- sidebar open/close buttons: no box, just blue arrows ---- */
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapseButton"] button {
    display: inline-flex !important; visibility: visible !important; opacity: 1 !important;
    background: transparent !important; border: none !important; box-shadow: none !important; }
[data-testid="stExpandSidebarButton"] { position: fixed !important; top: .8rem; left: .8rem; z-index: 999999; padding: .35rem .5rem; }
[data-testid="stExpandSidebarButton"]:hover, [data-testid="stSidebarCollapseButton"] button:hover { background: transparent !important; box-shadow: none !important; }
[data-testid="stExpandSidebarButton"] *, [data-testid="stSidebarCollapseButton"] button * { color: #2563eb !important; fill: #2563eb !important; }
[data-testid="stExpandSidebarButton"]:hover *, [data-testid="stSidebarCollapseButton"] button:hover * { color: #1d4ed8 !important; fill: #1d4ed8 !important; }
</style>
"""

# Empty project: lift the input box to the middle of the screen.
CENTER_INPUT_CSS = """
<style>
[data-testid="stBottom"] { position: fixed !important; top: 56vh; bottom: auto !important; left: 0 !important; right: 0 !important; }
.stApp:has([data-testid="stSidebar"][data-collapsed="false"]) [data-testid="stBottom"] { padding-left: 300px !important; box-sizing: border-box !important; }
</style>
"""

st.markdown(CSS, unsafe_allow_html=True)


def fmt(text: str) -> str:
    """Keep line breaks, and stop $ from being read as math."""
    return text.replace("$", "\\$").replace("\n", "  \n")


def typewriter(text: str):
    for word in fmt(text).split(" "):
        yield word + " "
        time.sleep(0.012)


# ======================================================================
#  Sidebar: projects
# ======================================================================
data = st.session_state.data
project = active_project()

with st.sidebar:
    st.markdown("<div class='brand'>Research Agent</div>", unsafe_allow_html=True)

    if st.button("＋  New project", use_container_width=True, disabled=st.session_state.pending):
        new_project()
        st.rerun()

    st.markdown("<div class='section-label'>Projects</div>", unsafe_allow_html=True)
    for p in data["projects"]:
        is_active = p["id"] == data["active"]
        if st.button(p["name"], key=f"proj_{p['id']}", type="primary" if is_active else "secondary",
                     use_container_width=True, disabled=st.session_state.pending):
            data["active"] = p["id"]
            save_data()
            st.rerun()

    st.markdown("<div class='section-label'>Current project</div>", unsafe_allow_html=True)
    with st.expander("Rename or delete"):
        new_name = st.text_input("Name", value=project["name"], key=f"name_{project['id']}_{project['name']}", label_visibility="collapsed")
        if new_name.strip() and new_name.strip() != project["name"]:
            project["name"] = new_name.strip()[:60]
            save_data()
            st.rerun()
        if st.button("Delete this project", key="delete_project"):
            data["projects"] = [p for p in data["projects"] if p["id"] != project["id"]]
            data["active"] = data["projects"][0]["id"] if data["projects"] else None
            save_data()
            st.rerun()

    if not LOCAL:
        st.markdown("<div class='section-label'>Privacy</div>", unsafe_allow_html=True)
        st.caption("Your key and chats live only in this browser session and disappear when you close the tab.")
        if st.button("Change API key", key="change_key", disabled=st.session_state.pending):
            st.session_state.api_key = ""
            st.rerun()


# ======================================================================
#  Public mode: each visitor brings their own Gemini key
# ======================================================================
if not LOCAL and not st.session_state.api_key:
    st.markdown(
        "<div class='hero'><h1>Research Agent</h1>"
        "<p>Real papers, real sources. To start, paste your own free Gemini API key.</p></div>",
        unsafe_allow_html=True,
    )
    st.write("")
    key_input = st.text_input("Gemini API key", type="password", placeholder="Paste your key here")
    if st.button("Start", type="primary") and key_input.strip():
        st.session_state.api_key = key_input.strip()
        st.rerun()
    st.markdown(
        "<div style='text-align:center; color:#64748b; font-size:.9rem; margin-top:1rem'>"
        "Get a free key at <a href='https://aistudio.google.com/apikey' target='_blank'>aistudio.google.com/apikey</a>. "
        "It stays in your browser session only: it is never saved or shared, and your chats are not stored on the server.</div>",
        unsafe_allow_html=True,
    )
    st.stop()

# ======================================================================
#  Main chat
# ======================================================================
messages = project["messages"]

if not messages:
    st.markdown(CENTER_INPUT_CSS, unsafe_allow_html=True)
    st.markdown(
        "<div class='hero'><h1>What do you want to research?</h1>"
        "<p>Real papers, real sources. Ask for a PowerPoint or a Word document too.</p></div>",
        unsafe_allow_html=True,
    )

for idx, m in enumerate(messages):
    with st.chat_message(m["role"]):
        st.markdown(fmt(m["content"]))
        if m.get("files"):
            render_files(m["files"], f"{project['id']}_{idx}")

# Step 2 of a turn: the question is already shown, now get the answer.
if st.session_state.pending:
    history = [
        HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"])
        for m in messages[:-1]
    ]
    with st.chat_message("assistant"):
        status = {"chat": "Thinking...", "research": "Researching real papers...",
                  "docs": "Researching and writing your file..."}
        with st.spinner(status[classify(messages[-1]["content"])]):
            answer, files = ask_agent(messages[-1]["content"], history)
        st.write_stream(typewriter(answer))
    messages.append({"role": "assistant", "content": answer, "files": files})
    st.session_state.pending = False
    save_data()
    st.rerun()

# Step 1 of a turn: store the question and rerun so it shows up immediately.
query = st.chat_input("Ask me to research something...", disabled=st.session_state.pending)
if query:
    if not messages:
        project["name"] = query.strip()[:40]
    messages.append({"role": "user", "content": query})
    st.session_state.pending = True
    save_data()
    st.rerun()
