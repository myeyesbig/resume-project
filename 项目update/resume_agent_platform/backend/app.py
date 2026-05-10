"""FastAPI 后端入口：集中提供认证、会话、聊天流和知识库接口。"""

from __future__ import annotations  # 推迟类型注解求值，减少运行期导入负担。

import json  # 负责 JSON 序列化、反序列化和 SSE 数据编码。
import sys  # 用来把工作区根目录加入 Python 导入路径。
import uuid  # 用来生成不易冲突的会话 ID。
from pathlib import Path  # 用面向对象方式处理跨平台路径。

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status  # FastAPI 的路由、依赖、上传和错误工具。
from fastapi.responses import StreamingResponse  # 把生成器包装成流式 HTTP 响应。
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer  # 从请求头解析 Bearer Token。
from pydantic import BaseModel  # 定义前端请求体的数据结构。
from sqlmodel import Session, select  # Session 操作数据库，select 构造查询语句。

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 回到包含 resume_agent_platform 的工作区目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 只有路径不存在时才注入，避免重复添加。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 放到最前面，优先导入本地项目代码。

from resume_agent_platform.services.agent_runtime import AgentRuntime  # Agent 核心运行时，负责工具调用和回答生成。
from resume_agent_platform.services.auth import (  # 认证服务层，集中处理注册、登录和 token。
    authenticate_user,  # 校验用户名和密码是否匹配。
    create_access_token,  # 登录成功后签发 JWT 访问令牌。
    register_user,  # 创建新用户并写入数据库。
    resolve_user_from_token,  # 根据 token 反查当前用户。
)
from resume_agent_platform.services.cache import CacheService  # 缓存服务，用于消息列表和工具轨迹。
from resume_agent_platform.services.rag_tool import RagToolService  # RAG 适配层，连接知识库能力。
from resume_agent_platform.storage.database import (  # 数据库模型和基础工具。
    Conversation,  # 会话表模型。
    Message,  # 消息表模型。
    User,  # 用户表模型。
    engine,  # 数据库引擎，最终落库时会复用。
    get_session,  # FastAPI 依赖注入用的数据库会话生成器。
    init_db,  # 建表入口，启动时确保表存在。
    utc_now,  # 统一生成 UTC 时间字符串。
)


class RegisterRequest(BaseModel):  # 注册接口的请求体模型。
    username: str  # 用户名，用于登录和唯一性校验。
    password: str  # 明文密码，只在请求中出现，入库前会哈希。
    display_name: str = ""  # 页面展示昵称，不填时服务层会回退用户名。
    role: str = "user"  # 请求注册的角色，服务层会再次收敛。
    default_city: str = "上海"  # 天气工具默认使用的城市。


class LoginRequest(BaseModel):  # 登录接口的请求体模型。
    username: str  # 登录用户名。
    password: str  # 登录密码，后端会用它和哈希值校验。


class CreateConversationRequest(BaseModel):  # 创建会话接口的请求体模型。
    title: str = "新会话"  # 会话标题，前端不传时使用默认值。


class ChatRequest(BaseModel):  # 聊天流接口的请求体模型。
    conversation_id: str  # 当前消息要进入的会话 ID。
    message: str  # 用户本轮发送的自然语言问题。


app = FastAPI(title="resume-agent-platform", version="0.1.0")  # 创建后端应用对象并配置文档标题。
security = HTTPBearer(auto_error=False)  # 从 Authorization 头取 token，缺失时交给我们手动报错。
cache_service = CacheService()  # 创建缓存层实例，供接口和 Agent 复用。
rag_tool_service = RagToolService()  # 创建知识库适配层实例，供 Agent 和管理接口复用。
agent_runtime = AgentRuntime(cache_service=cache_service, rag_tool_service=rag_tool_service)  # 组装 Agent 运行时。
init_db()  # 模块加载时先建表，降低首次请求遇到缺表的概率。


def serialize_user(user: User) -> dict:  # 把用户 ORM 对象转换成安全返回给前端的字典。
    return {  # 手动挑字段，避免把 password_hash 泄露给前端。
        "id": user.id,  # 用户主键。
        "username": user.username,  # 登录用户名。
        "role": user.role,  # 用户角色，前端据此判断管理员入口。
        "display_name": user.display_name,  # 展示昵称。
        "default_city": user.default_city,  # 默认城市。
        "created_at": user.created_at,  # 注册时间。
    }


def serialize_message(message: Message) -> dict:  # 把消息 ORM 对象转换成接口输出字典。
    try:  # 工具轨迹理论上是 JSON 字符串，这里尝试解析。
        tool_trace = json.loads(message.tool_trace_json)  # 把数据库字符串转回列表或字典。
    except json.JSONDecodeError:  # 遇到历史脏数据时不要让整个接口失败。
        tool_trace = []  # 解析失败就回退为空工具轨迹。
    return {  # 返回前端需要展示的消息字段。
        "id": message.id,  # 消息主键。
        "conversation_id": message.conversation_id,  # 所属会话 ID。
        "role": message.role,  # 消息角色，通常是 user 或 assistant。
        "content": message.content,  # 消息正文。
        "tool_trace": tool_trace,  # 已解析的工具调用轨迹。
        "created_at": message.created_at,  # 消息创建时间。
    }


def load_conversation_messages(session: Session, conversation_id: str) -> list[dict]:  # 读取会话消息，优先走缓存。
    cached = cache_service.get_messages(conversation_id)  # 先查缓存，避免每次都扫数据库。
    if cached is not None:  # 命中缓存说明消息列表可直接复用。
        return cached  # 直接返回已序列化的消息列表。
    messages = session.exec(  # 缓存未命中时查询数据库。
        select(Message)  # 指定查询 Message 表。
        .where(Message.conversation_id == conversation_id)  # 只取当前会话的消息。
        .order_by(Message.id)  # 按消息 ID 升序，保证聊天顺序。
    ).all()  # 一次性取出所有匹配消息。
    payload = [serialize_message(message) for message in messages]  # 把 ORM 列表转成普通字典列表。
    cache_service.set_messages(conversation_id, payload)  # 写回缓存，下一次读取更快。
    return payload  # 返回最终消息列表。


def append_message(  # 追加一条消息，并同步更新会话时间和缓存。
    session: Session,  # 当前数据库会话。
    conversation_id: str,  # 消息所属会话 ID。
    role: str,  # 消息角色。
    content: str,  # 消息正文。
    tool_trace: list[dict] | None = None,  # 助手消息可附带工具轨迹。
) -> Message:  # 返回刚写入数据库的消息对象。
    message = Message(  # 构造一条新的消息记录。
        conversation_id=conversation_id,  # 绑定会话 ID。
        role=role,  # 保存消息角色。
        content=content,  # 保存消息正文。
        tool_trace_json=json.dumps(tool_trace or [], ensure_ascii=False),  # 工具轨迹以 JSON 字符串入库。
    )
    session.add(message)  # 把消息加入待提交事务。
    conversation = session.get(Conversation, conversation_id)  # 读取所属会话，准备刷新更新时间。
    if conversation is not None:  # 会话存在时才更新，避免空对象报错。
        conversation.updated_at = utc_now()  # 把会话最近活跃时间改成当前 UTC 时间。
        session.add(conversation)  # 把会话更新时间也加入事务。
    session.commit()  # 提交事务，真正写入 SQLite。
    session.refresh(message)  # 刷新对象，拿到数据库生成的 id 等字段。
    cache_service.invalidate_conversation(conversation_id)  # 消息变了，删除旧缓存。
    return message  # 返回持久化后的消息。


def require_admin(user: User) -> None:  # 统一检查管理员权限。
    if user.role != "admin":  # 只有 admin 角色允许继续。
        raise HTTPException(  # 非管理员返回 403 权限错误。
            status_code=status.HTTP_403_FORBIDDEN,  # HTTP 403 表示已登录但权限不足。
            detail="需要管理员权限",  # 返回给前端的中文错误信息。
        )


def get_current_user(  # FastAPI 依赖：从 Bearer Token 解析当前用户。
    credentials: HTTPAuthorizationCredentials | None = Depends(security),  # 自动读取 Authorization 请求头。
    session: Session = Depends(get_session),  # 自动创建本次请求的数据库会话。
) -> User:  # 解析成功后返回用户 ORM 对象。
    if credentials is None:  # 请求头没有 token，说明未登录。
        raise HTTPException(  # 返回 401 认证错误。
            status_code=status.HTTP_401_UNAUTHORIZED,  # HTTP 401 表示需要登录。
            detail="未登录",  # 给前端展示的错误文案。
        )
    try:  # token 可能过期、伪造或格式错误，需要捕获。
        return resolve_user_from_token(session, credentials.credentials)  # 用 token 反查数据库用户。
    except ValueError as exc:  # 服务层把无效 token 统一抛为 ValueError。
        raise HTTPException(  # 转换成标准 HTTP 错误。
            status_code=status.HTTP_401_UNAUTHORIZED,  # token 无效也属于未认证。
            detail=str(exc),  # 保留服务层给出的具体原因。
        ) from exc


def get_accessible_conversation(  # 校验当前用户是否能访问指定会话。
    conversation_id: str,  # 目标会话 ID。
    current_user: User,  # 当前登录用户。
    session: Session,  # 当前数据库会话。
) -> Conversation:  # 权限通过后返回会话对象。
    conversation = session.get(Conversation, conversation_id)  # 按主键读取会话。
    if conversation is None:  # 会话不存在时返回 404。
        raise HTTPException(status_code=404, detail="会话不存在")  # 告诉前端资源不存在。
    if conversation.user_id != current_user.id and current_user.role != "admin":  # 非本人且非管理员不得访问。
        raise HTTPException(status_code=403, detail="无权访问该会话")  # 返回权限不足。
    return conversation  # 返回通过校验的会话对象。


def encode_sse(event_name: str, data: dict) -> str:  # 把事件编码成 SSE 文本。
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"  # SSE 用 event/data 加空行分隔。


@app.on_event("startup")  # FastAPI 启动事件，应用启动时自动执行。
def on_startup() -> None:  # 启动阶段的初始化函数。
    init_db()  # 再次幂等建表，确保通过 Uvicorn 启动也没问题。


@app.post("/api/auth/register")  # 注册接口，接收 POST 请求。
def register(payload: RegisterRequest, session: Session = Depends(get_session)):  # payload 是请求体，session 是数据库会话。
    try:  # 注册可能因为用户名重复而失败。
        user = register_user(  # 把真正注册逻辑交给 auth 服务层。
            session=session,  # 传入数据库会话。
            username=payload.username.strip(),  # 用户名去掉首尾空白。
            password=payload.password,  # 密码原样传入，服务层负责哈希。
            display_name=payload.display_name.strip(),  # 昵称去掉首尾空白。
            default_city=payload.default_city.strip(),  # 默认城市去掉首尾空白。
            requested_role=payload.role.strip().lower(),  # 角色统一转成小写。
        )
    except ValueError as exc:  # 捕获服务层业务错误。
        raise HTTPException(status_code=400, detail=str(exc)) from exc  # 转换成 400 返回前端。
    return {"user": serialize_user(user)}  # 注册成功只返回脱敏用户信息。


@app.post("/api/auth/login")  # 登录接口，接收 POST 请求。
def login(payload: LoginRequest, session: Session = Depends(get_session)):  # 接收用户名密码并拿到数据库会话。
    user = authenticate_user(  # 调用服务层校验用户名和密码。
        session=session,  # 传入数据库会话。
        username=payload.username.strip(),  # 用户名去掉首尾空白。
        password=payload.password,  # 密码原样校验。
    )
    if user is None:  # None 表示用户不存在或密码错误。
        raise HTTPException(status_code=401, detail="用户名或密码错误")  # 返回统一登录失败信息。
    token = create_access_token(user)  # 登录成功后签发 JWT。
    return {  # 返回前端需要保存的登录态。
        "access_token": token,  # Bearer Token 字符串。
        "token_type": "bearer",  # 标明 token 类型。
        "user": serialize_user(user),  # 当前用户快照。
    }


@app.get("/api/conversations")  # 会话列表接口，必须登录。
def list_conversations(  # 列出当前用户拥有的会话。
    current_user: User = Depends(get_current_user),  # 先解析当前登录用户。
    session: Session = Depends(get_session),  # 再注入数据库会话。
):
    conversations = session.exec(  # 查询当前用户的所有会话。
        select(Conversation)  # 选择 Conversation 表。
        .where(Conversation.user_id == current_user.id)  # 只取自己的会话。
        .order_by(Conversation.updated_at.desc())  # 最近更新的排在前面。
    ).all()  # 取出全部结果。
    return {"items": [conversation.model_dump() for conversation in conversations]}  # 转成字典列表返回。


@app.post("/api/conversations")  # 创建会话接口，必须登录。
def create_conversation(  # 创建一个新的聊天窗口。
    payload: CreateConversationRequest,  # 请求体里可带会话标题。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前数据库会话。
):
    conversation = Conversation(  # 构造新的会话记录。
        id=f"conv-{uuid.uuid4().hex[:12]}",  # 用 UUID 片段生成可读且基本唯一的 ID。
        user_id=current_user.id,  # 会话归属当前用户。
        title=payload.title or "新会话",  # 标题为空时回退默认值。
    )
    session.add(conversation)  # 加入待提交事务。
    session.commit()  # 写入数据库。
    session.refresh(conversation)  # 刷新得到最终字段。
    return conversation.model_dump()  # 返回新会话字典。


@app.get("/api/conversations/{conversation_id}/messages")  # 会话消息列表接口。
def get_messages(  # 读取某个会话下的全部消息。
    conversation_id: str,  # 路径参数中的会话 ID。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前数据库会话。
):
    get_accessible_conversation(conversation_id, current_user, session)  # 先确认用户有权访问该会话。
    return {"items": load_conversation_messages(session, conversation_id)}  # 返回消息列表。


@app.post("/api/chat/stream")  # 聊天流接口，返回 SSE。
def chat_stream(  # 接收用户提问并流式返回 Agent 结果。
    payload: ChatRequest,  # 请求体包含会话 ID 和用户消息。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
    session: Session = Depends(get_session),  # 当前请求的数据库会话。
):
    conversation = get_accessible_conversation(payload.conversation_id, current_user, session)  # 校验会话权限。
    append_message(  # 先把用户消息写入数据库。
        session=session,  # 使用当前请求会话。
        conversation_id=conversation.id,  # 写入目标会话。
        role="user",  # 标记为用户消息。
        content=payload.message,  # 保存用户提问文本。
    )
    history_messages = load_conversation_messages(session, conversation.id)  # 读取包含当前问题的历史上下文。
    user_snapshot = serialize_user(current_user)  # 把 ORM 用户转成普通字典，传给 Agent 更安全。

    def event_stream():  # 内部生成器：持续产出 SSE 文本片段。
        state_holder: dict = {}  # 用来接收 Agent 回填的最终答案和工具轨迹。
        try:  # 流式过程可能被客户端中断，但 finally 仍要尝试保存回答。
            for event in agent_runtime.stream(  # 逐个消费 Agent 产生的结构化事件。
                user=user_snapshot,  # 当前用户快照。
                conversation_id=conversation.id,  # 当前会话 ID。
                query=payload.message,  # 用户本轮问题。
                history_messages=history_messages,  # 历史消息列表。
                state_holder=state_holder,  # 状态容器，供 Agent 回填最终结果。
            ):
                yield encode_sse(event["event"], event["data"])  # 把事件转成 SSE 格式发给前端。
        finally:  # 流结束或中断时都会进入这里。
            answer_text = state_holder.get("answer", "").strip()  # 取出最终答案文本。
            tool_events = state_holder.get("tool_events", [])  # 取出工具调用轨迹。
            if answer_text:  # 只有有实际回答时才写助手消息。
                with Session(engine) as final_session:  # 新开数据库会话，避免请求会话生命周期问题。
                    append_message(  # 保存助手最终回答。
                        session=final_session,  # 使用新会话落库。
                        conversation_id=conversation.id,  # 仍写入当前会话。
                        role="assistant",  # 标记为助手消息。
                        content=answer_text,  # 保存最终回答。
                        tool_trace=tool_events,  # 同步保存工具轨迹。
                    )

    return StreamingResponse(event_stream(), media_type="text/event-stream")  # 返回 SSE 流式响应。


@app.get("/api/knowledge")  # 管理员知识库摘要接口。
def knowledge_summary(  # 返回当前知识库文件概览。
    current_user: User = Depends(get_current_user),  # 先解析当前用户。
):
    require_admin(current_user)  # 只有管理员能查看知识库管理信息。
    return rag_tool_service.knowledge_summary()  # 调用 RAG 适配层返回摘要。


@app.post("/api/knowledge/upload")  # 管理员知识库上传接口。
def upload_knowledge(  # 接收并导入多个知识文件。
    files: list[UploadFile] = File(...),  # 从 multipart 表单中读取 files 字段。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
):
    require_admin(current_user)  # 上传前检查管理员权限。
    return rag_tool_service.ingest_uploads(files)  # 交给 RAG 服务切分并入库。


@app.delete("/api/knowledge/{file_id}")  # 管理员知识库删除接口。
def delete_knowledge(  # 删除某个已索引文件。
    file_id: str,  # 路径参数中的文件 ID。
    current_user: User = Depends(get_current_user),  # 当前登录用户。
):
    require_admin(current_user)  # 删除前检查管理员权限。
    return rag_tool_service.delete_file(file_id)  # 调用 RAG 适配层执行删除。
