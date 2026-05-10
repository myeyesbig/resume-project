# resume_agent_platform

A resume-ready Agent demo project focused on interview storytelling and live demos.

## Highlights

- `FastAPI + Streamlit` frontend/backend split
- `JWT + SQLModel + SQLite` authentication and persistence
- `Redis / fakeredis` cache abstraction with graceful fallback
- `SSE` streaming chat output
- ReAct-style tool orchestration with trace logs
- Shared knowledge search integration through `resume_rag`

## Structure

- `backend/app.py`
  FastAPI API entry, SSE endpoint, auth endpoints, conversation APIs, knowledge APIs
- `frontend/app.py`
  Streamlit UI for login, chat, and admin knowledge management
- `services/`
  Auth, cache, agent runtime, and RAG bridge services
- `storage/`
  SQLite database and sample business CSV data

## Setup

1. Install dependencies

```powershell
pip install -r resume_agent_platform/requirements.txt
```

2. Create env file

```powershell
copy resume_agent_platform/.env.example resume_agent_platform/.env
```

3. Optional: start Redis

```powershell
powershell -ExecutionPolicy Bypass -File resume_agent_platform/scripts/start_redis.ps1
```

If Redis is unavailable, the service falls back to `fakeredis`.

4. Start FastAPI

```powershell
uvicorn resume_agent_platform.backend.app:app --reload
```

5. Start Streamlit

```powershell
streamlit run resume_agent_platform/frontend/app.py
```

## Environment

- `APP_SECRET_KEY`
- `ACCESS_TOKEN_EXPIRE_MINUTES`
- `ALLOW_ADMIN_SIGNUP`
- `AGENT_CHAT_MODEL`
- `AGENT_API_BASE`
- `REDIS_URL`
- `CACHE_TTL_SECONDS`
- `DASHSCOPE_API_KEY`

`ALLOW_ADMIN_SIGNUP=true` is the default demo-friendly setting. If you switch it to `false`, only the first registered user becomes `admin`.

## APIs

- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/conversations`
- `POST /api/conversations`
- `GET /api/conversations/{conversation_id}/messages`
- `POST /api/chat/stream`
- `GET /api/knowledge`
- `POST /api/knowledge/upload`
- `DELETE /api/knowledge/{file_id}`

## Demo Flow

- Register an `admin` account and upload TXT or PDF knowledge files
- Open the chat page and ask a question about reports, weather, or the uploaded docs
- Show the SSE token stream and tool trace output during the response
