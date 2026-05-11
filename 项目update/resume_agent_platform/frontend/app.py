from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import requests
import streamlit as st

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

API_BASE = os.getenv("AGENT_API_BASE", "http://127.0.0.1:8000")

st.set_page_config(page_title="Resume Agent Platform", page_icon="A", layout="wide")


def auth_headers() -> dict[str, str]:
    token = st.session_state.get("access_token", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def parse_sse_lines(response):
    event_name = "message"
    data_lines: list[str] = []
    for line in response.iter_lines(decode_unicode=True):
        if line == "":
            if data_lines:
                yield event_name, json.loads("".join(data_lines))
            event_name = "message"
            data_lines = []
            continue
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].strip())


def load_conversations() -> list[dict]:
    if not st.session_state.get("access_token"):
        return []
    response = requests.get(f"{API_BASE}/api/conversations", headers=auth_headers(), timeout=30)
    if response.ok:
        return response.json()["items"]
    return []


def load_messages(conversation_id: str) -> list[dict]:
    response = requests.get(
        f"{API_BASE}/api/conversations/{conversation_id}/messages",
        headers=auth_headers(),
        timeout=30,
    )
    if response.ok:
        return response.json()["items"]
    return []


def ensure_conversation() -> str | None:
    conversation_id = st.session_state.get("conversation_id")
    if conversation_id:
        return conversation_id
    response = requests.post(
        f"{API_BASE}/api/conversations",
        headers=auth_headers(),
        json={"title": "New Conversation"},
        timeout=30,
    )
    if response.ok:
        payload = response.json()
        st.session_state["conversation_id"] = payload["id"]
        return payload["id"]
    return None


def render_login_register() -> None:
    login_tab, register_tab = st.tabs(["Login", "Register"])

    with login_tab:
        with st.form("login-form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login")
        if submitted:
            response = requests.post(
                f"{API_BASE}/api/auth/login",
                json={"username": username, "password": password},
                timeout=30,
            )
            if response.ok:
                payload = response.json()
                st.session_state["access_token"] = payload["access_token"]
                st.session_state["current_user"] = payload["user"]
                st.success("Login succeeded.")
            else:
                st.error(response.text)

    with register_tab:
        with st.form("register-form"):
            username = st.text_input("Register Username")
            password = st.text_input("Register Password", type="password")
            display_name = st.text_input("Display Name")
            role = st.selectbox("Role", ["user", "admin"], index=0)
            default_city = st.text_input("Default City", value="Shanghai")
            submitted = st.form_submit_button("Register")
        if submitted:
            response = requests.post(
                f"{API_BASE}/api/auth/register",
                json={
                    "username": username,
                    "password": password,
                    "display_name": display_name,
                    "role": role,
                    "default_city": default_city,
                },
                timeout=30,
            )
            if response.ok:
                st.success("Registration succeeded. You can log in now.")
            else:
                st.error(response.text)


def render_chat() -> None:
    if not st.session_state.get("access_token"):
        st.warning("Please log in first.")
        return

    conversations = load_conversations()
    left_column, right_column = st.columns([0.9, 1.6], gap="large")

    with left_column:
        st.subheader("Conversations")
        if st.button("Create Conversation"):
            st.session_state["conversation_id"] = None
            ensure_conversation()
            st.rerun()
        for conversation in conversations:
            label = conversation["title"] or conversation["id"]
            if st.button(label, key=f"conv-{conversation['id']}"):
                st.session_state["conversation_id"] = conversation["id"]
                st.rerun()

    with right_column:
        conversation_id = ensure_conversation()
        if conversation_id is None:
            st.error("Failed to create a conversation.")
            return

        st.subheader("Chat")
        messages = load_messages(conversation_id)
        for message in messages:
            st.chat_message(message["role"]).write(message["content"])
            if message["tool_trace"]:
                st.caption(json.dumps(message["tool_trace"], ensure_ascii=False, indent=2))

        prompt = st.chat_input("Ask something about reports, weather, or the knowledge base.")
        if not prompt:
            return

        st.chat_message("user").write(prompt)
        answer_placeholder = st.chat_message("assistant").empty()
        trace_placeholder = st.empty()
        full_answer = ""
        tool_events: list[dict] = []

        with requests.post(
            f"{API_BASE}/api/chat/stream",
            headers=auth_headers(),
            json={"conversation_id": conversation_id, "message": prompt},
            stream=True,
            timeout=120,
        ) as response:
            if not response.ok:
                st.error(response.text)
                return

            for event_name, payload in parse_sse_lines(response):
                if event_name == "token":
                    full_answer += payload["token"]
                    answer_placeholder.markdown(full_answer)
                elif event_name == "tool":
                    tool_events.append(payload)
                    trace_placeholder.code(
                        json.dumps(tool_events, ensure_ascii=False, indent=2),
                        language="json",
                    )
                elif event_name == "meta":
                    trace_placeholder.code(json.dumps([payload], ensure_ascii=False, indent=2))


def render_admin() -> None:
    user = st.session_state.get("current_user")
    if not st.session_state.get("access_token"):
        st.warning("Please log in first.")
        return
    if user is None or user["role"] != "admin":
        st.warning("Only admin users can manage the knowledge base.")
        return

    st.subheader("Knowledge Base Management")
    knowledge_response = requests.get(
        f"{API_BASE}/api/knowledge",
        headers=auth_headers(),
        timeout=30,
    )
    if knowledge_response.ok:
        items = knowledge_response.json()["items"]
        st.write(f"Indexed files: {len(items)}")
        for item in items:
            left, right = st.columns([3, 1])
            left.write(f"{item['source']} ({item['chunk_count']} chunks)")
            if right.button("Delete", key=f"delete-{item['file_id']}"):
                delete_response = requests.delete(
                    f"{API_BASE}/api/knowledge/{item['file_id']}",
                    headers=auth_headers(),
                    timeout=30,
                )
                if delete_response.ok:
                    st.success(f"Deleted {item['source']}")
                    st.rerun()
                else:
                    st.error(delete_response.text)
    else:
        st.error(knowledge_response.text)

    uploaded_files = st.file_uploader(
        "Upload TXT or PDF files",
        type=["txt", "pdf"],
        accept_multiple_files=True,
    )
    if st.button("Upload Files", disabled=not uploaded_files):
        file_payload = [
            ("files", (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type))
            for uploaded_file in (uploaded_files or [])
        ]
        response = requests.post(
            f"{API_BASE}/api/knowledge/upload",
            headers=auth_headers(),
            files=file_payload,
            timeout=120,
        )
        if response.ok:
            st.success(json.dumps(response.json(), ensure_ascii=False, indent=2))
            st.rerun()
        else:
            st.error(response.text)


if "access_token" not in st.session_state:
    st.session_state["access_token"] = ""
if "current_user" not in st.session_state:
    st.session_state["current_user"] = None
if "conversation_id" not in st.session_state:
    st.session_state["conversation_id"] = None

st.title("Resume Agent Platform")
pages = ["Login / Register", "Chat", "Knowledge Admin"]
selected_page = st.sidebar.radio("Page", pages)

if st.session_state["current_user"] is not None:
    current_user = st.session_state["current_user"]
    st.sidebar.write(f"{current_user['display_name']} ({current_user['role']})")
    if st.sidebar.button("Logout"):
        st.session_state["access_token"] = ""
        st.session_state["current_user"] = None
        st.session_state["conversation_id"] = None
        st.rerun()

if selected_page == "Login / Register":
    render_login_register()
elif selected_page == "Chat":
    render_chat()
else:
    render_admin()
