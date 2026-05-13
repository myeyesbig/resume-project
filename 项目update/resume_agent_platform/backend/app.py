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

from __future__ import annotations  # 延迟解析类型标注，支持 `list[dict] | None` 等现代类型写法。

import json  # 负责消息工具轨迹和 SSE 数据的 JSON 序列化。
import sys  # 用来调整 import 搜索路径，确保从后端目录启动时也能找到项目包。
import uuid  # 生成随机会话 ID，避免不同会话冲突。
from pathlib import Path  # 用 pathlib 计算工作区路径，比手写字符串路径更稳妥。

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status  # FastAPI 核心能力：依赖注入、应用对象、上传文件、HTTP 错误和状态码。
from fastapi.responses import StreamingResponse  # StreamingResponse 用于把生成器内容持续推给前端。
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer  # HTTPBearer 负责解析 Authorization: Bearer xxx 请求头。
from pydantic import BaseModel  # BaseModel 用于定义请求体结构和类型校验。
from sqlmodel import Session, select  # Session 表示数据库会话，select 用于构造 SQLModel 查询。


# 这一段把工作区根目录加入 sys.path，解决直接运行 backend/app.py 时找不到本地包的问题。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 当前文件在 backend 下，parents[2] 回到外层工作区目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 如果工作区根目录还不在 Python 搜索路径里，就插入一次。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 插到最前面，让本地源码包优先被导入。

from resume_agent_platform.services.agent_runtime import AgentRuntime  # 导入 Agent 运行时，负责规划、调工具和生成回答。
from resume_agent_platform.services.auth import (  # 导入认证服务函数。
    authenticate_user,  # 校验用户名和密码。
    create_access_token,  # 根据用户生成 JWT 登录 token。
    register_user,  # 创建新用户。
    resolve_user_from_token,  # 根据 JWT token 找回用户。
)  # 认证函数导入结束。
from resume_agent_platform.services.cache import CacheService  # 导入缓存服务，用于会话消息和工具轨迹缓存。
from resume_agent_platform.services.rag_tool import RagToolService  # 导入 RAG 工具服务，用于知识库检索和管理。
from resume_agent_platform.storage.database import (  # 导入数据库模型和连接工具。
    Conversation,  # 会话表模型。
    Message,  # 消息表模型。
    User,  # 用户表模型。
    engine,  # 数据库 engine，流式接口保存最终回答时会新建 Session 使用。
    get_session,  # FastAPI 依赖：为每个请求提供数据库 session。
    init_db,  # 初始化数据库表。
    utc_now,  # 生成统一 UTC 时间字符串。
)  # 数据库相关对象导入结束。


# 下面这些 Pydantic 模型定义了各接口请求体的字段和默认值。
class RegisterRequest(BaseModel):
    """注册接口请求体。"""

    username: str  # 用户名，后端会去掉首尾空格后入库。
    password: str  # 明文密码，只用于注册时生成密码哈希。
    display_name: str = ""  # 展示名称，可选；为空时认证服务会用 username 兜底。
    role: str = "user"  # 请求角色，默认普通用户；是否允许 admin 还要看认证服务配置。
    default_city: str = "上海"  # 默认城市，天气工具会使用这个字段。


class LoginRequest(BaseModel):
    """登录接口请求体。"""

    username: str  # 登录用户名。
    password: str  # 登录密码，后端会和数据库里的密码哈希做校验。


class CreateConversationRequest(BaseModel):
    """创建会话接口请求体。"""

    title: str = "新会话"  # 新会话标题，前端不传时使用默认中文标题。


class ChatRequest(BaseModel):
    """流式聊天接口请求体。"""

    conversation_id: str  # 当前要聊天的会话 ID。
    message: str  # 用户本轮发送的消息文本。


# 这一段创建全局应用和服务实例；这些对象会在进程内复用。
app = FastAPI(title="resume-agent-platform", version="0.1.0")  # 创建 FastAPI 应用对象，同时设置 OpenAPI 标题和版本。
security = HTTPBearer(auto_error=False)  # 解析 Bearer Token；auto_error=False 表示没带 token 时由我们自定义错误。
cache_service = CacheService()  # 初始化缓存服务，优先连 Redis，失败时用 fakeredis。
rag_tool_service = RagToolService()  # 初始化 RAG 工具服务，内部会拿到底层 RAG 服务单例。
agent_runtime = AgentRuntime(cache_service=cache_service, rag_tool_service=rag_tool_service)  # 把缓存和 RAG 工具注入 Agent 运行时。
init_db()  # 应用导入时先确保数据库表存在，方便本地直接启动。


def serialize_user(user: User) -> dict:  # 把数据库 User 模型转成接口可返回的字典。
    """返回前端需要的用户字段，不暴露 password_hash。"""

    return {  # 手动挑选字段，避免把密码哈希等敏感信息返回给前端。
        "id": user.id,  # 用户 ID。
        "username": user.username,  # 用户名。
        "role": user.role,  # 用户角色。
        "display_name": user.display_name,  # 展示名称。
        "default_city": user.default_city,  # 默认城市。
        "created_at": user.created_at,  # 注册时间。
    }  # 用户序列化结果结束。


def serialize_message(message: Message) -> dict:  # 把数据库 Message 模型转成接口可返回的字典。
    """把消息里的 tool_trace_json 解析成真正的列表。比如数据库里存的是字符串："[{\"tool\":\"rag_search\",\"status\":\"ok\"}]"，前端更希望拿到真正的列表，
    [
    {"tool": "rag_search", "status": "ok"}
    ]"""

    try:  # tool_trace_json 正常情况下是 JSON 字符串。
        tool_trace = json.loads(message.tool_trace_json)  # 把工具轨迹字符串还原成 Python 列表。
    except json.JSONDecodeError:  # 如果历史数据损坏或不是合法 JSON，就不要让接口崩溃。
        tool_trace = []  # 使用空列表作为兜底工具轨迹。
    return {  # 返回前端展示消息所需的字段。
        "id": message.id,  # 消息 ID。
        "conversation_id": message.conversation_id,  # 所属会话 ID。
        "role": message.role,  # 消息角色，通常是 user 或 assistant。
        "content": message.content,  # 消息正文。
        "tool_trace": tool_trace,  # 已解析的工具调用轨迹。
        "created_at": message.created_at,  # 消息创建时间。
    }  # 消息序列化结果结束。


# 读取消息时先查缓存；缓存没有命中时再查数据库，并把结果写回缓存。
def load_conversation_messages(session: Session, conversation_id: str) -> list[dict]:  # 读取一个会话的所有消息。
    """加载会话消息列表，并使用缓存减少数据库查询。"""

    cached = cache_service.get_messages(conversation_id)  # 尝试从 Redis/fakeredis 读取消息列表。
    if cached is not None:  # 如果缓存命中，就不再访问数据库。
        return cached  # 直接返回缓存数据。
    messages = session.exec(  # 缓存未命中时查询数据库。
        select(Message)  # 构造查询：目标表是 Message。
        .where(Message.conversation_id == conversation_id)  # 只查当前会话的消息。
        .order_by(Message.id)  # 按消息 ID 升序，保证前端展示顺序正确。
    ).all()  # 执行查询并取出全部结果。
    payload = [serialize_message(message) for message in messages]  # 列表推导式：把每条 Message 模型转成字典。
    cache_service.set_messages(conversation_id, payload)  # 写入缓存，下次读取同一会话会更快。
    return payload  # 返回消息列表。


# 追加消息时必须同时更新会话更新时间，并清理旧缓存，保证列表页和聊天记录都是新数据。
def append_message(
    session: Session,  # 当前数据库会话。
    conversation_id: str,  # 要追加消息的会话 ID。
    role: str,  # 消息角色，通常是 user 或 assistant。
    content: str,  # 消息正文。
    tool_trace: list[dict] | None = None,  # 助手消息可带工具轨迹；用户消息通常为空。
) -> Message:  # 返回写入数据库后的消息对象。
    """向指定会话追加一条消息，并刷新缓存。"""

    message = Message(  # 创建消息模型对象，还没有提交到数据库。
        conversation_id=conversation_id,  # 绑定所属会话。
        role=role,  # 保存消息角色。
        content=content,  # 保存消息正文。
        tool_trace_json=json.dumps(tool_trace or [], ensure_ascii=False),  # 把工具轨迹转成 JSON 字符串；None 时保存空数组。
    )  # 消息对象构造结束。
    session.add(message)  # 把新消息加入当前数据库事务。
    conversation = session.get(Conversation, conversation_id)  # 按主键读取对应会话，用于更新时间。
    if conversation is not None:  # 正常情况下会话存在；这里做空判断避免异常。
        conversation.updated_at = utc_now()  # 更新会话最近活跃时间，列表页排序依赖它。
        session.add(conversation)  # 把更新后的会话对象也加入事务。
    session.commit()  # 提交事务，消息和会话更新时间一起写入数据库。
    session.refresh(message)  # 刷新消息对象，拿到数据库生成的 ID 和默认字段。
    cache_service.invalidate_conversation(conversation_id)  # 删除旧消息缓存，避免下一次读取到旧列表。
    return message  # 返回已写入的消息对象。


def require_admin(user: User) -> None:  # 检查当前用户是否是管理员。
    """管理员接口的权限守卫。"""

    if user.role != "admin":  # 只有 role 为 admin 的用户可以继续访问。
        raise HTTPException(  # 不满足权限时抛出 FastAPI HTTP 异常。
            status_code=status.HTTP_403_FORBIDDEN,  # 403 表示已登录但没有权限。
            detail="需要管理员权限",  # 返回给前端的错误信息。
        )  # HTTPException 构造结束。


# FastAPI 会先执行 Depends(security) 和 Depends(get_session)，再把结果传入这个函数。
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),  # 从 Authorization 请求头解析出来的 Bearer 凭证。
    session: Session = Depends(get_session),  # 当前请求的数据库 session。
) -> User:  # 返回当前登录用户。
    """根据 Bearer Token 解析当前登录用户。"""

    if credentials is None:  # 没带 Authorization 头时，security 会返回 None。
        raise HTTPException(  # 抛出未登录错误。
            status_code=status.HTTP_401_UNAUTHORIZED,  # 401 表示需要认证。
            detail="未登录",  # 返回给前端的错误信息。
        )  # HTTPException 构造结束。
    try:  # token 可能无效、过期或对应用户不存在。
        return resolve_user_from_token(session, credentials.credentials)  # 从 Bearer token 解析并读取用户对象。
    except ValueError as exc:  # auth 服务会用 ValueError 表示认证失败原因。
        raise HTTPException(  # 转成 HTTP 401 响应。
            status_code=status.HTTP_401_UNAUTHORIZED,  # 认证失败状态码。
            detail=str(exc),  # 把业务错误信息返回给前端。
        ) from exc  # 保留原始异常链，方便日志排查。


def get_accessible_conversation(
    conversation_id: str,  # 待访问的会话 ID。
    current_user: User,  # 当前登录用户。
    session: Session,  # 当前数据库会话。
) -> Conversation:  # 返回已通过权限校验的会话对象。
    """读取会话并校验当前用户是否有权访问。"""

    conversation = session.get(Conversation, conversation_id)  # 按主键读取会话。
    if conversation is None:  # 会话不存在时返回 404。
        raise HTTPException(status_code=404, detail="会话不存在")  # 404 表示资源不存在。
    if conversation.user_id != current_user.id and current_user.role != "admin":  # 非本人会话且不是管理员时禁止访问。
        raise HTTPException(status_code=403, detail="无权访问该会话")  # 403 表示没有权限。
    return conversation  # 权限通过，返回会话对象。


def encode_sse(event_name: str, data: dict) -> str:  # 把事件名和数据编码成 SSE 文本格式。
    """把事件字典转换成 Server-Sent Events 协议文本。"""

    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"  # SSE 每个事件由 event/data 行组成，空行表示一个事件结束。


@app.on_event("startup")  # FastAPI 启动事件，在应用启动时执行一次。app.on_event("startup")是固定写法，表示注册一个在应用启动时执行的函数。
def on_startup() -> None:  # 启动回调函数。
    """应用启动时确保数据库表已创建。"""

    init_db()  # 再次执行建表逻辑，保证通过 ASGI 服务启动时数据库也准备好。


@app.post("/api/auth/register")  # 注册 POST 路由，接收 JSON 请求体。后段定义什么路径，前端就定义什么路径
def register(payload: RegisterRequest, session: Session = Depends(get_session)):  # payload 由 Pydantic 校验，session 由依赖注入提供。
    """注册新用户。因为FastAPI 会根据 RegisterRequest 这个模型，把 JSON 转成 Python 对象，所以可以取payload.username"""

    try:  # 注册可能因为用户名重复等业务错误失败。
        user = register_user(  # 调用认证服务创建用户。
            session=session,  # 传入数据库 session。
            username=payload.username.strip(),  # 去掉用户名首尾空格，避免同名变体。
            password=payload.password,  # 传入明文密码，由 auth 服务负责哈希。
            display_name=payload.display_name.strip(),  # 去掉展示名首尾空格。
            default_city=payload.default_city.strip(),  # 去掉城市首尾空格。
            requested_role=payload.role.strip().lower(),  # 角色转小写，减少输入大小写差异。
        )  # 注册服务调用结束。
    except ValueError as exc:  # auth 服务用 ValueError 表示可预期业务错误。
        raise HTTPException(status_code=400, detail=str(exc)) from exc  # 转成 400 Bad Request 返回给前端。
    return {"user": serialize_user(user)}  # 注册成功后返回用户信息，不返回 token，前端仍需登录。


@app.post("/api/auth/login")  # 登录 POST 路由。
def login(payload: LoginRequest, session: Session = Depends(get_session)):  # 接收登录请求体和数据库 session。
    """校验用户名密码，并返回 Bearer Token。"""

    user = authenticate_user(  # 调用认证服务校验用户名和密码。
        session=session,  # 传入数据库 session。
        username=payload.username.strip(),  # 去掉用户名首尾空格。
        password=payload.password,  # 传入用户输入的明文密码。
    )  # 登录校验调用结束。
    if user is None:  # None 表示用户名不存在或密码错误。
        raise HTTPException(status_code=401, detail="用户名或密码错误")  # 返回统一错误，避免泄露用户名是否存在。
    token = create_access_token(user)  # 生成 JWT 登录 token。
    return {  # 返回前端登录态需要的数据。
        "access_token": token,  # Bearer Token 字符串。
        "token_type": "bearer",  # token 类型，前端会按 Bearer 放进 Authorization 头。
        "user": serialize_user(user),  # 当前用户信息。
    }  # 登录响应结束。


@app.get("/api/conversations")  # 获取当前用户会话列表。
def list_conversations(
    current_user: User = Depends(get_current_user),  # 先解析当前用户，未登录会直接 401。
    session: Session = Depends(get_session),  # 注入数据库 session。
):  # 路由函数参数定义结束。
    """列出当前用户自己的会话。"""

    conversations = session.exec(  # 执行会话查询。
        select(Conversation)  # 查询 Conversation 表。
        .where(Conversation.user_id == current_user.id)  # 只查当前用户自己的会话。
        .order_by(Conversation.updated_at.desc())  # 按最近更新时间倒序，最新会话排前面。
    ).all()  # 执行查询并取全部结果。
    return {"items": [conversation.model_dump() for conversation in conversations]}  # model_dump 把 SQLModel 对象转成字典列表。


@app.post("/api/conversations")  # 创建新会话。
def create_conversation(
    payload: CreateConversationRequest,  # 请求体里可带标题。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前数据库 session。
):  # 路由函数参数定义结束。
    """为当前用户创建一个新会话。"""

    conversation = Conversation(  # 构造会话模型对象。
        id=f"conv-{uuid.uuid4().hex[:12]}",  # 使用 UUID 前 12 位生成短随机 ID，并加 conv 前缀。
        user_id=current_user.id,  # 会话归属当前用户。
        title=payload.title or "新会话",  # 标题为空时使用默认标题。
    )  # 会话对象构造结束。
    session.add(conversation)  # 加入数据库事务。
    session.commit()  # 提交事务，写入数据库。
    session.refresh(conversation)  # 刷新对象，确保默认字段完整。
    return conversation.model_dump()  # 返回字典给前端。


@app.get("/api/conversations/{conversation_id}/messages")  # 获取指定会话消息列表。
def get_messages(
    conversation_id: str,  # 路径参数，来自 URL 中的 {conversation_id}。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前数据库 session。
):  # 路由函数参数定义结束。
    """读取一个会话的历史消息。"""

    get_accessible_conversation(conversation_id, current_user, session)  # 先确认会话存在且当前用户可访问。
    return {"items": load_conversation_messages(session, conversation_id)}  # 返回缓存或数据库中的消息列表。


@app.post("/api/chat/stream")  # 流式聊天接口，前端用 stream=True 接收 SSE。
def chat_stream(
    payload: ChatRequest,  # 聊天请求体，包含会话 ID 和用户消息。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前请求数据库 session。
):  # 路由函数参数定义结束。
    """保存用户消息，并把 Agent 回答以 SSE 形式流式返回。"""

    conversation = get_accessible_conversation(payload.conversation_id, current_user, session)  # 校验会话权限，并拿到会话对象。
    append_message(  # 先把用户本轮消息写入数据库。
        session=session,  # 使用当前请求 session。
        conversation_id=conversation.id,  # 写入当前会话。
        role="user",  # 角色是用户。
        content=payload.message,  # 消息正文是用户输入。
    )  # 用户消息追加结束。
    history_messages = load_conversation_messages(session, conversation.id)  # 读取包含刚刚用户消息在内的历史消息。
    user_snapshot = serialize_user(current_user)  # 把当前用户转成普通字典，避免流式生成过程中绑定数据库对象。

    def event_stream():  # 内部生成器函数，StreamingResponse 会不断消费它的 yield。
        """把 AgentRuntime 事件转换成 SSE 文本，并在结束后保存助手回答。"""

        state_holder: dict = {}  # 可变字典，用来从 Agent 生成器里拿到最终 answer 和 tool_events。
        try:  # try/finally 确保即使客户端断开，也尽量保存已经生成的回答。
            for event in agent_runtime.stream(  # 逐个消费 AgentRuntime 产出的事件。
                user=user_snapshot,  # 当前用户快照。
                conversation_id=conversation.id,  # 当前会话 ID。
                query=payload.message,  # 用户问题。
                history_messages=history_messages,  # 历史消息上下文。
                state_holder=state_holder,  # 用于回传最终状态。
            ):  # Agent 事件流调用结束。
                yield encode_sse(event["event"], event["data"])  # 把事件名和数据编码成 SSE 文本后推给前端。
        finally:  # 生成器结束、报错或客户端断开时都会进入 finally。
            answer_text = state_holder.get("answer", "").strip()  # 读取累计助手回答，并去掉首尾空白。
            tool_events = state_holder.get("tool_events", [])  # 读取工具调用轨迹，默认空列表。
            if answer_text:  # 只有真的生成了回答才写入数据库。
                with Session(engine) as final_session:  # 新建独立 session，因为原请求 session 可能已经结束或不适合在流结束后继续用。
                    append_message(  # 保存助手最终回答。
                        session=final_session,  # 使用独立数据库 session。
                        conversation_id=conversation.id,  # 写入同一个会话。
                        role="assistant",  # 角色是助手。
                        content=answer_text,  # 保存完整助手回答。
                        tool_trace=tool_events,  # 保存本轮工具轨迹。
                    )  # 助手消息追加结束。

    return StreamingResponse(event_stream(), media_type="text/event-stream")  # 返回流式响应；media_type 告诉浏览器这是 SSE 文本流。


@app.get("/api/knowledge")  # 管理员获取知识库摘要。
def knowledge_summary(
    current_user: User = Depends(get_current_user),  # 当前登录用户。
):  # 路由函数参数定义结束。
    """返回知识库文件列表和统计信息。"""

    require_admin(current_user)  # 只有管理员可以查看知识库管理信息。
    return rag_tool_service.knowledge_summary()  # 调用 RAG 工具服务返回摘要。


@app.post("/api/knowledge/upload")  # 管理员上传知识库文件。
def upload_knowledge(
    files: list[UploadFile] = File(...),  # File(...) 表示这是 multipart/form-data 文件字段，且必填。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
):  # 路由函数参数定义结束。
    """上传 TXT/PDF 文件并导入知识库。"""

    require_admin(current_user)  # 校验管理员权限。
    return rag_tool_service.ingest_uploads(files)  # 把上传文件交给 RAG 服务处理。


@app.delete("/api/knowledge/{file_id}")  # 管理员按 file_id 删除知识库文件。
def delete_knowledge(
    file_id: str,  # 路径参数，表示要删除的文件 ID。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
):  # 路由函数参数定义结束。
    """从知识库删除指定文件。"""

    require_admin(current_user)  # 校验管理员权限。
    return rag_tool_service.delete_file(file_id)  # 调用 RAG 工具服务删除对应文件。
