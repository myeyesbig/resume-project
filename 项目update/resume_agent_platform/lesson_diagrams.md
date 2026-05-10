# resume_agent_platform 每课图片汇总

这个文件把学习路线里的每一课流程图集中放在一起。每张图下面都有一段小白版解释，复习时可以先看图，再看解释，再回到对应代码文件。

## 第 1 课：项目故事图

```mermaid
flowchart LR
    User["用户"] --> FrontDesk["frontend/app.py<br/>前台接待"]
    FrontDesk --> Dispatcher["backend/app.py<br/>总调度室"]
    Dispatcher --> Guard["services/auth.py<br/>门卫"]
    Dispatcher --> Brain["services/agent_runtime.py<br/>客服主管"]
    Dispatcher --> Notebook["storage/database.py<br/>账本"]
    Brain --> Tools["工具<br/>天气/报表/知识库"]
    Tools --> Rag["services/rag_tool.py<br/>知识库桥梁"]
    Rag --> ResumeRag["resume_rag<br/>知识库发动机"]
```

解释：这个项目可以理解成一个智能客服网站。前端负责接待用户，后端负责调度，认证服务负责确认身份，Agent 负责思考，数据库负责保存记录，RAG 负责查资料。

## 第 2 课：总启动与请求流程图

```mermaid
flowchart TD
    Start["启动项目"] --> BackendStart["启动 FastAPI<br/>backend/app.py"]
    Start --> FrontendStart["启动 Streamlit<br/>frontend/app.py"]
    FrontendStart --> Page["用户打开页面"]
    Page --> Request["前端发 HTTP 请求"]
    Request --> BackendStart
    BackendStart --> Services["调用 services 层"]
    Services --> Storage["读写 storage 数据"]
    Services --> Agent["调用 AgentRuntime"]
    Agent --> Response["生成响应"]
    Response --> Page
```

解释：启动时一般先启动后端，再启动前端。用户在前端操作后，前端不会自己处理核心业务，而是把请求发给后端；后端再调用 services 和 storage 完成工作。

## 第 3 课：文件夹职责图

```mermaid
flowchart TD
    Root["resume_agent_platform"]
    Root --> Frontend["frontend<br/>页面层"]
    Root --> Backend["backend<br/>API 入口层"]
    Root --> Services["services<br/>业务能力层"]
    Root --> Storage["storage<br/>数据层"]
    Root --> Scripts["scripts<br/>辅助脚本"]
    Root --> Config["README / requirements / .env.example<br/>说明、依赖、配置"]

    Frontend --> FApp["app.py<br/>登录页/聊天页/管理页"]
    Backend --> BApp["app.py<br/>注册登录/会话/聊天流/知识库接口"]
    Services --> Auth["auth.py<br/>认证"]
    Services --> Cache["cache.py<br/>缓存"]
    Services --> Runtime["agent_runtime.py<br/>Agent 大脑"]
    Services --> RagTool["rag_tool.py<br/>RAG 桥梁"]
    Storage --> DB["database.py<br/>表结构"]
    Storage --> SQLite["agent_platform.db<br/>真实数据库"]
    Storage --> CSV["records.csv<br/>业务报表数据"]
    Storage --> Log["agent_platform.log<br/>日志"]
```

解释：看项目时先按文件夹分工理解。`frontend` 管页面，`backend` 管接口，`services` 管业务逻辑，`storage` 管数据落地，`scripts` 管辅助启动。

## 第 4 课：登录注册链路图

```mermaid
sequenceDiagram
    participant F as frontend/app.py
    participant B as backend/app.py
    participant A as services/auth.py
    participant D as storage/database.py

    F->>B: POST /api/auth/register 或 /api/auth/login
    B->>B: 用 RegisterRequest/LoginRequest 校验数据
    B->>A: 调用 register_user() 或 authenticate_user()
    A->>D: 查询或写入 User 表
    D-->>A: 返回用户记录
    A-->>B: 返回用户对象
    B->>A: 登录成功时 create_access_token()
    A-->>B: 返回 JWT token
    B-->>F: 返回 access_token + user
    F->>F: 保存到 st.session_state
```

解释：注册是把用户安全写进数据库，登录是校验密码后发 token。之后前端每次请求都带着 token，后端通过 token 知道当前用户是谁。

## 第 5 课：聊天流式回答链路图

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as frontend/app.py
    participant B as backend/app.py
    participant DB as storage/database.py
    participant R as services/agent_runtime.py

    U->>F: 输入问题
    F->>B: POST /api/chat/stream
    B->>DB: 保存用户消息
    B->>DB: 读取历史消息
    B->>R: AgentRuntime.stream()
    R-->>B: yield meta/tool/token/done
    B-->>F: SSE 流式返回
    F-->>U: 页面逐段显示回答
    B->>DB: 保存助手最终回答
```

解释：聊天接口不是一次性返回完整答案，而是用 SSE 流式返回。前端边收到 token 边显示，用户会看到类似“逐字生成”的效果。

## 第 6 课：Agent 工具调用图

```mermaid
flowchart TD
    Query["用户问题"] --> Plan["agent_runtime.py<br/>规划下一步"]
    Plan --> NeedReport{"报告/数据类问题?"}
    Plan --> NeedWeather{"天气/湿度类问题?"}
    Plan --> Default{"普通知识问题?"}

    NeedReport --> UserTool["user_context_lookup<br/>查用户画像"]
    NeedReport --> ReportTool["business_report_lookup<br/>查 records.csv"]
    NeedReport --> KnowledgeTool["knowledge_search<br/>补充知识依据"]

    NeedWeather --> UserTool
    NeedWeather --> WeatherTool["weather_lookup<br/>查模拟天气"]
    NeedWeather --> KnowledgeTool

    Default --> KnowledgeTool
    KnowledgeTool --> Final["整合工具观察<br/>生成最终回答"]
    WeatherTool --> Final
    ReportTool --> Final
    UserTool --> Final
```

解释：Agent 不是凭空回答。它会先判断问题类型，再决定调用用户信息、天气、业务报表或知识库工具，最后把工具结果交给模型组织成自然语言回答。

## 第 7 课：RAG 接入图

```mermaid
flowchart LR
    Runtime["agent_runtime.py<br/>knowledge_search"] --> Bridge["services/rag_tool.py<br/>适配层"]
    Bridge --> Service["resume_rag/core/service.py<br/>RAG 核心服务"]
    Service --> Files["上传文件<br/>TXT/PDF"]
    Service --> Chunks["文本切分<br/>chunks"]
    Service --> Vector["向量库检索"]
    Vector --> Answer["基于资料生成回答"]
    Answer --> Runtime
```

解释：`resume_agent_platform` 不直接实现知识库底层能力，而是通过 `rag_tool.py` 接入 `resume_rag`。这样主平台负责产品和 Agent 调度，`resume_rag` 负责文档检索和回答。

## 第 8 课：面试表达结构图

```mermaid
flowchart TD
    Project["项目一句话<br/>Agent 智能客服平台"] --> Architecture["架构<br/>Streamlit + FastAPI + services + storage"]
    Architecture --> Auth["登录认证<br/>JWT + 密码哈希"]
    Architecture --> Chat["聊天链路<br/>SSE 流式输出"]
    Architecture --> Agent["Agent 能力<br/>ReAct 风格工具调用"]
    Architecture --> Rag["知识库能力<br/>接入 resume_rag"]
    Architecture --> Data["数据落地<br/>SQLite + CSV + log"]

    Auth --> Interview["面试表达"]
    Chat --> Interview
    Agent --> Interview
    Rag --> Interview
    Data --> Interview
```

解释：面试时不要按文件名硬背，要按能力讲。先讲项目一句话，再讲架构，再讲认证、聊天流、Agent 工具、RAG 接入和数据落地。

## 复习顺序

1. 先看第 1 课和第 2 课，建立整体画面。
2. 再看第 3 课，知道每个文件夹去哪找。
3. 然后看第 4 课和第 5 课，理解最重要的用户链路。
4. 最后看第 6 到第 8 课，把 Agent、RAG 和面试表达串起来。
