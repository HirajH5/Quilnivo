"""Optional Streamlit client for the same FastAPI service."""
import os
import secrets

import httpx
import streamlit as st

st.set_page_config(page_title="Quillnivo · Document Analyzer", layout="centered")

# --- Dark Mode & Dual-Tone Ambient Glow CSS ---
st.markdown(
    """
    <style>
    /* 1. Near-black background for main app, header, and bottom dock */
    .stApp,
    [data-testid="stHeader"],
    [data-testid="stBottom"],
    [data-testid="stBottom"] > div {
        background-color: #0b0c10 !important;
        color: #f1f3f5 !important;
    }

    /* Dark sleek sidebar */
    [data-testid="stSidebar"] {
        background-color: #101218 !important;
        border-right: 1px solid rgba(255, 255, 255, 0.07);
    }

    [data-testid="stSidebar"] * {
        color: #e2e6ed !important;
    }

    /* 2. Minimal Dark-Mode Header */
    .hero-wrapper {
        text-align: center;
        padding: 1rem 0 1.25rem 0;
        margin-bottom: 0.75rem;
    }

    .hero-title {
        font-family: "Inter", -apple-system, BlinkMacSystemFont, sans-serif;
        font-size: 2.4rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        background: linear-gradient(90deg, #ff7a45 0%, #ffffff 48%, #4d94ff 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
        line-height: 1.2;
    }

    .hero-subtitle {
        font-size: 0.9rem;
        font-weight: 500;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #8a8f98;
        margin-top: 0.35rem;
    }

    /* 3. Chat Message Cards */
    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
        background-color: #13151d !important;
        border: 1px solid rgba(77, 148, 255, 0.22);
        border-radius: 16px;
        padding: 1rem 1.25rem;
        margin-bottom: 0.85rem;
        box-shadow: 0 4px 18px rgba(0, 0, 0, 0.45);
    }

    [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
        background-color: #181a24 !important;
        border: 1px solid rgba(255, 110, 60, 0.22);
        border-radius: 16px;
        padding: 0.95rem 1.25rem;
        margin-bottom: 0.85rem;
    }

    [data-testid="stChatMessage"] p,
    [data-testid="stChatMessage"] li,
    [data-testid="stChatMessage"] span,
    [data-testid="stChatMessage"] strong,
    [data-testid="stChatMessage"] h1,
    [data-testid="stChatMessage"] h2,
    [data-testid="stChatMessage"] h3 {
        color: #f1f3f5 !important;
    }

    /* 4. Glowing Red/Orange + Blue Prompt Bar (st.chat_input) */
    [data-testid="stChatInput"] {
        background: transparent !important;
        padding-top: 0.5rem;
        padding-bottom: 1rem;
    }

    [data-testid="stChatInput"] > div {
        background:
            linear-gradient(#121318, #121318) padding-box,
            linear-gradient(
                125deg,
                rgba(255, 95, 45, 0.85) 0%,
                rgba(255, 255, 255, 0.08) 48%,
                rgba(45, 130, 255, 0.9) 100%
            ) border-box !important;
        border: 1.5px solid transparent !important;
        border-radius: 18px !important;
        box-shadow:
            -18px -4px 45px -10px rgba(255, 85, 35, 0.40),
             18px  6px 45px -10px rgba(40, 125, 255, 0.45),
             0px  10px 28px rgba(0, 0, 0, 0.70) !important;
        transition: box-shadow 0.3s ease !important;
    }

    [data-testid="stChatInput"] > div:focus-within {
        box-shadow:
            -24px -4px 55px -8px rgba(255, 85, 35, 0.60),
             24px  6px 55px -8px rgba(40, 125, 255, 0.65),
             0px  12px 32px rgba(0, 0, 0, 0.80) !important;
    }

    /* Crisp White Input & Placeholder Text (including when disabled) */
    [data-testid="stChatInputTextArea"],
    [data-testid="stChatInputTextArea"]:disabled {
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        background-color: transparent !important;
        opacity: 1 !important;
    }

    [data-testid="stChatInputTextArea"]::placeholder,
    [data-testid="stChatInputTextArea"]:disabled::placeholder {
        color: #ffffff !important;
        -webkit-text-fill-color: #ffffff !important;
        opacity: 0.9 !important;
    }

    /* Send button inside chat input */
    [data-testid="stChatInputSubmitButton"] {
        background-color: #1c1f29 !important;
        color: #ffffff !important;
        border-radius: 50% !important;
        border: 1px solid rgba(255, 255, 255, 0.15) !important;
    }

    [data-testid="stChatInputSubmitButton"]:hover {
        background-color: #272b38 !important;
        border-color: rgba(77, 148, 255, 0.5) !important;
    }
    /* 5. Alert Box (st.info / st.success) Matched to Glowing Dark Box + Neon Orange Text */
    [data-testid="stAlert"] {
        background: transparent !important;
    }

    [data-testid="stAlertContainer"],
    [data-testid="stAlert"] [role="alert"] {
        background:
            linear-gradient(#121318, #121318) padding-box,
            linear-gradient(
                125deg,
                rgba(255, 95, 45, 0.85) 0%,
                rgba(255, 255, 255, 0.08) 48%,
                rgba(45, 130, 255, 0.9) 100%
            ) border-box !important;
        border: 1.5px solid transparent !important;
        border-radius: 18px !important;
        box-shadow:
            -18px -4px 45px -10px rgba(255, 85, 35, 0.40),
             18px  6px 45px -10px rgba(40, 125, 255, 0.45),
             0px  10px 28px rgba(0, 0, 0, 0.70) !important;
    }

    [data-testid="stAlertContainer"] div,
    [data-testid="stAlert"] [role="alert"] div {
        background-color: transparent !important;
    }

    [data-testid="stAlert"] p,
    [data-testid="stAlert"] span,
    [data-testid="stAlert"] div {
        color: #FF5F1F !important; /* Neon orange */
        font-weight: 500 !important;
    }

    [data-testid="stAlert"] svg {
        fill: #FF5F1F !important;
        color: #FF5F1F !important;
    }

    /* 6. Dark-Themed Sidebar File Uploader */
    [data-testid="stFileUploaderDropzone"] {
        background-color: #161822 !important;
        border: 1.5px dashed rgba(255, 95, 31, 0.45) !important;
        border-radius: 14px !important;
        color: #e2e6ed !important;
    }

    [data-testid="stFileUploaderDropzone"]:hover {
        border-color: rgba(77, 148, 255, 0.75) !important;
        background-color: #1a1d2a !important;
    }

    /* "200MB per file • PDF" & drag-and-drop instructions */
    [data-testid="stFileUploaderDropzoneInstructions"] span,
    [data-testid="stFileUploaderDropzoneInstructions"] small {
        color: #9aa0aa !important;
    }

    /* Upload / Browse files button inside the dropzone */
    [data-testid="stFileUploaderDropzone"] button {
        background-color: #1f2330 !important;
        color: #f1f3f5 !important;
        border: 1px solid rgba(255, 255, 255, 0.15) !important;
        border-radius: 10px !important;
    }

    [data-testid="stFileUploaderDropzone"] button:hover {
        background-color: #2a2f40 !important;
        border-color: #FF5F1F !important;
        color: #FF5F1F !important;
    }
    </style>

    <div class="hero-wrapper">
        <div class="hero-title">Quillnivo</div>
        <div class="hero-subtitle">Document Analyzer</div>
    </div>
    """,
    unsafe_allow_html=True,
)


st.session_state.setdefault("workspace", secrets.token_hex(32))


def request(method, path, **kwargs):
    try:
        response = httpx.request(method, os.getenv("API_URL", "http://127.0.0.1:8000") + path,
                                 headers={"Authorization": "Bearer " + st.session_state.workspace},
                                 timeout=300, **kwargs)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        st.error(exc.response.json().get("detail", "Request failed."))
        st.stop()
    except httpx.HTTPError:
        st.error("Start the FastAPI server before using this client.")
        st.stop()


with st.sidebar:
    with st.form("upload", clear_on_submit=True):
        uploads = st.file_uploader("Add documents", type=["pdf", "docx", "doc", "txt"],
                                   accept_multiple_files=True)
        password = st.text_input("PDF password if required", type="password")
        if st.form_submit_button("Read files"):
            for file in uploads:
                request("POST", "/documents", files={"file": (file.name, file.getvalue())},
                        data={"password": password})
    docs = {doc["id"]: doc["name"] for doc in request("GET", "/documents")}
    ids = st.multiselect("Documents", list(docs), default=list(docs)[:5],
                         max_selections=5, format_func=docs.get)
    mode = st.radio("Action", ["ask", "summary", "compare"])
    cloud = request("GET", "/health")["ai"]
    reasoning = None
    if cloud:
        default = "analytical" if len(ids) > 1 and mode != "summary" else "factual"
        reasoning = st.radio(
            "Reasoning", ["factual", "analytical", "advisory"],
            index=int(default == "analytical"), format_func=str.title,
            help="Factual reports facts. Analytical draws supported conclusions. "
                 "Advisory adds suggestions using general knowledge.",
        )

if not ids:
    st.info("Upload and select documents in the sidebar.")
    st.stop()

with st.expander("Text and tables"):
    for doc_id in ids:
        st.subheader(docs[doc_id])
        for section in request("GET", f"/documents/{doc_id}/text"):
            st.caption(section["location"])
            st.text(section["content"])
    for table in request("POST", "/tables", json={"ids": ids}):
        st.caption(table["name"] + " · " + table["location"])
        st.table(table["rows"])

for item in request("POST", "/history", json={"ids": ids}):
    st.chat_message("user").text(item["question"])
    with st.chat_message("assistant"):
        if item.get("reasoning"):
            st.caption(item["reasoning"].title())
        st.text(item["answer"])
        for source in item["sources"]:
            with st.expander(f"[{source['number']}] {source['name']} · {source['location']}"):
                st.text(source["content"])

if not cloud:
    st.info("Local mode returns excerpts from your files. Use specific keywords for best results.")
if st.sidebar.button("Clear session"):
    request("DELETE", "/session")
    st.session_state.workspace = secrets.token_hex(32)
    st.rerun()
prompt = st.chat_input("Ask a question or specify a focus")
if prompt or (mode != "ask" and st.button("Run " + mode)):
    request("POST", "/analyze", json={"ids": ids, "mode": mode, "reasoning": reasoning,
                                      "question": prompt or ""})
    st.rerun()
