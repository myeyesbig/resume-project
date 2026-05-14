# Day 4：Agent 主链路

## 今天要吃透的主线

用户在聊天框输入一句话后，系统发生了这些事：

1. 前端显示用户消息。
2. 前端请求后端流式聊天接口。
3. 后端保存用户消息。
4. 后端调用 AgentRuntime。
5. AgentRuntime 规划并调用工具。
6. AgentRuntime 流式生成最终回答。
7. 后端保存助手回答。
8. 前端边收边显示。

## 聊天接口

接口在 `backend/app.py`：

```text
POST /api/chat/stream
```

请求体是：

```json
{
  "conversation_id": "conv-xxxx",
  "message": "用户问题"
}
```

返回格式不是普通 JSON，而是 SSE：

```text
event: token
data: {"content":"你好"}
```

SSE 的意思是 Server-Sent Events。它适合后端不断往前端推消息。

## 聊天 SSE 流式链路图

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as frontend/app.py
    participant B as backend/app.py
    participant D as SQLite
    participant A as AgentRuntime
    participant M as 大模型

    U->>F: 在 st.chat_input 输入问题
    F->>B: POST /api/chat/stream stream=True
    B->>D: append_message(role=user)
    B->>D: load_conversation_messages()
    B->>A: agent_runtime.stream()
    A-->>B: meta 事件
    B-->>F: SSE meta
    A->>A: 规划下一步
    A->>A: 调用工具
    A-->>B: tool 事件
    B-->>F: SSE tool
    A->>M: final_prompt 流式生成
    M-->>A: chunk
    A-->>B: token 事件
    B-->>F: SSE token
    F-->>U: 页面逐段显示回答
    B->>D: append_message(role=assistant)
```

## 后端为什么先保存用户消息

`chat_stream()` 里先调用：

```python
append_message(role="user", content=payload.message)
```

原因：

- 即使后面模型失败，用户问过什么也有记录。
- 后续 Agent 可以拿到完整历史。
- 会话更新时间会刷新，列表能按最近活跃排序。

## AgentRuntime 的工具

核心文件：

```text
项目update/resume_agent_platform/services/agent_runtime.py
```

当前有 5 个工具：

| 工具名 | 方法 | 作用 |
| --- | --- | --- |
| `user_context_lookup` | `_user_context_lookup()` | 获取当前用户、角色、默认城市、会话 ID |
| `weather_lookup` | `_weather_lookup()` | 查询模拟天气 |
| `business_report_lookup` | `_business_report_lookup()` | 从 CSV 查用户月度报表 |
| `device_diagnostic_lookup` | `_device_diagnostic_lookup()` | 结合用户问题和月度报表做设备初步诊断 |
| `knowledge_search` | `_knowledge_search()` | 调用 `resume_rag` 知识库 |

## Agent 工具调用图

```mermaid
flowchart TB
    Q["用户问题"] --> Plan["_plan_next_step()"]
    Plan --> Rule["_fallback_plan()<br/>关键词规则"]
    Rule --> NeedTool{"需要工具？"}
    NeedTool -->|报告类| UserTool["user_context_lookup"]
    NeedTool -->|报告类| ReportTool["business_report_lookup"]
    NeedTool -->|诊断类| DiagnosticTool["device_diagnostic_lookup"]
    NeedTool -->|天气类| WeatherTool["weather_lookup"]
    NeedTool -->|默认| RagTool["knowledge_search"]
    UserTool --> Trace["tool_events 工具轨迹"]
    ReportTool --> Trace
    DiagnosticTool --> Trace
    WeatherTool --> Trace
    RagTool --> Trace
    Trace --> FinalPrompt["final_prompt"]
    FinalPrompt --> Model["大模型流式生成"]
    Model --> SSE["token 事件"]
```

## 规划逻辑怎么读

先看 `_fallback_plan()`。

它是规则兜底，不完全依赖模型。规则大概是：

- 如果问题包含“漏扫、回充、滤网、耗材、避障、宠物毛发、拖地、故障”，先查用户上下文，再做设备诊断，最后补充知识库。
- 如果问题包含“报告、记录、分析、月度、数据”，先查用户上下文，再查业务报表，最后补充知识库。
- 如果问题包含“天气、湿度、晴天、雨天、回南天、干燥”，先查用户上下文，再查天气，最后补充知识库。
- 其他问题默认查知识库。
- 如果已经查过知识库，就进入最终回答。

这种设计的好处：

- 稳定，不怕模型乱规划。
- 可解释，工具轨迹能说清楚。
- 演示友好，不会一直循环调工具。

再看 `_plan_next_step()`。

它先调用规则兜底。如果规则说要调工具，就直接调。如果规则说可以收尾，再让模型判断是否还需要额外工具。

## 工具轨迹是什么

每次工具调用都会生成一个事件：

```json
{
  "tool_name": "knowledge_search",
  "arguments": {"query": "怎么维护滤网"},
  "reason": "默认先检索知识库。",
  "observation": "...",
  "created_at": "2026-05-11T..."
}
```

这份轨迹有三个价值：

- 前端展示：用户能看到 Agent 查了什么。
- 调试排查：开发者能知道回答来源。
- 面试讲解：体现项目不是黑盒聊天。

## 流式回答怎么实现

AgentRuntime 的 `stream()` 是一个生成器函数。

它会不断 `yield`：

- `meta`：元信息，例如当前缓存后端。
- `tool`：工具调用轨迹。
- `token`：模型生成的一小段文本。
- `done`：最终完成事件。

FastAPI 用 `StreamingResponse` 把这些事件推给前端。

## 一个真实阅读训练点

现在源码里有一个很适合练习的前后端契约问题：

- 后端 `AgentRuntime.stream()` 发出的 token 数据是：

```python
yield {"event": "token", "data": {"content": text}}
```

- 前端 `render_chat()` 读取的是：

```python
full_answer += payload["token"]
```

也就是说，后端发 `content`，前端取 `token`。字段名不一致会导致流式回答时前端报错。

这不是讲义要现在修的业务代码，而是 Day 7 的练习材料。你要学会看到这种问题：

> 前后端接口契约必须一致。后端返回什么字段，前端就应该读什么字段。

## 助手回答为什么在 finally 里保存

`chat_stream()` 内部有一个 `event_stream()`，它用 `try/finally`。

finally 的作用：

- 不管流式生成正常结束，还是客户端中断，都尽量保存已经生成的助手回答。
- 保存时重新打开一个数据库 session，避免原请求 session 生命周期结束。

这是一种工程意识：

> 流式响应不是普通函数返回，保存最终结果要考虑连接中断和请求生命周期。

## 今天的小任务

回答这 5 个问题：

1. 为什么聊天接口用 SSE，而不是普通 JSON？
2. `meta`、`tool`、`token`、`done` 四种事件分别干什么？
3. AgentRuntime 有哪 5 个工具？
4. 报告类问题会优先调用哪些工具？
5. 前后端 token 字段不一致的问题在哪里？
