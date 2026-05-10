import time

import streamlit as st
from agent.ReAct_Agent import ReactAgent


st.set_page_config(
    page_title="智扫通智能客服",
    page_icon="◌",
    layout="wide",
    initial_sidebar_state="collapsed",
)


st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&family=Noto+Sans+SC:wght@400;500;600;700&display=swap');

    :root {
        --bg-top: #eef5ff;
        --bg-bottom: #fbfdff;
        --panel: rgba(255, 255, 255, 0.74);
        --panel-strong: rgba(255, 255, 255, 0.9);
        --line: rgba(138, 168, 210, 0.22);
        --line-strong: rgba(120, 156, 205, 0.35);
        --text: #183046;
        --muted: #68809a;
        --accent: #5aa9ff;
        --accent-soft: rgba(90, 169, 255, 0.12);
        --mint: #7dded1;
        --warm: #ffd9b8;
        --user-bubble: linear-gradient(135deg, rgba(90, 169, 255, 0.14), rgba(125, 222, 209, 0.18));
        --assistant-bubble: linear-gradient(135deg, rgba(255, 255, 255, 0.88), rgba(243, 249, 255, 0.95));
        --shadow: 0 24px 60px rgba(122, 146, 179, 0.16);
    }

    html, body, [class*="css"] {
        font-family: "Noto Sans SC", "Segoe UI", sans-serif;
    }

    .stApp {
        background:
            radial-gradient(circle at 14% 12%, rgba(125, 222, 209, 0.24), transparent 28%),
            radial-gradient(circle at 88% 18%, rgba(90, 169, 255, 0.18), transparent 26%),
            radial-gradient(circle at 65% 82%, rgba(255, 217, 184, 0.28), transparent 20%),
            linear-gradient(180deg, var(--bg-top) 0%, var(--bg-bottom) 52%, #f8fbff 100%);
        color: var(--text);
    }

    .stApp::before {
        content: "";
        position: fixed;
        inset: 0;
        pointer-events: none;
        background:
            linear-gradient(rgba(125, 155, 198, 0.045) 1px, transparent 1px),
            linear-gradient(90deg, rgba(125, 155, 198, 0.045) 1px, transparent 1px);
        background-size: 42px 42px;
        mask-image: radial-gradient(circle at center, rgba(0, 0, 0, 0.85), transparent 86%);
        opacity: 0.6;
    }

    .block-container {
        max-width: 1120px;
        padding-top: 2rem;
        padding-bottom: 7.8rem;
        animation: soft-enter 600ms ease-out;
    }

    @keyframes soft-enter {
        from {
            opacity: 0;
            transform: translateY(14px);
        }
        to {
            opacity: 1;
            transform: translateY(0);
        }
    }

    header[data-testid="stHeader"] {
        background: rgba(250, 252, 255, 0.55);
        border-bottom: 1px solid rgba(128, 158, 201, 0.12);
        backdrop-filter: blur(14px);
    }

    div[data-testid="stDecoration"] {
        display: none;
    }

    section[data-testid="stSidebar"] {
        display: none;
    }

    .soft-shell {
        position: relative;
        overflow: hidden;
        border: 1px solid var(--line);
        border-radius: 30px;
        background: var(--panel);
        box-shadow: var(--shadow);
        backdrop-filter: blur(20px);
    }

    .hero-panel {
        padding: 1.3rem 1.3rem 1.1rem 1.3rem;
        margin-bottom: 1.15rem;
    }

    .hero-panel::after {
        content: "";
        position: absolute;
        inset: auto -8% -55% auto;
        width: 360px;
        height: 360px;
        background: radial-gradient(circle, rgba(90, 169, 255, 0.16), transparent 66%);
        pointer-events: none;
    }

    .hero-grid {
        display: grid;
        grid-template-columns: minmax(0, 1.3fr) minmax(280px, 0.72fr);
        gap: 1.2rem;
        align-items: end;
    }

    .eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 0.55rem;
        padding: 0.42rem 0.78rem;
        border-radius: 999px;
        border: 1px solid rgba(90, 169, 255, 0.16);
        background: rgba(255, 255, 255, 0.58);
        color: var(--accent);
        font-size: 0.76rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        font-family: "Space Grotesk", "Noto Sans SC", sans-serif;
    }

    .eyebrow-dot {
        width: 0.48rem;
        height: 0.48rem;
        border-radius: 50%;
        background: linear-gradient(135deg, var(--accent), var(--mint));
        box-shadow: 0 0 12px rgba(90, 169, 255, 0.32);
    }

    .brand-title {
        margin: 0.95rem 0 0.5rem 0;
        font-family: "Space Grotesk", "Noto Sans SC", sans-serif;
        font-size: clamp(2.35rem, 5vw, 4.3rem);
        line-height: 0.96;
        letter-spacing: -0.05em;
        color: #183046;
    }

    .brand-title span {
        display: block;
        color: rgba(24, 48, 70, 0.62);
        font-size: 0.56em;
        letter-spacing: -0.02em;
        margin-top: 0.35rem;
    }

    .hero-copy {
        max-width: 40rem;
        margin: 0;
        color: var(--muted);
        font-size: 1rem;
        line-height: 1.82;
    }

    .helper-strip {
        display: flex;
        flex-wrap: wrap;
        gap: 0.55rem;
        margin: 1rem 0 0 0;
    }

    .helper-chip {
        padding: 0.45rem 0.75rem;
        border-radius: 999px;
        border: 1px solid rgba(125, 155, 198, 0.18);
        background: rgba(255, 255, 255, 0.6);
        color: var(--muted);
        font-size: 0.82rem;
    }

    .hero-meta {
        display: grid;
        gap: 0.8rem;
    }

    .status-card {
        padding: 1rem 1rem 0.95rem 1rem;
        border-radius: 22px;
        border: 1px solid rgba(125, 155, 198, 0.16);
        background:
            linear-gradient(180deg, rgba(255, 255, 255, 0.92), rgba(244, 249, 255, 0.82));
        box-shadow: 0 10px 28px rgba(136, 166, 201, 0.14);
    }

    .status-label {
        color: var(--muted);
        font-size: 0.76rem;
        letter-spacing: 0.16em;
        text-transform: uppercase;
    }

    .status-value {
        margin-top: 0.35rem;
        color: var(--text);
        font-family: "Space Grotesk", "Noto Sans SC", sans-serif;
        font-size: 1.02rem;
    }

    .meta-line {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 0.9rem;
        padding: 0.9rem 1rem;
        border-radius: 18px;
        border: 1px solid rgba(125, 155, 198, 0.14);
        background: rgba(255, 255, 255, 0.56);
        color: var(--muted);
        font-size: 0.93rem;
    }

    .meta-line strong {
        color: var(--text);
        font-weight: 600;
    }

    .signal {
        display: inline-flex;
        align-items: center;
        gap: 0.55rem;
        color: #3f94ea;
        font-size: 0.88rem;
    }

    .signal::before {
        content: "";
        width: 0.52rem;
        height: 0.52rem;
        border-radius: 50%;
        background: linear-gradient(135deg, var(--accent), var(--mint));
        box-shadow: 0 0 10px rgba(90, 169, 255, 0.24);
        animation: breathe 2.4s ease-in-out infinite;
    }

    @keyframes breathe {
        0%, 100% { opacity: 0.58; transform: scale(0.92); }
        50% { opacity: 1; transform: scale(1.06); }
    }

    .workspace-shell {
        padding: 0.8rem 1rem 1rem 1rem;
        margin-bottom: 1rem;
    }

    .workspace-topbar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 1rem;
        margin-bottom: 0.3rem;
        padding-bottom: 0.9rem;
        border-bottom: 1px solid rgba(125, 155, 198, 0.16);
    }

    .workspace-label {
        color: var(--muted);
        font-size: 0.8rem;
        letter-spacing: 0.16em;
        text-transform: uppercase;
    }

    .workspace-value {
        margin-top: 0.25rem;
        color: var(--text);
        font-family: "Space Grotesk", "Noto Sans SC", sans-serif;
        font-size: 1rem;
    }

    [data-testid="stChatMessage"] {
        background: transparent;
        padding: 0.16rem 0;
    }

    [data-testid="stChatMessage"] > div {
        align-items: flex-start;
    }

    [data-testid="stChatMessage"] [data-testid="chatAvatarIcon-user"],
    [data-testid="stChatMessage"] [data-testid="chatAvatarIcon-assistant"] {
        border: 1px solid rgba(125, 155, 198, 0.18);
        background: rgba(255, 255, 255, 0.6);
    }

    [data-testid="stChatMessageContent"] {
        border: 1px solid rgba(125, 155, 198, 0.16);
        border-radius: 22px;
        padding: 1rem 1.05rem 0.95rem 1.05rem;
        line-height: 1.82;
        color: var(--text);
        background: var(--assistant-bubble);
        box-shadow: 0 10px 28px rgba(136, 166, 201, 0.11);
    }

    [data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) [data-testid="stChatMessageContent"] {
        background: var(--user-bubble);
        border-color: rgba(90, 169, 255, 0.16);
    }

    [data-testid="stChatInput"] {
        position: fixed;
        left: 50%;
        bottom: 1.15rem;
        width: min(1080px, calc(100vw - 1.2rem));
        transform: translateX(-50%);
        background: transparent;
        z-index: 20;
    }

    [data-testid="stChatInput"] > div {
        padding: 0.2rem;
        border: 1px solid rgba(125, 155, 198, 0.18);
        border-radius: 28px;
        background: rgba(255, 255, 255, 0.72);
        box-shadow: 0 18px 36px rgba(128, 154, 188, 0.2);
        backdrop-filter: blur(18px);
    }

    [data-testid="stChatInput"] [data-baseweb="textarea"],
    [data-testid="stChatInput"] [data-baseweb="base-input"] {
        background: rgba(250, 252, 255, 0.96) !important;
        border-radius: 22px !important;
        border: 1px solid rgba(125, 155, 198, 0.12) !important;
        box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.25) !important;
    }

    [data-testid="stChatInput"] [data-baseweb="textarea"] > div,
    [data-testid="stChatInput"] [data-baseweb="base-input"] > div {
        background: transparent !important;
    }

    [data-testid="stChatInput"] textarea,
    [data-testid="stChatInput"] input,
    [data-testid="stChatInput"] [contenteditable="true"] {
        background: transparent !important;
        color: #183046 !important;
        -webkit-text-fill-color: #183046 !important;
        caret-color: #5aa9ff !important;
        font-size: 1rem !important;
        line-height: 1.7 !important;
        border: none !important;
        box-shadow: none !important;
    }

    [data-testid="stChatInput"] textarea::placeholder,
    [data-testid="stChatInput"] input::placeholder {
        color: rgba(104, 128, 154, 0.76) !important;
    }

    [data-testid="stChatInput"] label,
    [data-testid="stChatInput"] p,
    [data-testid="stChatInput"] span {
        color: var(--muted) !important;
    }

    [data-testid="stChatInput"] textarea:focus,
    [data-testid="stChatInput"] input:focus,
    [data-testid="stChatInput"] [contenteditable="true"]:focus {
        outline: none !important;
        box-shadow: none !important;
    }

    [data-testid="stChatInputSubmitButton"] button {
        border-radius: 18px !important;
        border: 1px solid rgba(90, 169, 255, 0.16) !important;
        background: linear-gradient(135deg, rgba(90, 169, 255, 0.22), rgba(125, 222, 209, 0.22)) !important;
        color: #1e4265 !important;
        box-shadow: 0 10px 20px rgba(90, 169, 255, 0.12) !important;
    }

    [data-testid="stSpinner"] > div {
        border-top-color: var(--accent) !important;
    }

    @media (max-width: 900px) {
        .block-container {
            padding-top: 1.1rem;
            padding-bottom: 8.2rem;
        }

        .hero-grid {
            grid-template-columns: 1fr;
        }

        .brand-title {
            font-size: clamp(2rem, 12vw, 3.3rem);
        }

        [data-testid="stChatInput"] {
            width: calc(100vw - 0.8rem);
            bottom: 0.6rem;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


st.markdown(
    """
    <section class="soft-shell hero-panel">
        <div class="hero-grid">
            <div>
                <div class="eyebrow">
                    <span class="eyebrow-dot"></span>
                    Gentle Tech Interface
                </div>
                <h1 class="brand-title">智扫通<span>轻一点的智能客服体验</span></h1>
                <p class="hero-copy">
                    这是一块更柔和的对话工作台。它保留知识检索和智能响应，
                    但把视觉氛围从冷峻控制台，调成更轻松、更容易久看的一种未来感。
                </p>
                <div class="helper-strip">
                    <span class="helper-chip">知识辅助问答</span>
                    <span class="helper-chip">报告场景支持</span>
                    <span class="helper-chip">更轻盈的聊天界面</span>
                </div>
            </div>
            <div class="hero-meta">
                <div class="status-card">
                    <div class="status-label">Current Mood</div>
                    <div class="status-value">Soft Futurism Workspace</div>
                </div>
                <div class="meta-line">
                    <span>界面气质</span>
                    <strong>柔和、轻盈、带一点科技感</strong>
                </div>
                <div class="meta-line">
                    <span>适合场景</span>
                    <strong>连续对话、咨询、报告协助</strong>
                </div>
                <div class="meta-line">
                    <span class="signal">Ready to Chat</span>
                </div>
            </div>
        </div>
    </section>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <section class="soft-shell workspace-shell">
        <div class="workspace-topbar">
            <div>
                <div class="workspace-label">Conversation Workspace</div>
                <div class="workspace-value">实时对话、知识召回与智能回复</div>
            </div>
            <div class="signal">Active Session</div>
        </div>
    </section>
    """,
    unsafe_allow_html=True,
)


if "agent" not in st.session_state:
    st.session_state["agent"] = ReactAgent()

if "message" not in st.session_state:
    st.session_state["message"] = []


for message in st.session_state["message"]:
    st.chat_message(message["role"]).write(message["content"])


prompt = st.chat_input("想问点什么？也可以让它检索知识、整理信息，或者帮你生成一份报告。")

if prompt:
    st.chat_message("user").write(prompt)
    st.session_state["message"].append({"role": "user", "content": prompt})

    response_messages = []
    with st.spinner("智扫通正在整理回答..."):
        res_stream = st.session_state["agent"].execute_stream(prompt)

        def capture(generator, cache_list):
            for chunk in generator:
                cache_list.append(chunk)

                for char in chunk:
                    time.sleep(0.01)
                    yield char

        st.chat_message("assistant").write_stream(capture(res_stream, response_messages))
        st.session_state["message"].append({"role": "assistant", "content": response_messages[-1]})
        st.rerun()
