"""
这个模块是 Resume Agent Platform 的 FastAPI 后端入口。

主要职责包括：
1. 创建 FastAPI 应用对象，并初始化数据库、缓存、RAG 工具和 Agent 运行时。
2. 提供注册、登录、会话管理、消息读取、流式聊天和知识库管理接口。
3. 通过 FastAPI 的 Depends 依赖注入自动获取当前用户和数据库 session。
4. 把 Agent 生成器事件编码成 SSE，让前端可以边生成边展示回答和工具轨迹。

这里的注释会同时解释：
- Pydantic 请求模型如何约束接口入参。
- FastAPI 路由装饰器和依赖注入怎么工作。
- 为什么流式接口要在 finally 里保存助手最终回答。
"""

from __future__ import annotations  # 延迟解析类型标注，支持 `list[dict] | None` 等现代类型写法。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

import json  # 负责消息工具轨迹和 SSE 数据的 JSON 序列化。详细：`import` 会加载 Python 模块，后面的代码才能使用 `json` 提供的函数、类或常量。
import sys  # 用来调整 import 搜索路径，确保从后端目录启动时也能找到项目包。详细：`import` 会加载 Python 模块，后面的代码才能使用 `sys` 提供的函数、类或常量。
import uuid  # 生成随机会话 ID，避免不同会话冲突。详细：`import` 会加载 Python 模块，后面的代码才能使用 `uuid` 提供的函数、类或常量。
from pathlib import Path  # 用 pathlib 计算工作区路径，比手写字符串路径更稳妥。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status  # FastAPI 核心能力：依赖注入、应用对象、上传文件、HTTP 错误和状态码。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from fastapi.responses import StreamingResponse  # StreamingResponse 用于把生成器内容持续推给前端。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer  # HTTPBearer 负责解析 Authorization: Bearer xxx 请求头。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from pydantic import BaseModel  # BaseModel 用于定义请求体结构和类型校验。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from sqlmodel import Session, select  # Session 表示数据库会话，select 用于构造 SQLModel 查询。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。


# 这一段把工作区根目录加入 sys.path，解决直接运行 backend/app.py 时找不到本地包的问题。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 当前文件在 backend 下，parents[2] 回到外层工作区目录。详细：`Path` 是 pathlib 的路径对象；`.resolve()` 转成绝对路径，`.parents[...]` 可以按层级向上找父目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 如果工作区根目录还不在 Python 搜索路径里，就插入一次。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 插到最前面，让本地源码包优先被导入。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

from resume_agent_platform.services.agent_runtime import AgentRuntime  # 导入 Agent 运行时，负责规划、调工具和生成回答。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from resume_agent_platform.services.auth import (  # 导入认证服务函数。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
    authenticate_user,  # 校验用户名和密码。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    create_access_token,  # 根据用户生成 JWT 登录 token。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    register_user,  # 创建新用户。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    resolve_user_from_token,  # 根据 JWT token 找回用户。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
)  # 认证函数导入结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
from resume_agent_platform.services.cache import CacheService  # 导入缓存服务，用于会话消息和工具轨迹缓存。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from resume_agent_platform.services.rag_tool import RagToolService  # 导入 RAG 工具服务，用于知识库检索和管理。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from resume_agent_platform.storage.database import (  # 导入数据库模型和连接工具。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
    Conversation,  # 会话表模型。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    Message,  # 消息表模型。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    User,  # 用户表模型。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    engine,  # 数据库 engine，流式接口保存最终回答时会新建 Session 使用。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    get_session,  # FastAPI 依赖：为每个请求提供数据库 session。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    init_db,  # 初始化数据库表。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    utc_now,  # 生成统一 UTC 时间字符串。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
)  # 数据库相关对象导入结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。


# 下面这些 Pydantic 模型定义了各接口请求体的字段和默认值。
class RegisterRequest(BaseModel):
    """注册接口请求体。"""

    username: str  # 用户名，后端会去掉首尾空格后入库。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    password: str  # 明文密码，只用于注册时生成密码哈希。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    display_name: str = ""  # 展示名称，可选；为空时认证服务会用 username 兜底。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
    role: str = "user"  # 请求角色，默认普通用户；是否允许 admin 还要看认证服务配置。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
    default_city: str = "上海"  # 默认城市，天气工具会使用这个字段。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。


class LoginRequest(BaseModel):
    """登录接口请求体。"""

    username: str  # 登录用户名。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    password: str  # 登录密码，后端会和数据库里的密码哈希做校验。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。


class CreateConversationRequest(BaseModel):
    """创建会话接口请求体。"""

    title: str = "新会话"  # 新会话标题，前端不传时使用默认中文标题。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。


class ChatRequest(BaseModel):
    """流式聊天接口请求体。"""

    conversation_id: str  # 当前要聊天的会话 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    message: str  # 用户本轮发送的消息文本。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。


# 这一段创建全局应用和服务实例；这些对象会在进程内复用。
app = FastAPI(title="resume-agent-platform", version="0.1.0")  # 创建 FastAPI 应用对象，同时设置 OpenAPI 标题和版本。详细：`FastAPI(...)` 创建后端应用对象；后续的 `@app.get`、`@app.post` 都会把函数挂到这个应用上。
security = HTTPBearer(auto_error=False)  # 解析 Bearer Token；auto_error=False 表示没带 token 时由我们自定义错误。详细：`HTTPBearer` 专门解析 `Authorization: Bearer xxx` 请求头；`auto_error=False` 表示没带 token 时不自动报错，而是交给我们自己返回中文错误。
cache_service = CacheService()  # 初始化缓存服务，优先连 Redis，失败时用 fakeredis。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
rag_tool_service = RagToolService()  # 初始化 RAG 工具服务，内部会拿到底层 RAG 服务单例。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
agent_runtime = AgentRuntime(cache_service=cache_service, rag_tool_service=rag_tool_service)  # 把缓存和 RAG 工具注入 Agent 运行时。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
init_db()  # 应用导入时先确保数据库表存在，方便本地直接启动。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。


def serialize_user(user: User) -> dict:  # 把数据库 User 模型转成接口可返回的字典。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    把数据库里的用户对象转换成前端可以安全接收的字典。

    当前端登录、注册或需要展示当前用户信息时，
    后端会调用这个函数统一整理 User 模型。

    这个函数主要做几件事：
    1. 接收数据库查询得到的 User 对象。
    2. 只挑选前端需要展示或判断权限的字段。
    3. 不返回 password_hash，避免把密码哈希暴露给前端。
    4. 返回普通 dict，方便 FastAPI 自动转成 JSON。
    """

    return {  # 手动挑选字段，避免把密码哈希等敏感信息返回给前端。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        "id": user.id,  # 用户 ID。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "username": user.username,  # 用户名。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "role": user.role,  # 用户角色。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "display_name": user.display_name,  # 展示名称。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "default_city": user.default_city,  # 默认城市。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "created_at": user.created_at,  # 注册时间。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
    }  # 用户序列化结果结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。


def serialize_message(message: Message) -> dict:  # 把数据库 Message 模型转成接口可返回的字典。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    把数据库里的消息对象转换成前端聊天窗口需要的字典。

    当前端加载某个会话的历史消息时，
    后端会逐条调用这个函数整理 Message 模型。

    这个函数主要做几件事：
    1. 接收数据库查询得到的 Message 对象。
    2. 把数据库里保存成字符串的 tool_trace_json 解析成真正的列表。
    3. 如果历史数据里的 JSON 损坏，就用空列表兜底，避免接口报错。
    4. 返回消息 ID、角色、正文、工具轨迹和创建时间。
    """

    try:  # tool_trace_json 正常情况下是 JSON 字符串。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
        tool_trace = json.loads(message.tool_trace_json)  # 把工具轨迹字符串还原成 Python 列表。详细：`json.loads(...)` 会把 JSON 字符串还原成 Python 字典或列表；如果字符串格式不合法会抛 JSONDecodeError。
    except json.JSONDecodeError:  # 如果历史数据损坏或不是合法 JSON，就不要让接口崩溃。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
        tool_trace = []  # 使用空列表作为兜底工具轨迹。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    return {  # 返回前端展示消息所需的字段。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        "id": message.id,  # 消息 ID。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "conversation_id": message.conversation_id,  # 所属会话 ID。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "role": message.role,  # 消息角色，通常是 user 或 assistant。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "content": message.content,  # 消息正文。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "tool_trace": tool_trace,  # 已解析的工具调用轨迹。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "created_at": message.created_at,  # 消息创建时间。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
    }  # 消息序列化结果结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。


# 读取消息时先查缓存；缓存没有命中时再查数据库，并把结果写回缓存。
def load_conversation_messages(session: Session, conversation_id: str) -> list[dict]:  # 读取一个会话的所有消息。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    加载某个会话的历史消息列表。

    当前端打开或切换会话时，
    /api/conversations/{conversation_id}/messages 接口会调用这个函数。

    这个函数主要做几件事：
    1. 先用 conversation_id 去缓存服务里查消息列表。
    2. 如果缓存命中，直接返回缓存结果，减少数据库查询。
    3. 如果缓存没有命中，就从 Message 表按 ID 顺序查询。
    4. 把数据库模型序列化成字典列表，并写回缓存。
    """

    cached = cache_service.get_messages(conversation_id)  # 尝试从 Redis/fakeredis 读取消息列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    if cached is not None:  # 如果缓存命中，就不再访问数据库。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        return cached  # 直接返回缓存数据。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    messages = session.exec(  # 缓存未命中时查询数据库。详细：`session.exec(...)` 会把 SQLModel 查询真正发送给数据库执行；括号里通常是 `select(...)` 构造出来的查询对象。
        select(Message)  # 构造查询：目标表是 Message。详细：`select(...)` 用来构造查询语句；它本身还不访问数据库，通常要交给 `session.exec(...)` 执行。
        .where(Message.conversation_id == conversation_id)  # 只查当前会话的消息。详细：`.where(...)` 给查询增加筛选条件，只保留满足条件的数据库记录，类似 SQL 里的 WHERE。
        .order_by(Message.id)  # 按消息 ID 升序，保证前端展示顺序正确。详细：`.order_by(...)` 给查询结果排序；`.desc()` 表示倒序，常用于把最新记录排在前面。
    ).all()  # 执行查询并取出全部结果。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    payload = [serialize_message(message) for message in messages]  # 列表推导式：把每条 Message 模型转成字典。详细：方括号里的 `for ... in ...` 是列表推导式，会遍历数据并生成一个新列表，比手写循环更紧凑。
    cache_service.set_messages(conversation_id, payload)  # 写入缓存，下次读取同一会话会更快。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return payload  # 返回消息列表。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


# 追加消息时必须同时更新会话更新时间，并清理旧缓存，保证列表页和聊天记录都是新数据。
def append_message(
    session: Session,  # 当前数据库会话。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    conversation_id: str,  # 要追加消息的会话 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    role: str,  # 消息角色，通常是 user 或 assistant。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    content: str,  # 消息正文。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    tool_trace: list[dict] | None = None,  # 助手消息可带工具轨迹；用户消息通常为空。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
) -> Message:  # 返回写入数据库后的消息对象。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
    """
    向指定会话追加一条新的聊天消息。

    当用户发送消息，或者 Agent 流式回答结束后，
    后端都会调用这个函数把消息持久化到数据库。

    这个函数主要做几件事：
    1. 根据 conversation_id、role、content 创建 Message 对象。
    2. 把工具轨迹 tool_trace 转成 JSON 字符串保存。
    3. 同步更新 Conversation.updated_at，让会话列表按最新活跃时间排序。
    4. 提交数据库事务，并清理旧缓存，保证下次读取到新消息。
    """

    message = Message(  # 创建消息模型对象，还没有提交到数据库。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        conversation_id=conversation_id,  # 绑定所属会话。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        role=role,  # 保存消息角色。详细：这是函数调用里的关键字参数；`role=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        content=content,  # 保存消息正文。详细：这是函数调用里的关键字参数；`content=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        tool_trace_json=json.dumps(tool_trace or [], ensure_ascii=False),  # 把工具轨迹转成 JSON 字符串；None 时保存空数组。详细：这是函数调用里的关键字参数；`tool_trace_json=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # 消息对象构造结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    session.add(message)  # 把新消息加入当前数据库事务。详细：`.add(...)` 会把对象加入当前数据库会话的待保存列表；真正写入还要等后面的 `commit()`。
    conversation = session.get(Conversation, conversation_id)  # 按主键读取对应会话，用于更新时间。详细：`session.get(模型, 主键)` 会按主键快速查询一条记录；查不到时返回 None。
    if conversation is not None:  # 正常情况下会话存在；这里做空判断避免异常。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        conversation.updated_at = utc_now()  # 更新会话最近活跃时间，列表页排序依赖它。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        session.add(conversation)  # 把更新后的会话对象也加入事务。详细：`.add(...)` 会把对象加入当前数据库会话的待保存列表；真正写入还要等后面的 `commit()`。
    session.commit()  # 提交事务，消息和会话更新时间一起写入数据库。详细：`.commit()` 会提交当前数据库事务，把前面 add 或修改过的数据真正写入数据库文件。
    session.refresh(message)  # 刷新消息对象，拿到数据库生成的 ID 和默认字段。详细：`.refresh(...)` 会从数据库重新读取这条记录，拿到数据库生成的 ID、默认值等最新字段。
    cache_service.invalidate_conversation(conversation_id)  # 删除旧消息缓存，避免下一次读取到旧列表。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return message  # 返回已写入的消息对象。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def require_admin(user: User) -> None:  # 检查当前用户是否是管理员。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    校验当前用户是否拥有管理员权限。

    知识库上传、删除和摘要接口在执行真正业务逻辑前，
    会先调用这个函数做权限检查。

    这个函数主要做几件事：
    1. 接收已经登录并解析出的 User 对象。
    2. 判断 user.role 是否等于 admin。
    3. 如果不是管理员，抛出 403 错误阻止继续执行。
    4. 如果是管理员，不返回任何内容，让调用方继续往下走。
    """

    if user.role != "admin":  # 只有 role 为 admin 的用户可以继续访问。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        raise HTTPException(  # 不满足权限时抛出 FastAPI HTTP 异常。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
            status_code=status.HTTP_403_FORBIDDEN,  # 403 表示已登录但没有权限。详细：这是函数调用里的关键字参数；`status_code=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            detail="需要管理员权限",  # 返回给前端的错误信息。详细：这是函数调用里的关键字参数；`detail=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        )  # HTTPException 构造结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。


# FastAPI 会先执行 Depends(security) 和 Depends(get_session)，再把结果传入这个函数。
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),  # 从 Authorization 请求头解析出来的 Bearer 凭证。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
    session: Session = Depends(get_session),  # 当前请求的数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
) -> User:  # 返回当前登录用户。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
    """
    根据 Authorization 请求头解析当前登录用户。

    每个需要登录的接口都会通过 Depends(get_current_user)
    自动调用这个函数，FastAPI 会把解析出的用户传给路由函数。

    这个函数主要做几件事：
    1. 通过 HTTPBearer 读取 Authorization: Bearer xxx 请求头。
    2. 如果没有携带 token，返回 401 未登录错误。
    3. 调用 resolve_user_from_token() 校验 JWT 并查询用户。
    4. 如果 token 无效或用户不存在，把业务错误转换成 401 响应。
    """

    if credentials is None:  # 没带 Authorization 头时，security 会返回 None。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        raise HTTPException(  # 抛出未登录错误。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
            status_code=status.HTTP_401_UNAUTHORIZED,  # 401 表示需要认证。详细：这是函数调用里的关键字参数；`status_code=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            detail="未登录",  # 返回给前端的错误信息。详细：这是函数调用里的关键字参数；`detail=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        )  # HTTPException 构造结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    try:  # token 可能无效、过期或对应用户不存在。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
        return resolve_user_from_token(session, credentials.credentials)  # 从 Bearer token 解析并读取用户对象。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    except ValueError as exc:  # auth 服务会用 ValueError 表示认证失败原因。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
        raise HTTPException(  # 转成 HTTP 401 响应。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
            status_code=status.HTTP_401_UNAUTHORIZED,  # 认证失败状态码。详细：这是函数调用里的关键字参数；`status_code=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            detail=str(exc),  # 把业务错误信息返回给前端。详细：这是函数调用里的关键字参数；`detail=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        ) from exc  # 保留原始异常链，方便日志排查。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。


def get_accessible_conversation(
    conversation_id: str,  # 待访问的会话 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    current_user: User,  # 当前登录用户。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    session: Session,  # 当前数据库会话。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
) -> Conversation:  # 返回已通过权限校验的会话对象。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
    """
    读取指定会话，并确认当前用户有权限访问它。

    获取历史消息和发起聊天前，
    后端都会先调用这个函数，避免用户访问别人的会话。

    这个函数主要做几件事：
    1. 根据 conversation_id 从数据库读取 Conversation。
    2. 如果会话不存在，返回 404 错误。
    3. 如果会话不属于当前用户且当前用户不是管理员，返回 403 错误。
    4. 权限通过后，返回会话对象给后续逻辑使用。
    """

    conversation = session.get(Conversation, conversation_id)  # 按主键读取会话。详细：`session.get(模型, 主键)` 会按主键快速查询一条记录；查不到时返回 None。
    if conversation is None:  # 会话不存在时返回 404。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        raise HTTPException(status_code=404, detail="会话不存在")  # 404 表示资源不存在。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
    if conversation.user_id != current_user.id and current_user.role != "admin":  # 非本人会话且不是管理员时禁止访问。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        raise HTTPException(status_code=403, detail="无权访问该会话")  # 403 表示没有权限。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
    return conversation  # 权限通过，返回会话对象。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def encode_sse(event_name: str, data: dict) -> str:  # 把事件名和数据编码成 SSE 文本格式。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    把一个事件名称和数据字典编码成 SSE 文本。

    chat_stream() 的内部生成器每拿到一个 Agent 事件，
    都会调用这个函数转换成前端能流式读取的 text/event-stream 格式。

    这个函数主要做几件事：
    1. 接收事件名 event_name，比如 meta、tool、token、done。
    2. 把 data 字典转成 JSON 字符串，并保留中文。
    3. 按 SSE 协议拼出 event 行、data 行和结束空行。
    4. 返回可直接 yield 给 StreamingResponse 的字符串。
    """

    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"  # SSE 每个事件由 event/data 行组成，空行表示一个事件结束。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


@app.on_event("startup")  # FastAPI 启动事件，在应用启动时执行一次。app.on_event("startup")是固定写法，表示注册一个在应用启动时执行的函数。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def on_startup() -> None:  # 启动回调函数。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    FastAPI 应用启动时执行的初始化回调。

    当 uvicorn 或其他 ASGI 服务启动这个后端应用时，
    FastAPI 会自动调用被 @app.on_event("startup") 注册的函数。

    这个函数主要做几件事：
    1. 在服务真正接收请求前运行。
    2. 调用 init_db() 检查数据库表是否存在。
    3. 如果表不存在，就按 SQLModel 模型创建表。
    4. 不返回业务数据，只负责启动阶段准备工作。
    """

    init_db()  # 再次执行建表逻辑，保证通过 ASGI 服务启动时数据库也准备好。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。


@app.post("/api/auth/register")  # 注册 POST 路由，接收 JSON 请求体。后段定义什么路径，前端就定义什么路径。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def register(payload: RegisterRequest, session: Session = Depends(get_session)):  # payload 由 Pydantic 校验，session 由依赖注入提供。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
    """
    注册新用户接口。

    当前端向 /api/auth/register 发送 POST 请求时，
    FastAPI 会自动执行这个函数。

    这个接口主要做几件事：
    1. 接收前端传来的注册信息 payload。
    2. 通过 Depends(get_session) 自动获取数据库 session。
    3. 调用 register_user() 创建用户。
    4. 如果用户名重复等注册失败，返回 400 错误。
    5. 如果注册成功，返回序列化后的用户信息。
    """


    try:  # 注册可能因为用户名重复等业务错误失败。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
        user = register_user(  # 调用认证服务创建用户。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            session=session,  # 传入数据库 session。详细：这是函数调用里的关键字参数；`session=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            username=payload.username.strip(),  # 去掉用户名首尾空格，避免同名变体。详细：这是函数调用里的关键字参数；`username=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            password=payload.password,  # 传入明文密码，由 auth 服务负责哈希。详细：这是函数调用里的关键字参数；`password=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            display_name=payload.display_name.strip(),  # 去掉展示名首尾空格。详细：这是函数调用里的关键字参数；`display_name=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            default_city=payload.default_city.strip(),  # 去掉城市首尾空格。详细：这是函数调用里的关键字参数；`default_city=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            requested_role=payload.role.strip().lower(),  # 角色转小写，减少输入大小写差异。详细：这是函数调用里的关键字参数；`requested_role=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        )  # 注册服务调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    except ValueError as exc:  # auth 服务用 ValueError 表示可预期业务错误。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
        raise HTTPException(status_code=400, detail=str(exc)) from exc  # 转成 400 Bad Request 返回给前端。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
    return {"user": serialize_user(user)}  # 注册成功后返回用户信息，不返回 token，前端仍需登录。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。


@app.post("/api/auth/login")  # 登录 POST 路由。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def login(payload: LoginRequest, session: Session = Depends(get_session)):  # 接收登录请求体和数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
    """
    用户登录接口。

    当前端向 /api/auth/login 发送 POST 请求时，
    FastAPI 会自动解析请求体 payload，并通过 Depends(get_session)
    自动提供数据库 session。

    这个接口主要做几件事：
    1. 接收前端传来的用户名和密码。
    2. 调用 authenticate_user() 校验用户名和密码。
    3. 如果校验失败，返回 401 未认证错误。
    4. 如果校验成功，生成 JWT token。
    5. 返回 access_token、token_type 和当前用户信息。
    """

    user = authenticate_user(  # 调用认证服务校验用户名和密码。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        session=session,  # 传入数据库 session。详细：这是函数调用里的关键字参数；`session=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        username=payload.username.strip(),  # 去掉用户名首尾空格。详细：这是函数调用里的关键字参数；`username=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        password=payload.password,  # 传入用户输入的明文密码。详细：这是函数调用里的关键字参数；`password=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # 登录校验调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    if user is None:  # None 表示用户名不存在或密码错误。详细：`if` 会根据条件决定是否执行下面缩进代码；`is None`/`is not None` 专门用来判断变量是不是空值 None。
        raise HTTPException(status_code=401, detail="用户名或密码错误")  # 返回统一错误，避免泄露用户名是否存在。详细：`raise HTTPException(...)` 会中断当前接口，并让 FastAPI 直接返回指定状态码和错误信息给前端。
    token = create_access_token(user)  # 生成 JWT 登录 token。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    return {  # 返回前端登录态需要的数据。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        "access_token": token,  # Bearer Token 字符串。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "token_type": "bearer",  # token 类型，前端会按 Bearer 放进 Authorization 头。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        "user": serialize_user(user),  # 当前用户信息。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
    }  # 登录响应结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。


@app.get("/api/conversations")  # 获取当前用户会话列表。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def list_conversations(
    current_user: User = Depends(get_current_user),  # 先解析当前用户，未登录会直接 401。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
    session: Session = Depends(get_session),  # 注入数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    列出当前登录用户自己的会话。

    当前端进入聊天页或刷新会话列表时，
    会向 /api/conversations 发送 GET 请求触发这个接口。

    这个接口主要做几件事：
    1. 通过 Depends(get_current_user) 先确认用户已登录。
    2. 通过 Depends(get_session) 获取当前请求的数据库 session。
    3. 只查询 user_id 等于当前用户 ID 的会话。
    4. 按 updated_at 倒序返回，让最新会话排在最前面。
    """

    conversations = session.exec(  # 执行会话查询。详细：`session.exec(...)` 会把 SQLModel 查询真正发送给数据库执行；括号里通常是 `select(...)` 构造出来的查询对象。
        select(Conversation)  # 查询 Conversation 表。详细：`select(...)` 用来构造查询语句；它本身还不访问数据库，通常要交给 `session.exec(...)` 执行。
        .where(Conversation.user_id == current_user.id)  # 只查当前用户自己的会话。详细：`.where(...)` 给查询增加筛选条件，只保留满足条件的数据库记录，类似 SQL 里的 WHERE。
        .order_by(Conversation.updated_at.desc())  # 按最近更新时间倒序，最新会话排前面。详细：`.order_by(...)` 给查询结果排序；`.desc()` 表示倒序，常用于把最新记录排在前面。
    ).all()  # 执行查询并取全部结果。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    return {"items": [conversation.model_dump() for conversation in conversations]}  # model_dump 把 SQLModel 对象转成字典列表。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。


@app.post("/api/conversations")  # 创建新会话。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def create_conversation(
    payload: CreateConversationRequest,  # 请求体里可带标题。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
    session: Session = Depends(get_session),  # 当前数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    为当前登录用户创建一个新的聊天会话。

    当前端点击创建会话，或者聊天页发现还没有当前会话时，
    会向 /api/conversations 发送 POST 请求触发这个接口。

    这个接口主要做几件事：
    1. 接收前端传来的会话标题 payload。
    2. 使用当前登录用户 ID 绑定会话归属。
    3. 生成一个 conv- 开头的随机会话 ID。
    4. 提交数据库后返回新会话信息。
    """

    conversation = Conversation(  # 构造会话模型对象。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        id=f"conv-{uuid.uuid4().hex[:12]}",  # 使用 UUID 前 12 位生成短随机 ID，并加 conv 前缀。详细：这是函数调用里的关键字参数；`id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        user_id=current_user.id,  # 会话归属当前用户。详细：这是函数调用里的关键字参数；`user_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        title=payload.title or "新会话",  # 标题为空时使用默认标题。详细：这是函数调用里的关键字参数；`title=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # 会话对象构造结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    session.add(conversation)  # 加入数据库事务。详细：`.add(...)` 会把对象加入当前数据库会话的待保存列表；真正写入还要等后面的 `commit()`。
    session.commit()  # 提交事务，写入数据库。详细：`.commit()` 会提交当前数据库事务，把前面 add 或修改过的数据真正写入数据库文件。
    session.refresh(conversation)  # 刷新对象，确保默认字段完整。详细：`.refresh(...)` 会从数据库重新读取这条记录，拿到数据库生成的 ID、默认值等最新字段。
    return conversation.model_dump()  # 返回字典给前端。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


@app.get("/api/conversations/{conversation_id}/messages")  # 获取指定会话消息列表。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def get_messages(
    conversation_id: str,  # 路径参数，来自 URL 中的 {conversation_id}。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
    session: Session = Depends(get_session),  # 当前数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    读取指定会话的历史消息。

    当前端打开某个会话时，
    会向 /api/conversations/{conversation_id}/messages 发送 GET 请求。

    这个接口主要做几件事：
    1. 从 URL 路径里接收 conversation_id。
    2. 通过 get_current_user 确认当前用户已登录。
    3. 调用 get_accessible_conversation() 校验会话是否存在且可访问。
    4. 调用 load_conversation_messages() 返回缓存或数据库里的消息列表。
    """

    get_accessible_conversation(conversation_id, current_user, session)  # 先确认会话存在且当前用户可访问。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return {"items": load_conversation_messages(session, conversation_id)}  # 返回缓存或数据库中的消息列表。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。


@app.post("/api/chat/stream")  # 流式聊天接口，前端用 stream=True 接收 SSE。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def chat_stream(
    payload: ChatRequest,  # 聊天请求体，包含会话 ID 和用户消息。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
    session: Session = Depends(get_session),  # 当前请求数据库 session。详细：这里的 `Depends(get_session)` 是 FastAPI 依赖注入；每次请求进来前会自动打开一个数据库 Session，并把它赋值给这个参数，请求结束后由 `get_session()` 里的 `with` 自动关闭连接。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    接收用户消息，并以 SSE 流式返回 Agent 回答。

    当前端在聊天输入框发送问题时，
    会向 /api/chat/stream 发送 POST 请求，并用 stream=True 持续读取响应。

    这个接口主要做几件事：
    1. 校验当前用户是否能访问 payload.conversation_id 对应的会话。
    2. 先把用户本轮消息保存进数据库。
    3. 读取历史消息和用户快照，交给 AgentRuntime 生成回答。
    4. 返回 StreamingResponse，让前端边接收 token 边展示助手回复。
    """

    conversation = get_accessible_conversation(payload.conversation_id, current_user, session)  # 校验会话权限，并拿到会话对象。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    append_message(  # 先把用户本轮消息写入数据库。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        session=session,  # 使用当前请求 session。详细：这是函数调用里的关键字参数；`session=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        conversation_id=conversation.id,  # 写入当前会话。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        role="user",  # 角色是用户。详细：这是函数调用里的关键字参数；`role=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
        content=payload.message,  # 消息正文是用户输入。详细：这是函数调用里的关键字参数；`content=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
    )  # 用户消息追加结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    history_messages = load_conversation_messages(session, conversation.id)  # 读取包含刚刚用户消息在内的历史消息。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    user_snapshot = serialize_user(current_user)  # 把当前用户转成普通字典，避免流式生成过程中绑定数据库对象。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

    def event_stream():  # 内部生成器函数，StreamingResponse 会不断消费它的 yield。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        把 AgentRuntime 的事件流转换成 SSE 文本。

        StreamingResponse 会持续消费这个内部生成器，
        每次 yield 的字符串都会立刻推送给前端。

        这个生成器主要做几件事：
        1. 调用 agent_runtime.stream() 逐个获取 meta、tool、token、done 事件。
        2. 用 encode_sse() 把事件字典转换成 SSE 协议文本。
        3. 通过 state_holder 收集最终回答和工具轨迹。
        4. 在 finally 中用独立数据库 session 保存助手最终回答。
        """

        state_holder: dict = {}  # 可变字典，用来从 Agent 生成器里拿到最终 answer 和 tool_events。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
        try:  # try/finally 确保即使客户端断开，也尽量保存已经生成的回答。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
            for event in agent_runtime.stream(  # 逐个消费 AgentRuntime 产出的事件。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
                user=user_snapshot,  # 当前用户快照。详细：这是函数调用里的关键字参数；`user=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                conversation_id=conversation.id,  # 当前会话 ID。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                query=payload.message,  # 用户问题。详细：这是函数调用里的关键字参数；`query=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                history_messages=history_messages,  # 历史消息上下文。详细：这是函数调用里的关键字参数；`history_messages=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                state_holder=state_holder,  # 用于回传最终状态。详细：这是函数调用里的关键字参数；`state_holder=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            ):  # Agent 事件流调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
                yield encode_sse(event["event"], event["data"])  # 把事件名和数据编码成 SSE 文本后推给前端。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。
        finally:  # 生成器结束、报错或客户端断开时都会进入 finally。详细：`finally` 里的代码无论前面成功、报错还是客户端断开都会尽量执行，适合做收尾保存或释放资源。
            answer_text = state_holder.get("answer", "").strip()  # 读取累计助手回答，并去掉首尾空白。详细：`.strip()` 会去掉字符串首尾空格；这里用它清理用户输入、模型输出或 SSE 字段，避免多余空白影响后续判断。
            tool_events = state_holder.get("tool_events", [])  # 读取工具调用轨迹，默认空列表。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            if answer_text:  # 只有真的生成了回答才写入数据库。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                with Session(engine) as final_session:  # 新建独立 session，因为原请求 session 可能已经结束或不适合在流结束后继续用。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
                    append_message(  # 保存助手最终回答。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                        session=final_session,  # 使用独立数据库 session。详细：这是函数调用里的关键字参数；`session=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                        conversation_id=conversation.id,  # 写入同一个会话。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                        role="assistant",  # 角色是助手。详细：这是函数调用里的关键字参数；`role=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                        content=answer_text,  # 保存完整助手回答。详细：这是函数调用里的关键字参数；`content=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                        tool_trace=tool_events,  # 保存本轮工具轨迹。详细：这是函数调用里的关键字参数；`tool_trace=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                    )  # 助手消息追加结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。

    return StreamingResponse(event_stream(), media_type="text/event-stream")  # 返回流式响应；media_type 告诉浏览器这是 SSE 文本流。详细：`StreamingResponse` 适合返回生成器内容；前端不用等完整回答生成完，可以边收到一段边显示一段。


@app.get("/api/knowledge")  # 管理员获取知识库摘要。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def knowledge_summary(
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    返回知识库文件列表和统计信息。

    当前端管理员进入 Knowledge Admin 页面时，
    会向 /api/knowledge 发送 GET 请求获取知识库摘要。

    这个接口主要做几件事：
    1. 通过 get_current_user 获取当前登录用户。
    2. 调用 require_admin() 确认用户是管理员。
    3. 调用 rag_tool_service.knowledge_summary() 读取底层知识库摘要。
    4. 返回文件列表、chunk 数量等管理页面需要的数据。
    """

    require_admin(current_user)  # 只有管理员可以查看知识库管理信息。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return rag_tool_service.knowledge_summary()  # 调用 RAG 工具服务返回摘要。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


@app.post("/api/knowledge/upload")  # 管理员上传知识库文件。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def upload_knowledge(
    files: list[UploadFile] = File(...),  # File(...) 表示这是 multipart/form-data 文件字段，且必填。详细：`File(...)` 告诉 FastAPI 这个参数来自 multipart/form-data 上传文件而不是 JSON；`...` 表示必填，`list[UploadFile]` 表示可以一次接收多个上传文件。
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    上传 TXT 或 PDF 文件，并导入知识库。

    当前端管理员选择文件并点击上传时，
    会用 multipart/form-data 调用 /api/knowledge/upload。

    这个接口主要做几件事：
    1. 通过 File(...) 接收一个或多个上传文件。
    2. 校验当前用户必须是管理员。
    3. 把上传文件列表交给 RagToolService。
    4. 返回底层 RAG 服务的入库结果。
    """

    require_admin(current_user)  # 校验管理员权限。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return rag_tool_service.ingest_uploads(files)  # 把上传文件交给 RAG 服务处理。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


@app.delete("/api/knowledge/{file_id}")  # 管理员按 file_id 删除知识库文件。详细：以 `@` 开头的是装饰器，FastAPI 会把下面紧跟的函数注册成接口或启动事件；括号里的路径和方法决定前端应该用什么 URL 和 HTTP 方法调用。
def delete_knowledge(
    file_id: str,  # 路径参数，表示要删除的文件 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    current_user: User = Depends(get_current_user),  # 当前登录用户。详细：这里的 `Depends(get_current_user)` 是 FastAPI 依赖注入；接口主体执行前会先调用 `get_current_user()`，token 有效时把返回的 User 赋值给这个参数，未登录或 token 无效时直接抛 401，后面的代码不会继续执行。
):  # 路由函数参数定义结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    """
    从知识库删除指定文件。

    当前端管理员点击某个文件的 Delete 按钮时，
    会向 /api/knowledge/{file_id} 发送 DELETE 请求。

    这个接口主要做几件事：
    1. 从 URL 路径里接收要删除的 file_id。
    2. 校验当前用户必须是管理员。
    3. 调用 RagToolService 删除文件记录和相关向量。
    4. 返回删除结果给前端刷新页面。
    """

    require_admin(current_user)  # 校验管理员权限。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    return rag_tool_service.delete_file(file_id)  # 调用 RAG 工具服务删除对应文件。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
