from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlmodel import Session, select

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from resume_agent_platform.services.agent_runtime import AgentRuntime
from resume_agent_platform.services.auth import (
    authenticate_user,
    create_access_token,
    register_user,
    resolve_user_from_token,
)
from resume_agent_platform.services.cache import CacheService
from resume_agent_platform.services.rag_tool import RagToolService
from resume_agent_platform.storage.database import (
    Conversation,
    Message,
    User,
    engine,
    get_session,
    init_db,
    utc_now,
)


class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: str = ""
    role: str = "user"
    default_city: str = "上海"


class LoginRequest(BaseModel):
    username: str
    password: str


class CreateConversationRequest(BaseModel):
    title: str = "新会话"


class ChatRequest(BaseModel):
    conversation_id: str
    message: str


app = FastAPI(title="resume-agent-platform", version="0.1.0")
security = HTTPBearer(auto_error=False)
cache_service = CacheService()
rag_tool_service = RagToolService()
agent_runtime = AgentRuntime(cache_service=cache_service, rag_tool_service=rag_tool_service)
init_db()


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
        "default_city": user.default_city,
        "created_at": user.created_at,
    }


def serialize_message(message: Message) -> dict:
    try:
        tool_trace = json.loads(message.tool_trace_json)
    except json.JSONDecodeError:
        tool_trace = []
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "tool_trace": tool_trace,
        "created_at": message.created_at,
    }


def load_conversation_messages(session: Session, conversation_id: str) -> list[dict]:
    cached = cache_service.get_messages(conversation_id)
    if cached is not None:
        return cached
    messages = session.exec(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id)
    ).all()
    payload = [serialize_message(message) for message in messages]
    cache_service.set_messages(conversation_id, payload)
    return payload


def append_message(
    session: Session,
    conversation_id: str,
    role: str,
    content: str,
    tool_trace: list[dict] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        tool_trace_json=json.dumps(tool_trace or [], ensure_ascii=False),
    )
    session.add(message)
    conversation = session.get(Conversation, conversation_id)
    if conversation is not None:
        conversation.updated_at = utc_now()
        session.add(conversation)
    session.commit()
    session.refresh(message)
    cache_service.invalidate_conversation(conversation_id)
    return message


def require_admin(user: User) -> None:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    session: Session = Depends(get_session),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录",
        )
    try:
        return resolve_user_from_token(session, credentials.credentials)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


def get_accessible_conversation(
    conversation_id: str,
    current_user: User,
    session: Session,
) -> Conversation:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    if conversation.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="无权访问该会话")
    return conversation


def encode_sse(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.post("/api/auth/register")
def register(payload: RegisterRequest, session: Session = Depends(get_session)):
    try:
        user = register_user(
            session=session,
            username=payload.username.strip(),
            password=payload.password,
            display_name=payload.display_name.strip(),
            default_city=payload.default_city.strip(),
            requested_role=payload.role.strip().lower(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"user": serialize_user(user)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, session: Session = Depends(get_session)):
    user = authenticate_user(
        session=session,
        username=payload.username.strip(),
        password=payload.password,
    )
    if user is None:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": serialize_user(user),
    }


@app.get("/api/conversations")
def list_conversations(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    conversations = session.exec(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return {"items": [conversation.model_dump() for conversation in conversations]}


@app.post("/api/conversations")
def create_conversation(
    payload: CreateConversationRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    conversation = Conversation(
        id=f"conv-{uuid.uuid4().hex[:12]}",
        user_id=current_user.id,
        title=payload.title or "新会话",
    )
    session.add(conversation)
    session.commit()
    session.refresh(conversation)
    return conversation.model_dump()


@app.get("/api/conversations/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    get_accessible_conversation(conversation_id, current_user, session)
    return {"items": load_conversation_messages(session, conversation_id)}


@app.post("/api/chat/stream")
def chat_stream(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    conversation = get_accessible_conversation(payload.conversation_id, current_user, session)
    append_message(
        session=session,
        conversation_id=conversation.id,
        role="user",
        content=payload.message,
    )
    history_messages = load_conversation_messages(session, conversation.id)
    user_snapshot = serialize_user(current_user)

    def event_stream():
        state_holder: dict = {}
        try:
            for event in agent_runtime.stream(
                user=user_snapshot,
                conversation_id=conversation.id,
                query=payload.message,
                history_messages=history_messages,
                state_holder=state_holder,
            ):
                yield encode_sse(event["event"], event["data"])
        finally:
            answer_text = state_holder.get("answer", "").strip()
            tool_events = state_holder.get("tool_events", [])
            if answer_text:
                with Session(engine) as final_session:
                    append_message(
                        session=final_session,
                        conversation_id=conversation.id,
                        role="assistant",
                        content=answer_text,
                        tool_trace=tool_events,
                    )

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/api/knowledge")
def knowledge_summary(
    current_user: User = Depends(get_current_user),
):
    require_admin(current_user)
    return rag_tool_service.knowledge_summary()


@app.post("/api/knowledge/upload")
def upload_knowledge(
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
):
    require_admin(current_user)
    return rag_tool_service.ingest_uploads(files)


@app.delete("/api/knowledge/{file_id}")
def delete_knowledge(
    file_id: str,
    current_user: User = Depends(get_current_user),
):
    require_admin(current_user)
    return rag_tool_service.delete_file(file_id)
