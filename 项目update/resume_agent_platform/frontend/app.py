"""Streamlit 前端入口：负责登录注册、聊天页面和知识库管理页面。"""

from __future__ import annotations  # 推迟类型注解求值，让脚本启动更稳。

import json  # 解析 SSE 数据并格式化展示工具轨迹。
import os  # 读取后端 API 地址环境变量。
import sys  # 动态补充 Python 导入路径。
from pathlib import Path  # 计算项目根目录路径。

import requests  # 前端用它向 FastAPI 后端发 HTTP 请求。
import streamlit as st  # Streamlit 负责绘制网页 UI。

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 回到包含 resume_agent_platform 的工作区目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 避免重复加入导入路径。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 优先导入当前工作区里的项目代码。

API_BASE = os.getenv("AGENT_API_BASE", "http://127.0.0.1:8000")  # 后端地址可用环境变量覆盖。

st.set_page_config(page_title="Resume Agent Platform", page_icon="A", layout="wide")  # 设置页面标题、图标和宽布局。


def auth_headers() -> dict[str, str]:  # 根据当前登录态生成认证请求头。
    token = st.session_state.get("access_token", "")  # 从页面状态里取 Bearer Token。
    return {"Authorization": f"Bearer {token}"} if token else {}  # 有 token 才带认证头。


def parse_sse_lines(response):  # 把后端 SSE 响应拆成事件名和 JSON 数据。
    event_name = "message"  # SSE 未声明事件名时使用默认 message。
    data_lines: list[str] = []  # 收集同一个事件块中的 data 行。
    for line in response.iter_lines(decode_unicode=True):  # requests 按行读取流式响应。
        if line == "":  # SSE 空行表示一个事件结束。
            if data_lines:  # 只有收集到 data 时才产出事件。
                yield event_name, json.loads("".join(data_lines))  # 拼接 data 并解析成字典。
            event_name = "message"  # 当前事件结束后重置事件名。
            data_lines = []  # 清空数据缓存，准备读下一个事件。
            continue  # 跳过后续判断，继续读取下一行。
        if line.startswith("event:"):  # event 行声明当前事件类型。
            event_name = line[6:].strip()  # 去掉 event: 前缀并清理空白。
        elif line.startswith("data:"):  # data 行携带 JSON 字符串片段。
            data_lines.append(line[5:].strip())  # 去掉 data: 前缀后加入缓冲。


def load_conversations() -> list[dict]:  # 从后端读取当前用户的会话列表。
    if not st.session_state.get("access_token"):  # 未登录时不能访问会话接口。
        return []  # 直接返回空列表，让页面保持可渲染。
    response = requests.get(f"{API_BASE}/api/conversations", headers=auth_headers(), timeout=30)  # GET 当前用户会话。
    if response.ok:  # 2xx/3xx 状态通常表示请求成功。
        return response.json()["items"]  # 返回后端 items 字段。
    return []  # 请求失败时兜底为空列表。


def load_messages(conversation_id: str) -> list[dict]:  # 读取某个会话下的历史消息。
    response = requests.get(  # 向后端消息接口发 GET 请求。
        f"{API_BASE}/api/conversations/{conversation_id}/messages",  # 把会话 ID 放进路径。
        headers=auth_headers(),  # 带上当前用户 token。
        timeout=30,  # 避免网络卡住导致页面一直等待。
    )
    if response.ok:  # 请求成功时解析 JSON。
        return response.json()["items"]  # 返回消息列表。
    return []  # 请求失败时返回空消息列表。


def ensure_conversation() -> str | None:  # 确保页面当前有一个可用会话。
    conversation_id = st.session_state.get("conversation_id")  # 先读取页面记住的会话 ID。
    if conversation_id:  # 已经有会话时直接复用。
        return conversation_id  # 返回当前会话 ID。
    response = requests.post(  # 没有会话就请求后端创建一个。
        f"{API_BASE}/api/conversations",  # 创建会话接口地址。
        headers=auth_headers(),  # 创建会话也需要登录 token。
        json={"title": "New Conversation"},  # 新会话默认标题。
        timeout=30,  # 设置请求超时。
    )
    if response.ok:  # 创建成功时保存会话 ID。
        payload = response.json()  # 把后端响应解析成字典。
        st.session_state["conversation_id"] = payload["id"]  # 写入页面状态，后续重跑仍能记住。
        return payload["id"]  # 返回新会话 ID。
    return None  # 创建失败时返回 None，让上层显示错误。


def render_login_register() -> None:  # 渲染登录和注册两个页签。
    login_tab, register_tab = st.tabs(["Login", "Register"])  # 创建两个页签容器。

    with login_tab:  # 下面的元素都放在登录页签里。
        with st.form("login-form"):  # 创建登录表单，输入会等提交按钮点击后统一处理。
            username = st.text_input("Username")  # 用户名文本输入框。
            password = st.text_input("Password", type="password")  # 密码输入框，内容以密码样式隐藏。
            submitted = st.form_submit_button("Login")  # 登录表单提交按钮。当用户点击按钮后，submitted = True，表单内的输入值会被提交并触发后续登录逻辑。
        if submitted:  # 只有点击提交按钮时才请求后端。
            response = requests.post(  # 向登录接口提交用户名和密码。
                f"{API_BASE}/api/auth/login",  # 后端登录接口地址。
                json={"username": username, "password": password},  # 请求体字段要匹配 LoginRequest。
                timeout=30,  # 登录请求最多等待 30 秒。
            )
            if response.ok:  # 登录成功时后端会返回 token 和用户信息。
                payload = response.json()  # 解析登录响应。
                st.session_state["access_token"] = payload["access_token"]  # 保存 token，后续请求都靠它认证。
                st.session_state["current_user"] = payload["user"]  # 保存用户快照，用于页面展示和权限判断。
                st.success("Login succeeded.")  # 给用户显示成功提示。
            else:  # 登录失败时显示后端错误文本。
                st.error(response.text)  # Streamlit 错误提示框。

    with register_tab:  # 下面的元素都放在注册页签里。
        with st.form("register-form"):  # 创建注册表单，和登录表单状态隔离。
            username = st.text_input("Register Username")  # 注册用户名输入框。
            password = st.text_input("Register Password", type="password")  # 注册密码输入框。
            display_name = st.text_input("Display Name")  # 展示昵称输入框。
            role = st.selectbox("Role", ["user", "admin"], index=0)  # 角色下拉框，默认普通用户。
            default_city = st.text_input("Default City", value="Shanghai")  # 默认城市输入框。
            submitted = st.form_submit_button("Register")  # 注册表单提交按钮。
        if submitted:  # 点击注册按钮后再请求后端。
            response = requests.post(  # 向注册接口提交用户资料。
                f"{API_BASE}/api/auth/register",  # 后端注册接口地址。
                json={  # 请求体字段要匹配 RegisterRequest。
                    "username": username,  # 注册用户名。
                    "password": password,  # 注册密码。
                    "display_name": display_name,  # 展示昵称。
                    "role": role,  # 请求角色。
                    "default_city": default_city,  # 默认城市。
                },
                timeout=30,  # 注册请求最多等待 30 秒。
            )
            if response.ok:  # 注册成功后提示用户去登录。
                st.success("Registration succeeded. You can log in now.")  # 注册成功提示。
            else:  # 注册失败时显示后端原因。
                st.error(response.text)  # Streamlit 错误提示框。


def render_chat() -> None:  # 渲染聊天页面。
    if not st.session_state.get("access_token"):  # 聊天必须先登录。
        st.warning("Please log in first.")  # 未登录时显示提醒。
        return  # 结束本次页面渲染。

    conversations = load_conversations()  # 读取当前用户的会话列表。
    left_column, right_column = st.columns([0.9, 1.6], gap="large")  # 创建左窄右宽的聊天布局。

    with left_column:  # 左栏用于会话管理。
        st.subheader("Conversations")  # 左栏标题。
        if st.button("Create Conversation"):  # 创建新会话按钮。
            st.session_state["conversation_id"] = None  # 清掉当前会话，让 ensure_conversation 新建。
            ensure_conversation()  # 立刻创建一个新会话。
            st.rerun()  # 刷新页面以显示新会话。
        for conversation in conversations:  # 遍历当前用户已有会话。
            label = conversation["title"] or conversation["id"]  # 优先用标题，没有标题就用 ID。
            if st.button(label, key=f"conv-{conversation['id']}"):  # 每个会话一个按钮，key 防止重名冲突。
                st.session_state["conversation_id"] = conversation["id"]  # 切换当前会话。
                st.rerun()  # 重新渲染右侧消息。

    with right_column:  # 右栏用于聊天消息和输入框。
        conversation_id = ensure_conversation()  # 确保右栏有可用会话。
        if conversation_id is None:  # 会话创建失败时不能继续聊天。
            st.error("Failed to create a conversation.")  # 显示错误提示。
            return  # 停止渲染聊天区域。

        st.subheader("Chat")  # 聊天区域标题。
        messages = load_messages(conversation_id)  # 读取当前会话历史消息。
        for message in messages:  # 逐条渲染历史消息。
            st.chat_message(message["role"]).write(message["content"])  # 按角色显示聊天气泡。
            if message["tool_trace"]:  # 如果消息有工具轨迹，就额外显示。
                st.caption(json.dumps(message["tool_trace"], ensure_ascii=False, indent=2))  # 以 JSON 文本展示轨迹。

        prompt = st.chat_input("Ask something about reports, weather, or the knowledge base.")  # 聊天输入框。
        if not prompt:  # 没有新输入时本轮不发请求。
            return  # 页面只展示历史消息。

        st.chat_message("user").write(prompt)  # 立即把用户新问题显示在页面上。
        answer_placeholder = st.chat_message("assistant").empty()  # 创建助手回答占位符，后续逐段更新。
        trace_placeholder = st.empty()  # 创建工具轨迹占位符。
        full_answer = ""  # 累积助手已经生成的完整文本。
        tool_events: list[dict] = []  # 累积 Agent 工具调用事件。

        with requests.post(  # 打开后端聊天流接口。
            f"{API_BASE}/api/chat/stream",  # SSE 聊天接口地址。
            headers=auth_headers(),  # 请求头带登录 token。
            json={"conversation_id": conversation_id, "message": prompt},  # 请求体包含会话和问题。
            stream=True,  # 开启流式读取。
            timeout=120,  # 聊天生成时间较长，所以给更长超时。
        ) as response:  # 用上下文管理器确保连接最终关闭。
            if not response.ok:  # 后端返回错误状态时不解析 SSE。
                st.error(response.text)  # 显示后端错误文本。
                return  # 停止处理本次聊天。

            for event_name, payload in parse_sse_lines(response):  # 逐个消费 SSE 事件。
                if event_name == "token":  # token 事件表示助手文本片段。
                    full_answer += payload["token"]  # 保持当前逻辑：从 token 字段取增量文本。
                    answer_placeholder.markdown(full_answer)  # 用累积文本刷新助手气泡。
                elif event_name == "tool":  # tool 事件表示 Agent 调用了某个工具。
                    tool_events.append(payload)  # 把工具事件加入列表。
                    trace_placeholder.code(  # 用代码块展示工具轨迹。
                        json.dumps(tool_events, ensure_ascii=False, indent=2),  # 格式化成易读 JSON。
                        language="json",  # 指定 JSON 高亮。
                    )
                elif event_name == "meta":  # meta 事件表示会话、缓存等元信息。
                    trace_placeholder.code(json.dumps([payload], ensure_ascii=False, indent=2))  # 显示单条元信息。


def render_admin() -> None:  # 渲染管理员知识库页面。
    user = st.session_state.get("current_user")  # 读取当前用户快照。
    if not st.session_state.get("access_token"):  # 未登录不能管理知识库。
        st.warning("Please log in first.")  # 显示登录提醒。
        return  # 停止渲染管理员页。
    if user is None or user["role"] != "admin":  # 非管理员用户不能访问。
        st.warning("Only admin users can manage the knowledge base.")  # 显示权限提醒。
        return  # 停止渲染管理员页。

    st.subheader("Knowledge Base Management")  # 管理页标题。
    knowledge_response = requests.get(  # 请求后端知识库摘要。
        f"{API_BASE}/api/knowledge",  # 知识库摘要接口地址。
        headers=auth_headers(),  # 管理接口需要管理员 token。
        timeout=30,  # 设置请求超时。
    )
    if knowledge_response.ok:  # 摘要请求成功时展示文件列表。
        items = knowledge_response.json()["items"]  # 取出已索引文件列表。
        st.write(f"Indexed files: {len(items)}")  # 显示文件数量。
        for item in items:  # 遍历每个知识库文件。
            left, right = st.columns([3, 1])  # 一行两列，左侧信息右侧按钮。
            left.write(f"{item['source']} ({item['chunk_count']} chunks)")  # 展示来源文件和切片数量。
            if right.button("Delete", key=f"delete-{item['file_id']}"):  # 删除按钮用 file_id 做唯一 key。
                delete_response = requests.delete(  # 向后端发送删除请求。
                    f"{API_BASE}/api/knowledge/{item['file_id']}",  # 文件 ID 放进路径。
                    headers=auth_headers(),  # 删除也需要管理员认证。
                    timeout=30,  # 设置删除请求超时。
                )
                if delete_response.ok:  # 删除成功时刷新页面。
                    st.success(f"Deleted {item['source']}")  # 显示删除成功提示。
                    st.rerun()  # 重新加载列表。
                else:  # 删除失败时显示错误。
                    st.error(delete_response.text)  # 展示后端错误文本。
    else:  # 知识库摘要请求失败。
        st.error(knowledge_response.text)  # 展示后端错误文本。

    uploaded_files = st.file_uploader(  # 文件上传控件。
        "Upload TXT or PDF files",  # 控件提示文字。
        type=["txt", "pdf"],  # 只允许 txt 和 pdf。
        accept_multiple_files=True,  # 支持一次选择多个文件。
    )
    if st.button("Upload Files", disabled=not uploaded_files):  # 没选文件时禁用上传按钮。
        file_payload = [  # 转换成 requests 需要的 multipart 文件列表。
            ("files", (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type))  # 字段名必须叫 files。
            for uploaded_file in (uploaded_files or [])  # 遍历所有已选择文件。
        ]
        response = requests.post(  # 向后端上传知识文件。
            f"{API_BASE}/api/knowledge/upload",  # 知识库上传接口。
            headers=auth_headers(),  # 上传需要管理员 token。
            files=file_payload,  # multipart 文件载荷。
            timeout=120,  # 上传和入库可能较慢。
        )
        if response.ok:  # 上传成功时展示结果并刷新。
            st.success(json.dumps(response.json(), ensure_ascii=False, indent=2))  # 格式化展示后端返回。
            st.rerun()  # 刷新知识库列表。
        else:  # 上传失败时展示错误。
            st.error(response.text)  # 显示后端错误文本。


if "access_token" not in st.session_state:  # 首次进入页面时初始化登录 token。
    st.session_state["access_token"] = ""  # 空字符串表示未登录。
if "current_user" not in st.session_state:  # 首次进入页面时初始化用户快照。
    st.session_state["current_user"] = None  # None 表示没有当前用户。
if "conversation_id" not in st.session_state:  # 首次进入页面时初始化当前会话。
    st.session_state["conversation_id"] = None  # None 表示还没绑定会话。

st.title("Resume Agent Platform")  # 页面主标题。
pages = ["Login / Register", "Chat", "Knowledge Admin"]  # 侧边栏可切换的页面列表。
selected_page = st.sidebar.radio("Page", pages)  # 用单选框选择当前页面。

if st.session_state["current_user"] is not None:  # 已登录时展示用户信息和退出按钮。
    current_user = st.session_state["current_user"]  # 取出当前用户字典。
    st.sidebar.write(f"{current_user['display_name']} ({current_user['role']})")  # 在侧边栏展示昵称和角色。
    if st.sidebar.button("Logout"):  # 退出登录按钮。
        st.session_state["access_token"] = ""  # 清空 token。
        st.session_state["current_user"] = None  # 清空用户快照。
        st.session_state["conversation_id"] = None  # 清空当前会话。
        st.rerun()  # 重新运行页面，回到未登录状态。

if selected_page == "Login / Register":  # 当前选择登录/注册页。
    render_login_register()  # 渲染登录注册 UI。
elif selected_page == "Chat":  # 当前选择聊天页。
    render_chat()  # 渲染聊天 UI。
else:  # 其余选项就是知识库管理页。
    render_admin()  # 渲染管理员 UI。
