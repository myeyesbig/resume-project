"""
这个模块是 Streamlit 前端页面，负责登录注册、聊天窗口和知识库管理界面。

主要职责包括：
1. 通过 requests 调用 FastAPI 后端接口。
2. 用 st.session_state 保存登录 token、当前用户和当前会话 ID。
3. 用 Streamlit 组件渲染登录/注册表单、聊天消息、工具轨迹和管理员上传页面。
4. 解析后端 SSE 流式响应，让助手回答可以边生成边显示。

这里的注释采用“两段式”：
- 前半句先告诉你这一行在做什么。
- 后半句再解释函数、参数或 Python/Streamlit 语法细节。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 让类型标注先按字符串保存，导入时不立刻解析。

import json  # 导入 JSON 转换工具；`json.dumps()` 把对象转 JSON 字符串，`json.loads()` 把 JSON 字符串转回 Python 对象。
import os  # 导入环境变量工具；`os.getenv()` 可以读取后端 API 地址等外部配置。
import sys  # 导入 Python 运行时路径工具；`sys.path` 是 Python 查找模块的目录列表。
from pathlib import Path  # 导入路径处理类；`Path(__file__)` 能把当前文件路径变成路径对象。

import requests  # 导入 HTTP 请求库；`requests.get/post/delete()` 用来调用 FastAPI 后端接口。
import streamlit as st  # 导入 Streamlit 并简写为 st；`st.xxx` 都是页面组件或页面状态相关 API。


# 这一段保证从 frontend 目录直接启动时，也能 import 到项目里的其他模块。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 计算工作区根目录；`__file__` 是当前文件路径，`.resolve()` 转绝对路径，`.parents[2]` 取向上第 3 层目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 判断根目录是否还没加入导入路径；`str(...)` 把 Path 转字符串，`in sys.path` 判断是否存在。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 把工作区根目录插到导入路径最前面；`insert(0, 值)` 表示插到列表第 1 个位置。

API_BASE = os.getenv("AGENT_API_BASE", "http://127.0.0.1:8000")  # 设置后端 API 基础地址；`os.getenv(变量名, 默认值)` 没配置时使用本地 8000 端口。

st.set_page_config(page_title="Resume Agent Platform", page_icon="A", layout="wide")  # 设置 Streamlit 页面配置；`page_title` 是浏览器标题，`page_icon` 是图标，`layout="wide"` 使用宽屏布局。


def auth_headers() -> dict[str, str]:  # 定义生成认证请求头的函数；返回值类型是“键和值都是字符串的字典”。
    """根据 session_state 里的 token 生成后端需要的 Authorization 请求头。"""

    token = st.session_state.get("access_token", "")  # 从页面会话状态读取 token；`st.session_state.get(key, 默认值)` 找不到 key 时返回默认空字符串。
    return {"Authorization": f"Bearer {token}"} if token else {}  # 有 token 就返回认证头；三元表达式 `A if 条件 else B` 表示条件成立返回 A，否则返回 B。


def parse_sse_lines(response):  # 定义解析 SSE 流的生成器函数；`response` 是 requests 返回的流式响应对象。
    """把后端 text/event-stream 响应解析成一条条 `(event_name, payload)`。"""

    event_name = "message"  # 初始化事件名；SSE 默认事件名通常叫 message。
    data_lines: list[str] = []  # 初始化数据行缓存；`list[str]` 表示这个列表里放字符串。
    for line in response.iter_lines(decode_unicode=True):  # 逐行读取流式响应；`iter_lines(...)` 会随着网络数据到达不断吐出新行，`decode_unicode=True` 自动转字符串。
        if line == "":  # 判断是否遇到空行；SSE 协议里空行表示一个事件结束。
            if data_lines:  # 判断当前事件是否有 data 内容；空列表为 False，非空列表为 True。
                yield event_name, json.loads("".join(data_lines))  # 产出一个事件；`yield` 会把结果交给 for 循环，`"".join(...)` 拼接多行 data，`json.loads(...)` 解析 JSON。
            event_name = "message"  # 重置事件名；处理完一个事件后回到默认事件名。
            data_lines = []  # 清空数据行缓存；避免下一条事件混入上一条 data。
            continue  # 跳过本轮后续判断；`continue` 会直接进入下一次 for 循环。
        if line.startswith("event:"):  # 判断这一行是不是事件名行；`.startswith("event:")` 检查字符串前缀。
            event_name = line[6:].strip()  # 提取事件名；`line[6:]` 从第 7 个字符开始切片，`.strip()` 去掉首尾空白。
        elif line.startswith("data:"):  # 判断这一行是不是数据行；`elif` 表示前面的 if 不成立才检查这里。
            data_lines.append(line[5:].strip())  # 保存 data 内容；`.append(...)` 往列表末尾加一项，`line[5:]` 去掉 `data:` 前缀。


def load_conversations() -> list[dict]:  # 定义加载会话列表的函数；返回值是字典列表。
    """从后端读取当前用户的会话列表。"""

    if not st.session_state.get("access_token"):  # 判断用户是否未登录；没有 token 时 `.get(...)` 返回空值，`not` 会变成 True。
        return []  # 未登录时返回空列表；这样页面不会继续请求需要登录的接口。
    response = requests.get(f"{API_BASE}/api/conversations", headers=auth_headers(), timeout=30)  # 请求会话列表接口；`requests.get(url, headers=..., timeout=...)` 发送 GET 请求并设置超时秒数。
    if response.ok:  # 判断 HTTP 请求是否成功；`response.ok` 在状态码 200-399 时为 True。
        return response.json()["items"]  # 返回后端 items 字段；`response.json()` 把响应体 JSON 转字典，`["items"]` 取会话列表。
    return []  # 请求失败时返回空列表；避免页面因为接口错误直接崩溃。


def load_messages(conversation_id: str) -> list[dict]:  # 定义加载消息列表的函数；`conversation_id` 是会话 ID 字符串。
    """从后端读取某个会话的历史消息。"""

    response = requests.get(  # 请求指定会话的消息接口；多行写法让参数更清楚。
        f"{API_BASE}/api/conversations/{conversation_id}/messages",  # 拼出消息接口 URL；f-string 会把 `{conversation_id}` 替换成真实会话 ID。
        headers=auth_headers(),  # 传入认证请求头；`auth_headers()` 会生成 Authorization: Bearer xxx。
        timeout=30,  # 设置请求超时时间；超过 30 秒还没响应就报错。
    )  # GET 请求参数结束。
    if response.ok:  # 判断请求是否成功；成功才解析 JSON。
        return response.json()["items"]  # 返回消息列表；`response.json()` 转字典，`["items"]` 取后端返回的数据列表。
    return []  # 失败时返回空列表；保持页面可继续渲染。


def ensure_conversation() -> str | None:  # 定义确保当前有会话的函数；返回会话 ID 字符串，失败时返回 None。
    """如果当前没有会话，就调用后端创建一个新会话。"""

    conversation_id = st.session_state.get("conversation_id")  # 从页面状态读取当前会话 ID；Streamlit 每次交互会重跑脚本，所以状态要放 session_state。
    if conversation_id:  # 判断是否已经有会话 ID；非空字符串为 True。
        return conversation_id  # 已有会话时直接返回，不需要新建。
    response = requests.post(  # 当前没有会话时，请求后端创建新会话。
        f"{API_BASE}/api/conversations",  # 会话创建接口 URL。
        headers=auth_headers(),  # 带上登录认证请求头。
        json={"title": "New Conversation"},  # 发送 JSON 请求体；`json=...` 会自动序列化并设置 Content-Type。
        timeout=30,  # 设置请求超时时间，避免页面一直卡住。
    )  # POST 请求参数结束。
    if response.ok:  # 判断创建是否成功。
        payload = response.json()  # 把后端返回的 JSON 转成字典；里面包含新会话 id。
        st.session_state["conversation_id"] = payload["id"]  # 把新会话 ID 存进页面状态；后续重跑脚本还能记住它。
        return payload["id"]  # 返回新创建的会话 ID。
    return None  # 创建失败时返回 None；调用方会显示错误。


def render_login_register() -> None:  # 定义渲染登录/注册页面的函数；`-> None` 表示它只负责画页面，不返回数据。
    """渲染登录和注册两个 Tab。"""

    login_tab, register_tab = st.tabs(["Login", "Register"])  # 创建两个页签并接收两个容器；`st.tabs([...])` 返回可用 `with` 填内容的 tab 对象列表。

    with login_tab:  # 把下面组件放进登录页签；`with 容器:` 表示缩进里的内容都渲染到这个容器。
        with st.form("login-form"):  # 用 st.form 把多个输入字段包成一次性提交；`st.form("login-form")` 创建表单上下文，里面输入不会每改一次就提交，只有点击提交按钮才统一提交。
            username = st.text_input("Username")  # 渲染用户名输入框；`st.text_input(标签)` 返回用户输入的字符串。
            password = st.text_input("Password", type="password")  # 渲染密码输入框；`type="password"` 会把输入内容显示成密码点点。
            submitted = st.form_submit_button("Login")  # 渲染表单提交按钮；`st.form_submit_button(...)` 被点击时返回 True，否则返回 False。
        if submitted:  # 判断用户是否点击了登录按钮；只有提交表单后才调用后端登录接口。
            response = requests.post(  # 向后端发送登录请求。
                f"{API_BASE}/api/auth/login",  # 登录接口 URL。
                json={"username": username, "password": password},  # 登录请求体；字典会被 requests 自动转成 JSON。
                timeout=30,  # 设置登录请求超时时间。
            )  # POST 请求结束。
            if response.ok:  # 判断登录是否成功。
                payload = response.json()  # 把登录响应 JSON 转成字典；里面有 token 和 user。
                st.session_state["access_token"] = payload["access_token"]  # 保存登录 token；后续接口会用它放到 Authorization 请求头里。
                st.session_state["current_user"] = payload["user"]  # 保存当前用户信息；侧边栏和权限判断会用到。
                st.success("Login succeeded.")  # 显示成功提示；`st.success(...)` 会渲染绿色提示框。
            else:  # 登录失败时进入这里。
                st.error(response.text)  # 显示后端错误文本；`response.text` 是原始响应字符串。

    with register_tab:  # 把下面组件放进注册页签。
        with st.form("register-form"):  # 用 st.form 把注册字段包成一次性提交；这样用户填多个字段时不会每输入一个字符就重跑提交逻辑。
            username = st.text_input("Register Username")  # 渲染注册用户名输入框；返回用户输入字符串。
            password = st.text_input("Register Password", type="password")  # 渲染注册密码输入框；`type="password"` 隐藏输入内容。
            display_name = st.text_input("Display Name")  # 渲染展示名输入框；用于前端显示用户名称。
            role = st.selectbox("Role", ["user", "admin"], index=0)  # 渲染角色下拉框；`options` 是可选值列表，`index=0` 默认选第一个 user。
            default_city = st.text_input("Default City", value="Shanghai")  # 渲染默认城市输入框；`value=...` 设置输入框默认值。
            submitted = st.form_submit_button("Register")  # 渲染注册提交按钮；点击后返回 True。
        if submitted:  # 判断用户是否提交了注册表单。
            response = requests.post(  # 向后端发送注册请求。
                f"{API_BASE}/api/auth/register",  # 注册接口 URL。
                json={  # 注册请求体字典；requests 会自动转 JSON。
                    "username": username,  # 传用户名字段给后端。
                    "password": password,  # 传密码字段给后端。
                    "display_name": display_name,  # 传展示名字段给后端。
                    "role": role,  # 传用户选择的角色给后端。
                    "default_city": default_city,  # 传默认城市给后端。
                },  # JSON 请求体结束。
                timeout=30,  # 设置注册请求超时时间。
            )  # POST 请求结束。
            if response.ok:  # 判断注册是否成功。
                st.success("Registration succeeded. You can log in now.")  # 显示注册成功提示；注册成功后用户还需要登录。
            else:  # 注册失败时进入这里。
                st.error(response.text)  # 显示后端返回的错误文本。


def render_chat() -> None:  # 定义渲染聊天页面的函数；它只画页面，不返回值。
    """渲染会话列表、聊天记录和流式回答区域。"""

    if not st.session_state.get("access_token"):  # 判断用户是否未登录；没有 token 就不能聊天。
        st.warning("Please log in first.")  # 显示黄色警告提示；`st.warning(...)` 用于提醒用户先登录。
        return  # 提前结束函数；`return` 后面的聊天页面逻辑不再执行。

    conversations = load_conversations()  # 从后端加载当前用户会话列表；返回字典列表。
    left_column, right_column = st.columns([0.9, 1.6], gap="large")  # 创建左右两列布局；列表里的数字表示列宽比例，`gap="large"` 设置列间距。

    with left_column:  # 把下面内容放进左侧列。
        st.subheader("Conversations")  # 渲染小标题；`st.subheader(...)` 比页面标题小一号。
        if st.button("Create Conversation"):  # 渲染创建会话按钮并判断是否点击；`st.button(...)` 点击当轮返回 True。
            st.session_state["conversation_id"] = None  # 清空当前会话 ID；让 ensure_conversation 后面创建新会话。
            ensure_conversation()  # 调用创建会话函数；如果没有当前会话，它会请求后端新建。
            st.rerun()  # 立刻重跑 Streamlit 脚本；`st.rerun()` 用于刷新页面状态和会话列表。
        for conversation in conversations:  # 遍历会话列表；每个 conversation 是一个字典。
            label = conversation["title"] or conversation["id"]  # 计算按钮显示文字；标题为空时用会话 ID 兜底。
            if st.button(label, key=f"conv-{conversation['id']}"):  # 给每个会话渲染按钮；`key=...` 保证多个按钮有唯一身份。
                st.session_state["conversation_id"] = conversation["id"]  # 点击后把当前会话 ID 存进 session_state。
                st.rerun()  # 重跑页面；让右侧聊天区域加载新会话消息。

    with right_column:  # 把下面内容放进右侧列。
        conversation_id = ensure_conversation()  # 确保当前有可用会话；没有就自动创建。
        if conversation_id is None:  # 判断会话创建是否失败。
            st.error("Failed to create a conversation.")  # 显示错误提示。
            return  # 提前结束聊天页面渲染。

        st.subheader("Chat")  # 渲染聊天区域标题。
        messages = load_messages(conversation_id)  # 从后端加载当前会话消息列表。
        for message in messages:  # 遍历历史消息。
            st.chat_message(message["role"]).write(message["content"])  # 渲染聊天气泡并写入内容；`st.chat_message(role)` 创建 user/assistant 风格气泡，`.write(...)` 写文本。
            if message["tool_trace"]:  # 判断这条消息是否有工具轨迹；空列表为 False，非空为 True。
                st.caption(json.dumps(message["tool_trace"], ensure_ascii=False, indent=2))  # 用小字显示工具轨迹；`json.dumps(..., indent=2)` 格式化 JSON，`ensure_ascii=False` 保留中文。

        prompt = st.chat_input("Ask something about reports, weather, or the knowledge base.")  # 渲染聊天输入框；用户按回车发送后返回输入文本，否则返回 None。
        if not prompt:  # 判断用户是否还没发送消息；没有输入时不继续调用后端。
            return  # 提前结束函数，等待用户输入。

        st.chat_message("user").write(prompt)  # 立即在页面显示用户刚发的消息；不用等后端返回。
        answer_placeholder = st.chat_message("assistant").empty()  # 创建助手消息占位区域；`.empty()` 返回可反复更新的占位容器。
        trace_placeholder = st.empty()  # 创建工具轨迹占位区域；后续可以用 `.code(...)` 不断覆盖内容。
        full_answer = ""  # 初始化完整回答字符串；流式 token 会不断拼到这里。
        tool_events: list[dict] = []  # 初始化工具事件列表；`list[dict]` 表示列表里每项是字典。

        with requests.post(  # 发送流式聊天请求；`with` 确保响应对象用完后关闭连接。
            f"{API_BASE}/api/chat/stream",  # 流式聊天接口 URL。
            headers=auth_headers(),  # 带上认证请求头。
            json={"conversation_id": conversation_id, "message": prompt},  # 请求体包含当前会话 ID 和用户问题。
            stream=True,  # 开启流式接收；`stream=True` 表示不要一次性等完整响应，而是边到边读。
            timeout=120,  # 设置较长超时时间；模型生成可能比普通请求慢。
        ) as response:  # 把响应对象命名为 response，供下面读取。
            if not response.ok:  # 判断请求是否失败。
                st.error(response.text)  # 显示后端错误文本。
                return  # 失败时提前结束，不解析流。

            for event_name, payload in parse_sse_lines(response):  # 遍历 SSE 事件；`parse_sse_lines(...)` 每次 yield 一个事件名和数据字典。
                if event_name == "token":  # 判断是否是模型文本片段事件。
                    full_answer += payload["token"]  # 把新 token 拼到完整回答后面；`+=` 表示在原字符串基础上追加。
                    answer_placeholder.markdown(full_answer)  # 更新助手回答显示；`.markdown(...)` 支持 Markdown 格式。
                elif event_name == "tool":  # 判断是否是工具调用事件。
                    tool_events.append(payload)  # 把工具事件追加到列表；`.append(...)` 在列表末尾加一项。
                    trace_placeholder.code(  # 更新工具轨迹代码块显示。
                        json.dumps(tool_events, ensure_ascii=False, indent=2),  # 把工具事件列表格式化成漂亮 JSON 字符串。
                        language="json",  # 告诉 Streamlit 按 JSON 语法高亮。
                    )  # 工具轨迹显示结束。
                elif event_name == "meta":  # 判断是否是后端元信息事件，例如缓存后端。
                    trace_placeholder.code(json.dumps([payload], ensure_ascii=False, indent=2))  # 显示元信息；包成列表是为了和后续工具轨迹显示形状接近。


def render_admin() -> None:  # 定义渲染知识库管理页面的函数；只负责画页面。
    """渲染管理员知识库文件列表、删除按钮和上传入口。"""

    user = st.session_state.get("current_user")  # 从页面状态读取当前用户；未登录时可能是 None。
    if not st.session_state.get("access_token"):  # 判断是否未登录；没有 token 不能访问管理员页面。
        st.warning("Please log in first.")  # 提示用户先登录。
        return  # 提前结束页面渲染。
    if user is None or user["role"] != "admin":  # 判断是否不是管理员；`or` 表示任一条件成立就进入。
        st.warning("Only admin users can manage the knowledge base.")  # 显示权限不足提示。
        return  # 非管理员直接结束，不展示管理功能。

    st.subheader("Knowledge Base Management")  # 渲染知识库管理标题。
    knowledge_response = requests.get(  # 请求知识库摘要接口。
        f"{API_BASE}/api/knowledge",  # 知识库摘要接口 URL。
        headers=auth_headers(),  # 带上管理员 token。
        timeout=30,  # 设置请求超时时间。
    )  # GET 请求结束。
    if knowledge_response.ok:  # 判断摘要接口是否成功。
        items = knowledge_response.json()["items"]  # 取知识库文件列表；`response.json()` 转字典，`["items"]` 取列表。
        st.write(f"Indexed files: {len(items)}")  # 显示已索引文件数量；`len(items)` 计算列表长度，f-string 拼到文本里。
        for item in items:  # 遍历每个知识库文件记录。
            left, right = st.columns([3, 1])  # 为每个文件创建左右小列；左边显示信息，右边放删除按钮。
            left.write(f"{item['source']} ({item['chunk_count']} chunks)")  # 在左列显示文件名和 chunk 数；`left.write(...)` 往指定列写内容。
            if right.button("Delete", key=f"delete-{item['file_id']}"):  # 在右列显示删除按钮；`key` 使用 file_id 保证每个按钮唯一。
                delete_response = requests.delete(  # 点击删除后调用后端删除接口。
                    f"{API_BASE}/api/knowledge/{item['file_id']}",  # 删除接口 URL；f-string 把 file_id 拼进路径。
                    headers=auth_headers(),  # 带上管理员认证请求头。
                    timeout=30,  # 设置删除请求超时时间。
                )  # DELETE 请求结束。
                if delete_response.ok:  # 判断删除是否成功。
                    st.success(f"Deleted {item['source']}")  # 显示删除成功提示。
                    st.rerun()  # 重跑页面；刷新知识库文件列表。
                else:  # 删除失败时进入这里。
                    st.error(delete_response.text)  # 显示后端错误文本。
    else:  # 知识库摘要接口失败时进入这里。
        st.error(knowledge_response.text)  # 显示摘要接口错误文本。

    uploaded_files = st.file_uploader(  # 渲染文件上传组件。
        "Upload TXT or PDF files",  # 上传组件标签。
        type=["txt", "pdf"],  # 限制可上传文件后缀；这里只允许 txt 和 pdf。
        accept_multiple_files=True,  # 允许一次选择多个文件；返回值会是文件对象列表。
    )  # 文件上传组件结束。
    if st.button("Upload Files", disabled=not uploaded_files):  # 渲染上传按钮；`disabled=not uploaded_files` 表示没有文件时按钮不可点。
        file_payload = [  # 构造 requests 需要的 multipart 文件列表。
            ("files", (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type))  # 每个文件字段包含字段名、文件名、文件二进制内容、MIME 类型。
            for uploaded_file in (uploaded_files or [])  # 列表推导式遍历上传文件；`uploaded_files or []` 避免 None 不能遍历。
        ]  # 文件 payload 构造结束。
        response = requests.post(  # 调用后端知识库上传接口。
            f"{API_BASE}/api/knowledge/upload",  # 上传接口 URL。
            headers=auth_headers(),  # 带上管理员认证请求头。
            files=file_payload,  # 传 multipart 文件；`files=...` 是 requests 上传文件的参数。
            timeout=120,  # 设置较长超时时间；文件入库和向量化可能较慢。
        )  # POST 请求结束。
        if response.ok:  # 判断上传是否成功。
            st.success(json.dumps(response.json(), ensure_ascii=False, indent=2))  # 显示上传结果 JSON；`indent=2` 格式化缩进，`ensure_ascii=False` 保留中文。
            st.rerun()  # 重跑页面；刷新知识库文件列表。
        else:  # 上传失败时进入这里。
            st.error(response.text)  # 显示后端错误文本。


# 下面三段初始化 Streamlit 页面状态，避免后面读取 key 时 KeyError。
if "access_token" not in st.session_state:  # 判断登录 token 是否还没初始化；`in` 检查字典/状态里有没有这个 key。
    st.session_state["access_token"] = ""  # 初始化 token 为空字符串；空字符串表示未登录。
if "current_user" not in st.session_state:  # 判断当前用户是否还没初始化。
    st.session_state["current_user"] = None  # 初始化当前用户为 None；None 表示还没有登录用户。
if "conversation_id" not in st.session_state:  # 判断当前会话 ID 是否还没初始化。
    st.session_state["conversation_id"] = None  # 初始化当前会话为空；进入聊天页后会自动创建。

st.title("Resume Agent Platform")  # 渲染页面主标题；`st.title(...)` 会显示大号标题。
pages = ["Login / Register", "Chat", "Knowledge Admin"]  # 定义侧边栏页面选项；列表顺序就是 radio 的显示顺序。
selected_page = st.sidebar.radio("Page", pages)  # 在侧边栏渲染单选框；`st.sidebar.radio(...)` 返回当前选择的页面名。

if st.session_state["current_user"] is not None:  # 判断是否已有登录用户；不是 None 就说明登录成功过。
    current_user = st.session_state["current_user"]  # 取出当前用户字典；后面显示用户信息和退出按钮。
    st.sidebar.write(f"{current_user['display_name']} ({current_user['role']})")  # 在侧边栏显示用户名称和角色；f-string 把字典字段拼进文本。
    if st.sidebar.button("Logout"):  # 渲染退出按钮并判断是否点击。
        st.session_state["access_token"] = ""  # 清空登录 token；后续请求不再带认证头。
        st.session_state["current_user"] = None  # 清空当前用户信息。
        st.session_state["conversation_id"] = None  # 清空当前会话，避免下个用户继承旧会话。
        st.rerun()  # 重跑页面；立刻回到未登录状态。

if selected_page == "Login / Register":  # 判断当前选择的页面是否是登录/注册。
    render_login_register()  # 渲染登录/注册页面。
elif selected_page == "Chat":  # 如果不是登录页，再判断是否是聊天页。
    render_chat()  # 渲染聊天页面。
else:  # 剩下的页面就是 Knowledge Admin。
    render_admin()  # 渲染管理员知识库页面。
