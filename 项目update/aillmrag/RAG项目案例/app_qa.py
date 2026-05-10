from rag import RagService
import streamlit as st
import config_data as config


st.set_page_config(
    page_title="智聊助手",
    page_icon="✨",
    layout="wide",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&display=swap');

    :root {
        --bg-main: linear-gradient(135deg, #fff7ed 0%, #eef6ff 42%, #f7f0ff 100%);
        --card-bg: rgba(255, 255, 255, 0.76);
        --card-border: rgba(255, 255, 255, 0.78);
        --text-main: #172033;
        --text-soft: #6b7280;
        --shadow: 0 20px 60px rgba(91, 99, 255, 0.14);
    }

    html, body, [class*="css"] {
        font-family: 'Outfit', 'Microsoft YaHei', sans-serif;
    }

    .stApp {
        background: var(--bg-main);
        color: var(--text-main);
    }

    .block-container {
        max-width: 980px;
        padding-top: 2.1rem;
        padding-bottom: 2rem;
    }

    .hero-card {
        position: relative;
        overflow: hidden;
        margin-bottom: 1.15rem;
        padding: 1.8rem;
        border-radius: 28px;
        background:
            radial-gradient(circle at top right, rgba(255,255,255,0.95), rgba(255,255,255,0.18) 32%, transparent 33%),
            linear-gradient(135deg, #ff7b72 0%, #ffb86b 30%, #6f7cff 70%, #2dd4bf 100%);
        box-shadow: var(--shadow);
    }

    .hero-card::before {
        content: "";
        position: absolute;
        inset: auto -60px -60px auto;
        width: 210px;
        height: 210px;
        border-radius: 50%;
        background: rgba(255, 255, 255, 0.14);
    }

    .hero-badge {
        display: inline-block;
        padding: 0.38rem 0.8rem;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.2);
        color: #ffffff;
        font-size: 0.82rem;
        font-weight: 600;
        letter-spacing: 0.04em;
        backdrop-filter: blur(10px);
    }

    .hero-title {
        margin: 0.9rem 0 0.45rem;
        font-size: 2.35rem;
        line-height: 1.05;
        font-weight: 700;
        color: #ffffff;
    }

    .hero-subtitle {
        margin: 0;
        max-width: 660px;
        color: rgba(255, 255, 255, 0.9);
        font-size: 1rem;
        line-height: 1.7;
    }

    .stats-row {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.95rem;
        margin: 1rem 0 1.35rem;
    }

    .stat-card {
        padding: 1rem 1.1rem;
        border-radius: 22px;
        background: var(--card-bg);
        border: 1px solid var(--card-border);
        box-shadow: 0 12px 36px rgba(15, 23, 42, 0.06);
        backdrop-filter: blur(14px);
    }

    .stat-label {
        margin-bottom: 0.2rem;
        font-size: 0.82rem;
        color: var(--text-soft);
    }

    .stat-value {
        font-size: 1.14rem;
        font-weight: 700;
        color: var(--text-main);
    }

    .tip-text {
        margin-top: 0.1rem;
        margin-bottom: 1rem;
        font-size: 0.93rem;
        color: var(--text-soft);
    }

    div[data-testid="stChatMessage"] {
        margin-bottom: 0.85rem;
        padding: 0.4rem 0.55rem;
        border-radius: 22px;
        border: 1px solid rgba(255, 255, 255, 0.72);
        box-shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
        backdrop-filter: blur(12px);
    }

    div[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
        background: linear-gradient(135deg, rgba(255, 123, 114, 0.14), rgba(255, 184, 107, 0.18));
    }

    div[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-assistant"]) {
        background: linear-gradient(135deg, rgba(111, 124, 255, 0.1), rgba(45, 212, 191, 0.12));
    }

    div[data-testid="stChatInput"] {
        background: rgba(255, 255, 255, 0.8);
        border: 1px solid rgba(255, 255, 255, 0.76);
        border-radius: 20px;
        box-shadow: 0 18px 42px rgba(15, 23, 42, 0.08);
        padding: 0.25rem;
    }

    @media (max-width: 760px) {
        .hero-title {
            font-size: 1.85rem;
        }

        .stats-row {
            grid-template-columns: 1fr;
        }

        .block-container {
            padding-top: 1.2rem;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    """
    <section class="hero-card">
        <span class="hero-badge">SMART RAG EXPERIENCE</span>
        <h1 class="hero-title">智聊助手</h1>
        <p class="hero-subtitle">
            更轻快一点的 AI 问答界面。支持基于知识库的检索增强回答，也适合直接发起自然对话。
        </p>
    </section>
    """,
    unsafe_allow_html=True,
)

if "message" not in st.session_state:
    st.session_state["message"] = [
        {
            "role": "assistant",
            "content": "你好，欢迎来到智聊助手。你可以直接问我知识库里的问题，或者先让我帮你总结重点。",
        }
    ]

if "rag" not in st.session_state:
    st.session_state["rag"] = RagService()

message_count = len(st.session_state["message"])
user_message_count = sum(1 for item in st.session_state["message"] if item["role"] == "user")

st.markdown(
    f"""
    <div class="stats-row">
        <div class="stat-card">
            <div class="stat-label">当前模式</div>
            <div class="stat-value">知识库问答</div>
        </div>
        <div class="stat-card">
            <div class="stat-label">用户提问数</div>
            <div class="stat-value">{user_message_count}</div>
        </div>
        <div class="stat-card">
            <div class="stat-label">消息总数</div>
            <div class="stat-value">{message_count}</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    "<p class='tip-text'>试试这些问题：帮我总结知识库重点 / 用更简单的话解释这个概念 / 根据资料给我一个结论</p>",
    unsafe_allow_html=True,
)

for message in st.session_state["message"]:
    st.chat_message(message["role"]).write(message["content"])

prompt = st.chat_input("输入你的问题，开始一段更自然的对话...")

if prompt:
    st.chat_message("user").write(prompt)
    st.session_state["message"].append({"role": "user", "content": prompt})

    ai_res_list = []
    with st.spinner("AI 正在整理答案..."):
        res_stream = st.session_state["rag"].chain.stream({"input": [prompt]}, config.session_config)

        def capture(generator, cache_list):
            for chunk in generator:
                cache_list.append(chunk)
                yield chunk

        st.chat_message("assistant").write_stream(capture(res_stream, ai_res_list))
        st.session_state["message"].append({"role": "assistant", "content": "".join(ai_res_list)})
