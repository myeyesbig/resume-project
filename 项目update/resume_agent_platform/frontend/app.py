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

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 让类型标注先按字符串保存，导入时不立刻解析。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

import json  # 导入 JSON 转换工具；`json.dumps()` 把对象转 JSON 字符串，`json.loads()` 把 JSON 字符串转回 Python 对象。详细：`import` 会加载 Python 模块，后面的代码才能使用 `json` 提供的函数、类或常量。
import os  # 导入环境变量工具；`os.getenv()` 可以读取后端 API 地址等外部配置。详细：`import` 会加载 Python 模块，后面的代码才能使用 `os` 提供的函数、类或常量。
import sys  # 导入 Python 运行时路径工具；`sys.path` 是 Python 查找模块的目录列表。详细：`import` 会加载 Python 模块，后面的代码才能使用 `sys` 提供的函数、类或常量。
from pathlib import Path  # 导入路径处理类；`Path(__file__)` 能把当前文件路径变成路径对象。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。

import requests  # 导入 HTTP 请求库；`requests.get/post/delete()` 用来调用 FastAPI 后端接口。详细：`import` 会加载 Python 模块，后面的代码才能使用 `requests` 提供的函数、类或常量。
import streamlit as st  # 导入 Streamlit 并简写为 st；`st.xxx` 都是页面组件或页面状态相关 API。详细：`import` 会加载 Python 模块，后面的代码才能使用 `streamlit` 提供的函数、类或常量。


# 这一段保证从 frontend 目录直接启动时，也能 import 到项目里的其他模块。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 计算工作区根目录；`__file__` 是当前文件路径，`.resolve()` 转绝对路径，`.parents[2]` 取向上第 3 层目录。详细：`Path` 是 pathlib 的路径对象；`.resolve()` 转成绝对路径，`.parents[...]` 可以按层级向上找父目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 判断根目录是否还没加入导入路径；`str(...)` 把 Path 转字符串，`in sys.path` 判断是否存在。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 把工作区根目录插到导入路径最前面；`insert(0, 值)` 表示插到列表第 1 个位置。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

API_BASE = os.getenv("AGENT_API_BASE", "http://127.0.0.1:8000")  # 设置后端 API 基础地址；`os.getenv(变量名, 默认值)` 没配置时使用本地 8000 端口。详细：`os.getenv(变量名, 默认值)` 会读取环境变量；如果系统没配置，就使用代码里的默认值。

st.set_page_config(page_title="Resume Agent Platform", page_icon="A", layout="wide")  # 设置 Streamlit 页面配置；`page_title` 是浏览器标题，`page_icon` 是图标，`layout="wide"` 使用宽屏布局。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。


def auth_headers() -> dict[str, str]:  # 定义生成认证请求头的函数；返回值类型是“键和值都是字符串的字典”。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    根据页面登录状态生成后端认证请求头。

    前端每次调用需要登录的后端接口前，
    都会先调用这个函数准备 Authorization 头。

    这个函数主要做几件事：
    1. 从 st.session_state 里读取 access_token。
    2. 如果 token 存在，就拼成 Authorization: Bearer xxx。
    3. 如果 token 不存在，就返回空字典。
    4. 让 requests.get/post/delete 可以统一复用认证头。
    """

    token = st.session_state.get("access_token", "")  # 从页面会话状态读取 token；`st.session_state.get(key, 默认值)` 找不到 key 时返回默认空字符串。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
    return {"Authorization": f"Bearer {token}"} if token else {}  # 有 token 就返回认证头；三元表达式 `A if 条件 else B` 表示条件成立返回 A，否则返回 B。详细：`return` 会结束函数并返回结果；这里用了三元表达式，条件成立返回前半段，否则返回后半段。


def parse_sse_lines(response):  # 定义解析 SSE 流的生成器函数；`response` 是 requests 返回的流式响应对象。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    解析后端返回的 SSE 流式响应。

    聊天页面调用 /api/chat/stream 时会设置 stream=True，
    然后用这个生成器一边接收网络数据，一边拆出事件名和数据。

    这个函数主要做几件事：
    1. 逐行读取 requests 的流式响应。
    2. 遇到 event: 行时记录当前事件名。
    3. 遇到 data: 行时缓存事件数据文本。
    4. 遇到空行时说明一个 SSE 事件结束，解析 JSON 后 yield 给调用方。
    """

    event_name = "message"  # 初始化事件名；SSE 默认事件名通常叫 message。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    data_lines: list[str] = []  # 初始化数据行缓存；`list[str]` 表示这个列表里放字符串。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
    for line in response.iter_lines(decode_unicode=True):  # 逐行读取流式响应；`iter_lines(...)` 会随着网络数据到达不断吐出新行，`decode_unicode=True` 自动转字符串。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
        if line == "":  # 判断是否遇到空行；SSE 协议里空行表示一个事件结束。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            if data_lines:  # 判断当前事件是否有 data 内容；空列表为 False，非空列表为 True。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                yield event_name, json.loads("".join(data_lines))  # 产出一个事件；`yield` 会把结果交给 for 循环，`"".join(...)` 拼接多行 data，`json.loads(...)` 解析 JSON。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。
            event_name = "message"  # 重置事件名；处理完一个事件后回到默认事件名。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            data_lines = []  # 清空数据行缓存；避免下一条事件混入上一条 data。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            continue  # 跳过本轮后续判断；`continue` 会直接进入下一次 for 循环。详细：`continue` 会跳过本轮循环剩下的代码，直接进入下一轮循环判断。
        if line.startswith("event:"):  # 判断这一行是不是事件名行；`.startswith("event:")` 检查字符串前缀。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            event_name = line[6:].strip()  # 提取事件名；`line[6:]` 从第 7 个字符开始切片，`.strip()` 去掉首尾空白。详细：`.strip()` 会去掉字符串首尾空格；这里用它清理用户输入、模型输出或 SSE 字段，避免多余空白影响后续判断。
        elif line.startswith("data:"):  # 判断这一行是不是数据行；`elif` 表示前面的 if 不成立才检查这里。详细：`elif` 表示“否则再判断这个条件”；只有前面的 `if/elif` 都不成立时，才会检查这一行。
            data_lines.append(line[5:].strip())  # 保存 data 内容；`.append(...)` 往列表末尾加一项，`line[5:]` 去掉 `data:` 前缀。详细：`.strip()` 会去掉字符串首尾空格；这里用它清理用户输入、模型输出或 SSE 字段，避免多余空白影响后续判断。


def load_conversations() -> list[dict]:  # 定义加载会话列表的函数；返回值是字典列表。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    从后端读取当前登录用户的会话列表。

    聊天页面左侧会话栏渲染前，
    会调用这个函数获取可点击的会话按钮数据。

    这个函数主要做几件事：
    1. 先检查 st.session_state 里有没有 access_token。
    2. 未登录时直接返回空列表，不请求后端。
    3. 已登录时调用 GET /api/conversations。
    4. 请求成功返回 items，失败时返回空列表保持页面可渲染。
    """

    if not st.session_state.get("access_token"):  # 判断用户是否未登录；没有 token 时 `.get(...)` 返回空值，`not` 会变成 True。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
        return []  # 未登录时返回空列表；这样页面不会继续请求需要登录的接口。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    response = requests.get(f"{API_BASE}/api/conversations", headers=auth_headers(), timeout=30)  # 请求会话列表接口；`requests.get(url, headers=..., timeout=...)` 发送 GET 请求并设置超时秒数。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
    if response.ok:  # 判断 HTTP 请求是否成功；`response.ok` 在状态码 200-399 时为 True。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        return response.json()["items"]  # 返回后端 items 字段；`response.json()` 把响应体 JSON 转字典，`["items"]` 取会话列表。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    return []  # 请求失败时返回空列表；避免页面因为接口错误直接崩溃。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def load_messages(conversation_id: str) -> list[dict]:  # 定义加载消息列表的函数；`conversation_id` 是会话 ID 字符串。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    从后端读取某个会话的历史消息。

    用户切换会话或进入聊天页右侧区域时，
    会调用这个函数加载聊天气泡内容。

    这个函数主要做几件事：
    1. 接收当前会话 ID。
    2. 调用 GET /api/conversations/{conversation_id}/messages。
    3. 请求时带上 Authorization 认证头。
    4. 成功返回消息列表，失败返回空列表。
    """

    response = requests.get(  # 请求指定会话的消息接口；多行写法让参数更清楚。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
        f"{API_BASE}/api/conversations/{conversation_id}/messages",  # 拼出消息接口 URL；f-string 会把 `{conversation_id}` 替换成真实会话 ID。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        headers=auth_headers(),  # 传入认证请求头；`auth_headers()` 会生成 Authorization: Bearer xxx。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        timeout=30,  # 设置请求超时时间；超过 30 秒还没响应就报错。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # GET 请求参数结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    if response.ok:  # 判断请求是否成功；成功才解析 JSON。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        return response.json()["items"]  # 返回消息列表；`response.json()` 转字典，`["items"]` 取后端返回的数据列表。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    return []  # 失败时返回空列表；保持页面可继续渲染。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def ensure_conversation() -> str | None:  # 定义确保当前有会话的函数；返回会话 ID 字符串，失败时返回 None。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    确保当前页面状态里有一个可用会话 ID。

    聊天页面需要展示消息或发送问题前，
    会先调用这个函数拿到当前会话。

    这个函数主要做几件事：
    1. 先从 st.session_state 读取 conversation_id。
    2. 如果已经有当前会话，直接返回这个 ID。
    3. 如果没有会话，就调用 POST /api/conversations 创建一个。
    4. 创建成功后把新 ID 写回 session_state，失败返回 None。
    """

    conversation_id = st.session_state.get("conversation_id")  # 从页面状态读取当前会话 ID；Streamlit 每次交互会重跑脚本，所以状态要放 session_state。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
    if conversation_id:  # 判断是否已经有会话 ID；非空字符串为 True。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        return conversation_id  # 已有会话时直接返回，不需要新建。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    response = requests.post(  # 当前没有会话时，请求后端创建新会话。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
        f"{API_BASE}/api/conversations",  # 会话创建接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        headers=auth_headers(),  # 带上登录认证请求头。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        json={"title": "New Conversation"},  # 发送 JSON 请求体；`json=...` 会自动序列化并设置 Content-Type。详细：这是函数调用里的关键字参数；`json=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        timeout=30,  # 设置请求超时时间，避免页面一直卡住。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # POST 请求参数结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    if response.ok:  # 判断创建是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        payload = response.json()  # 把后端返回的 JSON 转成字典；里面包含新会话 id。详细：`response.json()` 会把后端返回的 JSON 响应体解析成 Python 字典或列表，然后才能用下标读取字段。
        st.session_state["conversation_id"] = payload["id"]  # 把新会话 ID 存进页面状态；后续重跑脚本还能记住它。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
        return payload["id"]  # 返回新创建的会话 ID。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    return None  # 创建失败时返回 None；调用方会显示错误。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def render_login_register() -> None:  # 定义渲染登录/注册页面的函数；`-> None` 表示它只负责画页面，不返回数据。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    渲染登录和注册页面。

    当侧边栏选择 Login / Register 页面时，
    主脚本会调用这个函数绘制两个 Streamlit tab。

    这个函数主要做几件事：
    1. 创建 Login 和 Register 两个页签。
    2. 在登录表单里收集用户名和密码，并调用后端登录接口。
    3. 登录成功后把 access_token 和 current_user 写入 session_state。
    4. 在注册表单里收集新用户信息，并调用后端注册接口。
    """

    login_tab, register_tab = st.tabs(["Login", "Register"])  # 创建两个页签并接收两个容器；`st.tabs([...])` 返回可用 `with` 填内容的 tab 对象列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

    with login_tab:  # 把下面组件放进登录页签；`with 容器:` 表示缩进里的内容都渲染到这个容器。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
        with st.form("login-form"):  # 用 st.form 把多个输入字段包成一次性提交；`st.form("login-form")` 创建表单上下文，里面输入不会每改一次就提交，只有点击提交按钮才统一提交。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
            username = st.text_input("Username")  # 渲染用户名输入框；`st.text_input(标签)` 返回用户输入的字符串。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            password = st.text_input("Password", type="password")  # 渲染密码输入框；`type="password"` 会把输入内容显示成密码点点。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            submitted = st.form_submit_button("Login")  # 渲染表单提交按钮；`st.form_submit_button(...)` 被点击时返回 True，否则返回 False。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if submitted:  # 判断用户是否点击了登录按钮；只有提交表单后才调用后端登录接口。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            response = requests.post(  # 向后端发送登录请求。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
                f"{API_BASE}/api/auth/login",  # 登录接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
                json={"username": username, "password": password},  # 登录请求体；字典会被 requests 自动转成 JSON。详细：这是函数调用里的关键字参数；`json=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                timeout=30,  # 设置登录请求超时时间。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # POST 请求结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            if response.ok:  # 判断登录是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                payload = response.json()  # 把登录响应 JSON 转成字典；里面有 token 和 user。详细：`response.json()` 会把后端返回的 JSON 响应体解析成 Python 字典或列表，然后才能用下标读取字段。
                st.session_state["access_token"] = payload["access_token"]  # 保存登录 token；后续接口会用它放到 Authorization 请求头里。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
                st.session_state["current_user"] = payload["user"]  # 保存当前用户信息；侧边栏和权限判断会用到。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
                st.success("Login succeeded.")  # 显示成功提示；`st.success(...)` 会渲染绿色提示框。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
            else:  # 登录失败时进入这里。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
                st.error(response.text)  # 显示后端错误文本；`response.text` 是原始响应字符串。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。

    with register_tab:  # 把下面组件放进注册页签。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
        with st.form("register-form"):  # 用 st.form 把注册字段包成一次性提交；这样用户填多个字段时不会每输入一个字符就重跑提交逻辑。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
            username = st.text_input("Register Username")  # 渲染注册用户名输入框；返回用户输入字符串。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            password = st.text_input("Register Password", type="password")  # 渲染注册密码输入框；`type="password"` 隐藏输入内容。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            display_name = st.text_input("Display Name")  # 渲染展示名输入框；用于前端显示用户名称。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            role = st.selectbox("Role", ["user", "admin"], index=0)  # 渲染角色下拉框；`options` 是可选值列表，`index=0` 默认选第一个 user。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            default_city = st.text_input("Default City", value="Shanghai")  # 渲染默认城市输入框；`value=...` 设置输入框默认值。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            submitted = st.form_submit_button("Register")  # 渲染注册提交按钮；点击后返回 True。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if submitted:  # 判断用户是否提交了注册表单。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            response = requests.post(  # 向后端发送注册请求。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
                f"{API_BASE}/api/auth/register",  # 注册接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
                json={  # 注册请求体字典；requests 会自动转 JSON。详细：这是函数调用里的关键字参数；`json=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                    "username": username,  # 传用户名字段给后端。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "password": password,  # 传密码字段给后端。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "display_name": display_name,  # 传展示名字段给后端。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "role": role,  # 传用户选择的角色给后端。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "default_city": default_city,  # 传默认城市给后端。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                },  # JSON 请求体结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
                timeout=30,  # 设置注册请求超时时间。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # POST 请求结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            if response.ok:  # 判断注册是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                st.success("Registration succeeded. You can log in now.")  # 显示注册成功提示；注册成功后用户还需要登录。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
            else:  # 注册失败时进入这里。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
                st.error(response.text)  # 显示后端返回的错误文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。


def render_chat() -> None:  # 定义渲染聊天页面的函数；它只画页面，不返回值。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    渲染聊天主页面。

    当侧边栏选择 Chat 页面时，
    主脚本会调用这个函数绘制会话列表、历史消息和聊天输入框。

    这个函数主要做几件事：
    1. 检查用户是否已登录，未登录时提示先登录。
    2. 左侧加载会话列表，并支持创建或切换会话。
    3. 右侧加载当前会话历史消息和工具轨迹。
    4. 用户发送问题后，调用流式聊天接口并实时更新助手回答。
    """

    if not st.session_state.get("access_token"):  # 判断用户是否未登录；没有 token 就不能聊天。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
        st.warning("Please log in first.")  # 显示黄色警告提示；`st.warning(...)` 用于提醒用户先登录。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        return  # 提前结束函数；`return` 后面的聊天页面逻辑不再执行。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

    conversations = load_conversations()  # 从后端加载当前用户会话列表；返回字典列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    left_column, right_column = st.columns([0.9, 1.6], gap="large")  # 创建左右两列布局；列表里的数字表示列宽比例，`gap="large"` 设置列间距。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

    with left_column:  # 把下面内容放进左侧列。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
        st.subheader("Conversations")  # 渲染小标题；`st.subheader(...)` 比页面标题小一号。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        if st.button("Create Conversation"):  # 渲染创建会话按钮并判断是否点击；`st.button(...)` 点击当轮返回 True。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            st.session_state["conversation_id"] = None  # 清空当前会话 ID；让 ensure_conversation 后面创建新会话。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
            ensure_conversation()  # 调用创建会话函数；如果没有当前会话，它会请求后端新建。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
            st.rerun()  # 立刻重跑 Streamlit 脚本；`st.rerun()` 用于刷新页面状态和会话列表。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        for conversation in conversations:  # 遍历会话列表；每个 conversation 是一个字典。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
            label = conversation["title"] or conversation["id"]  # 计算按钮显示文字；标题为空时用会话 ID 兜底。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            if st.button(label, key=f"conv-{conversation['id']}"):  # 给每个会话渲染按钮；`key=...` 保证多个按钮有唯一身份。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                st.session_state["conversation_id"] = conversation["id"]  # 点击后把当前会话 ID 存进 session_state。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
                st.rerun()  # 重跑页面；让右侧聊天区域加载新会话消息。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。

    with right_column:  # 把下面内容放进右侧列。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
        conversation_id = ensure_conversation()  # 确保当前有可用会话；没有就自动创建。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if conversation_id is None:  # 判断会话创建是否失败。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
            st.error("Failed to create a conversation.")  # 显示错误提示。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
            return  # 提前结束聊天页面渲染。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

        st.subheader("Chat")  # 渲染聊天区域标题。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        messages = load_messages(conversation_id)  # 从后端加载当前会话消息列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        for message in messages:  # 遍历历史消息。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
            st.chat_message(message["role"]).write(message["content"])  # 渲染聊天气泡并写入内容；`st.chat_message(role)` 创建 user/assistant 风格气泡，`.write(...)` 写文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
            if message["tool_trace"]:  # 判断这条消息是否有工具轨迹；空列表为 False，非空为 True。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                st.caption(json.dumps(message["tool_trace"], ensure_ascii=False, indent=2))  # 用小字显示工具轨迹；`json.dumps(..., indent=2)` 格式化 JSON，`ensure_ascii=False` 保留中文。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。

        prompt = st.chat_input("Ask something about reports, weather, or the knowledge base.")  # 渲染聊天输入框；用户按回车发送后返回输入文本，否则返回 None。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if not prompt:  # 判断用户是否还没发送消息；没有输入时不继续调用后端。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
            return  # 提前结束函数，等待用户输入。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

        st.chat_message("user").write(prompt)  # 立即在页面显示用户刚发的消息；不用等后端返回。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        answer_placeholder = st.chat_message("assistant").empty()  # 创建助手消息占位区域；`.empty()` 返回可反复更新的占位容器。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        trace_placeholder = st.empty()  # 创建工具轨迹占位区域；后续可以用 `.code(...)` 不断覆盖内容。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        full_answer = ""  # 初始化完整回答字符串；流式 token 会不断拼到这里。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        tool_events: list[dict] = []  # 初始化工具事件列表；`list[dict]` 表示列表里每项是字典。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。

        with requests.post(  # 发送流式聊天请求；`with` 确保响应对象用完后关闭连接。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
            f"{API_BASE}/api/chat/stream",  # 流式聊天接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
            headers=auth_headers(),  # 带上认证请求头。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            json={"conversation_id": conversation_id, "message": prompt},  # 请求体包含当前会话 ID 和用户问题。详细：这是函数调用里的关键字参数；`json=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            stream=True,  # 开启流式接收；`stream=True` 表示不要一次性等完整响应，而是边到边读。详细：这是函数调用里的关键字参数；`stream=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            timeout=120,  # 设置较长超时时间；模型生成可能比普通请求慢。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        ) as response:  # 把响应对象命名为 response，供下面读取。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            if not response.ok:  # 判断请求是否失败。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                st.error(response.text)  # 显示后端错误文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
                return  # 失败时提前结束，不解析流。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

            for event_name, payload in parse_sse_lines(response):  # 遍历 SSE 事件；`parse_sse_lines(...)` 每次 yield 一个事件名和数据字典。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
                if event_name == "token":  # 判断是否是模型文本片段事件。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                    full_answer += payload["token"]  # 把新 token 拼到完整回答后面；`+=` 表示在原字符串基础上追加。详细：`+=` 表示在原变量基础上追加或累加；这里常用于把流式生成的一小段文本拼到完整回答里。
                    answer_placeholder.markdown(full_answer)  # 更新助手回答显示；`.markdown(...)` 支持 Markdown 格式。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                elif event_name == "tool":  # 判断是否是工具调用事件。详细：`elif` 表示“否则再判断这个条件”；只有前面的 `if/elif` 都不成立时，才会检查这一行。
                    tool_events.append(payload)  # 把工具事件追加到列表；`.append(...)` 在列表末尾加一项。详细：`.append(...)` 会把一个新元素追加到列表末尾，常用于逐步收集消息、事件或 data 行。
                    trace_placeholder.code(  # 更新工具轨迹代码块显示。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                        json.dumps(tool_events, ensure_ascii=False, indent=2),  # 把工具事件列表格式化成漂亮 JSON 字符串。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。
                        language="json",  # 告诉 Streamlit 按 JSON 语法高亮。详细：这是函数调用里的关键字参数；`language=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                    )  # 工具轨迹显示结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
                elif event_name == "meta":  # 判断是否是后端元信息事件，例如缓存后端。详细：`elif` 表示“否则再判断这个条件”；只有前面的 `if/elif` 都不成立时，才会检查这一行。
                    trace_placeholder.code(json.dumps([payload], ensure_ascii=False, indent=2))  # 显示元信息；包成列表是为了和后续工具轨迹显示形状接近。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。


def render_admin() -> None:  # 定义渲染知识库管理页面的函数；只负责画页面。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    渲染管理员知识库管理页面。

    当侧边栏选择 Knowledge Admin 页面时，
    主脚本会调用这个函数展示知识库文件和上传入口。

    这个函数主要做几件事：
    1. 检查用户是否已登录。
    2. 检查当前用户 role 是否为 admin。
    3. 调用后端知识库摘要接口，展示已索引文件和删除按钮。
    4. 通过文件上传组件选择 TXT/PDF，并调用后端上传接口导入知识库。
    """

    user = st.session_state.get("current_user")  # 从页面状态读取当前用户；未登录时可能是 None。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
    if not st.session_state.get("access_token"):  # 判断是否未登录；没有 token 不能访问管理员页面。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
        st.warning("Please log in first.")  # 提示用户先登录。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        return  # 提前结束页面渲染。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    if user is None or user["role"] != "admin":  # 判断是否不是管理员；`or` 表示任一条件成立就进入。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        st.warning("Only admin users can manage the knowledge base.")  # 显示权限不足提示。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        return  # 非管理员直接结束，不展示管理功能。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

    st.subheader("Knowledge Base Management")  # 渲染知识库管理标题。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
    knowledge_response = requests.get(  # 请求知识库摘要接口。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
        f"{API_BASE}/api/knowledge",  # 知识库摘要接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        headers=auth_headers(),  # 带上管理员 token。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        timeout=30,  # 设置请求超时时间。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # GET 请求结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    if knowledge_response.ok:  # 判断摘要接口是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        items = knowledge_response.json()["items"]  # 取知识库文件列表；`response.json()` 转字典，`["items"]` 取列表。详细：`response.json()` 会把后端返回的 JSON 响应体解析成 Python 字典或列表，然后才能用下标读取字段。
        st.write(f"Indexed files: {len(items)}")  # 显示已索引文件数量；`len(items)` 计算列表长度，f-string 拼到文本里。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        for item in items:  # 遍历每个知识库文件记录。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
            left, right = st.columns([3, 1])  # 为每个文件创建左右小列；左边显示信息，右边放删除按钮。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            left.write(f"{item['source']} ({item['chunk_count']} chunks)")  # 在左列显示文件名和 chunk 数；`left.write(...)` 往指定列写内容。详细：前面的 `f` 表示 f-string，字符串里的 `{变量}` 会被替换成变量当前值，常用于拼 URL、ID 或提示文本。
            if right.button("Delete", key=f"delete-{item['file_id']}"):  # 在右列显示删除按钮；`key` 使用 file_id 保证每个按钮唯一。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                delete_response = requests.delete(  # 点击删除后调用后端删除接口。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
                    f"{API_BASE}/api/knowledge/{item['file_id']}",  # 删除接口 URL；f-string 把 file_id 拼进路径。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
                    headers=auth_headers(),  # 带上管理员认证请求头。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                    timeout=30,  # 设置删除请求超时时间。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                )  # DELETE 请求结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
                if delete_response.ok:  # 判断删除是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                    st.success(f"Deleted {item['source']}")  # 显示删除成功提示。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
                    st.rerun()  # 重跑页面；刷新知识库文件列表。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
                else:  # 删除失败时进入这里。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
                    st.error(delete_response.text)  # 显示后端错误文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
    else:  # 知识库摘要接口失败时进入这里。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
        st.error(knowledge_response.text)  # 显示摘要接口错误文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。

    uploaded_files = st.file_uploader(  # 渲染文件上传组件。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        "Upload TXT or PDF files",  # 上传组件标签。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        type=["txt", "pdf"],  # 限制可上传文件后缀；这里只允许 txt 和 pdf。详细：这是函数调用里的关键字参数；`type=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        accept_multiple_files=True,  # 允许一次选择多个文件；返回值会是文件对象列表。详细：这是函数调用里的关键字参数；`accept_multiple_files=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # 文件上传组件结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    if st.button("Upload Files", disabled=not uploaded_files):  # 渲染上传按钮；`disabled=not uploaded_files` 表示没有文件时按钮不可点。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
        file_payload = [  # 构造 requests 需要的 multipart 文件列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            ("files", (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type))  # 每个文件字段包含字段名、文件名、文件二进制内容、MIME 类型。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
            for uploaded_file in (uploaded_files or [])  # 列表推导式遍历上传文件；`uploaded_files or []` 避免 None 不能遍历。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
        ]  # 文件 payload 构造结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
        response = requests.post(  # 调用后端知识库上传接口。详细：`requests` 会向后端发送 HTTP 请求；`headers` 携带登录 token，`json` 发送 JSON 请求体，`timeout` 防止请求一直卡住。
            f"{API_BASE}/api/knowledge/upload",  # 上传接口 URL。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
            headers=auth_headers(),  # 带上管理员认证请求头。详细：这是函数调用里的关键字参数；`headers=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            files=file_payload,  # 传 multipart 文件；`files=...` 是 requests 上传文件的参数。详细：这是函数调用里的关键字参数；`files=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            timeout=120,  # 设置较长超时时间；文件入库和向量化可能较慢。详细：这是函数调用里的关键字参数；`timeout=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        )  # POST 请求结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        if response.ok:  # 判断上传是否成功。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            st.success(json.dumps(response.json(), ensure_ascii=False, indent=2))  # 显示上传结果 JSON；`indent=2` 格式化缩进，`ensure_ascii=False` 保留中文。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。
            st.rerun()  # 重跑页面；刷新知识库文件列表。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
        else:  # 上传失败时进入这里。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
            st.error(response.text)  # 显示后端错误文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。


# 下面三段初始化 Streamlit 页面状态，避免后面读取 key 时 KeyError。
if "access_token" not in st.session_state:  # 判断登录 token 是否还没初始化；`in` 检查字典/状态里有没有这个 key。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    st.session_state["access_token"] = ""  # 初始化 token 为空字符串；空字符串表示未登录。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
if "current_user" not in st.session_state:  # 判断当前用户是否还没初始化。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    st.session_state["current_user"] = None  # 初始化当前用户为 None；None 表示还没有登录用户。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
if "conversation_id" not in st.session_state:  # 判断当前会话 ID 是否还没初始化。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    st.session_state["conversation_id"] = None  # 初始化当前会话为空；进入聊天页后会自动创建。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。

st.title("Resume Agent Platform")  # 渲染页面主标题；`st.title(...)` 会显示大号标题。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
pages = ["Login / Register", "Chat", "Knowledge Admin"]  # 定义侧边栏页面选项；列表顺序就是 radio 的显示顺序。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
selected_page = st.sidebar.radio("Page", pages)  # 在侧边栏渲染单选框；`st.sidebar.radio(...)` 返回当前选择的页面名。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

if st.session_state["current_user"] is not None:  # 判断是否已有登录用户；不是 None 就说明登录成功过。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
    current_user = st.session_state["current_user"]  # 取出当前用户字典；后面显示用户信息和退出按钮。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
    st.sidebar.write(f"{current_user['display_name']} ({current_user['role']})")  # 在侧边栏显示用户名称和角色；f-string 把字典字段拼进文本。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。
    if st.sidebar.button("Logout"):  # 渲染退出按钮并判断是否点击。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        st.session_state["access_token"] = ""  # 清空登录 token；后续请求不再带认证头。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
        st.session_state["current_user"] = None  # 清空当前用户信息。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
        st.session_state["conversation_id"] = None  # 清空当前会话，避免下个用户继承旧会话。详细：`st.session_state` 是 Streamlit 的页面会话状态；脚本每次重跑时，放在这里的数据还能保留下来。
        st.rerun()  # 重跑页面；立刻回到未登录状态。详细：`st.xxx` 是 Streamlit 页面组件 API；调用后会在页面上渲染输入框、按钮、提示、布局或文本。

if selected_page == "Login / Register":  # 判断当前选择的页面是否是登录/注册。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
    render_login_register()  # 渲染登录/注册页面。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
elif selected_page == "Chat":  # 如果不是登录页，再判断是否是聊天页。详细：`elif` 表示“否则再判断这个条件”；只有前面的 `if/elif` 都不成立时，才会检查这一行。
    render_chat()  # 渲染聊天页面。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
else:  # 剩下的页面就是 Knowledge Admin。详细：`else` 表示前面的条件都不成立时执行这里；它不再写条件，属于兜底分支。
    render_admin()  # 渲染管理员知识库页面。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
