# resume_agent_platform 变量图谱

生成时间：2026-05-15T05:41:02

## 首页摘要

- 项目根目录：`/Users/luboru/Documents/项目update/项目update/resume_agent_platform`
- 扫描目录：`backend, frontend, services, storage`
- 全量变量/字段/符号：587
- 核心变量命中：114
- 模型上下文相关：248
- 敏感变量：45

## 阅读说明

正文优先解释跨模块、模型上下文、接口字段、持久化字段和前端状态变量；附录保留 AST 扫描得到的全量索引。
敏感变量的示例统一脱敏。`confidence` 表示说明来源的可靠程度：核心规则和明确字段为 high，命名启发为 medium/low。

## Agent 变量生命周期

```mermaid
flowchart LR
  N1["前端输入<br/>message 写入 ChatRequest，conversation_id 标识当前会话。"]
  N2["后端准备<br/>user、history_messages、state_holder 交给 AgentRuntime.stream。"]
  N1 --> N2
  N3["规划<br/>query、history_text、scratchpad 形成 planner_prompt，返回 plan。"]
  N2 --> N3
  N4["工具执行<br/>plan 拆出 tool_name 和 arguments，经 _dispatch_tool 产生 observation_payload。"]
  N3 --> N4
  N5["轨迹沉淀<br/>observation_text 进入 tool_events，同时通过 SSE 发给前端。"]
  N4 --> N5
  N6["最终回答<br/>final_prompt 汇总 tool_events，模型 chunk 持续累加到 state_holder['answer']。"]
  N5 --> N6
  N7["持久化<br/>answer 与 tool_events 变成 Message.content 和 tool_trace_json。"]
  N6 --> N7
```

## 核心变量卡片

### Agent 主链路

从用户输入到工具计划，再到工具事件沉淀的主变量。

#### `query`

- 位置：`services/agent_runtime.py:282`
- 类别：parameter
- 类型/形状：`str`
- 含义：用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。
- 作用：驱动工具选择、知识库检索和最终回答生成。
- 字段结构：普通字符串。它通常来自前端聊天输入，后端以 ChatRequest.message 接收，再作为 AgentRuntime.stream(query=...) 的参数传入。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
query = "上海今天比较潮，扫地机器人拖地后需要注意什么？"
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 前端输入 | `prompt = "..."` | 用户在 Streamlit 聊天输入框提交文本。 |
| 请求体 | `{"conversation_id": "conv-123", "message": query}` | 前端把它放入 /api/chat/stream 的 message 字段。 |
| 后端路由 | `payload.message` | FastAPI/Pydantic 校验后转成 ChatRequest.message。 |
| Agent 入参 | `stream(..., query=payload.message, ...)` | query 成为规划和最终回答的核心输入。 |
| 模型上下文 | `用户问题：\n{query}` | query 被写进 planner_prompt 和 final_prompt。 |

#### `plan`

- 位置：`services/agent_runtime.py:617`
- 类别：local variable
- 类型/形状：`self._plan_next_step(...)`
- 含义：Agent 下一步动作计划，通常是调用工具或进入最终回答。
- 作用：连接规划阶段和执行阶段，决定 tool_name、arguments 与 reason。
- 字段结构：字典。核心字段是 type；当 type=tool 时包含 tool_name、arguments、reason；当 type=final 时包含 answer。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
plan = {
    "type": "tool",
    "tool_name": "weather_lookup",
    "arguments": {"city": "上海"},
    "reason": "天气相关问题需要先拿城市天气信息。",
}
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 规则规划 | `heuristic_plan = self._fallback_plan(...)` | 优先由确定性规则生成，避免模型不稳定导致工具链路断掉。 |
| 模型规划 | `parsed = safe_json_load(content, {})` | 规则认为可收尾时，模型可返回 JSON 计划。 |
| 执行判断 | `if plan.get("type") == "final": break` | type 决定继续调工具还是进入最终回答。 |
| 工具拆解 | `tool_name = str(plan.get("tool_name", "")).strip()` | tool plan 被拆成 tool_name、arguments、reason。 |
| 事件沉淀 | `tool_events.append(event)` | plan 的工具名和参数进入工具事件。 |

#### `tool_name`

- 位置：`services/agent_runtime.py:329`
- 类别：parameter
- 类型/形状：`str`
- 含义：工具名称字符串，表示 Agent 本轮计划调用哪个工具。
- 作用：作为工具分发键，把规划结果路由到真实 Python 方法。
- 字段结构：字符串。它不是函数本身，而是 _dispatch_tool() 用来选择真实 Python 工具方法的路由键。
- 风险备注：工具链路变量要保持名称、参数、观察结果一致，否则前端轨迹和模型上下文会错位。

完整示例：

```python
plan = {
    "type": "tool",
    "tool_name": "weather_lookup",
    "arguments": {"city": "上海"},
}

tool_name = str(plan.get("tool_name", "")).strip()
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 计划里 | `plan["tool_name"] = "weather_lookup"` | 由规则或模型规划生成。 |
| 运行时变量 | `tool_name = "weather_lookup"` | stream() 从 plan 中取出并清理空白。 |
| 工具分发 | `if tool_name == "weather_lookup": ...` | _dispatch_tool() 根据它调用真实函数。 |
| 观察压缩 | `_tool_observation_to_text(tool_name, payload)` | 不同工具名会触发不同压缩规则，例如 knowledge_search 单独摘要 sources。 |
| 事件字段 | `event["tool_name"] = tool_name` | 工具名被保存在 tool_events 中，供前端展示和后续规划去重。 |

#### `arguments`

- 位置：`services/agent_runtime.py:368`
- 类别：parameter
- 类型/形状：`dict[str, Any]`
- 含义：工具调用参数字典，例如城市、月份、查询文本。
- 作用：承载工具执行所需输入，但敏感上下文由后端补齐。
- 字段结构：字典。不同工具的参数不同；后端仍会用登录态补齐 user_id 等敏感上下文，避免前端伪造。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
arguments = {
    "query": "扫地机器人总是回充失败，帮我诊断一下",
    "month": "2026-05",
}
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 计划字段 | `plan["arguments"]` | 由规则或模型给出工具所需参数。 |
| 兜底清洗 | `arguments = plan.get('arguments', {}) or {}` | 缺失或 None 时回退为空字典。 |
| 分发读取 | `arguments.get("query", "")` | _dispatch_tool() 按工具类型读取需要的字段。 |
| 安全补齐 | `user_id=user["id"]` | 用户 ID 等敏感上下文来自后端 user，不从 arguments 信任前端。 |
| 事件记录 | `event["arguments"] = arguments` | 实际调用参数进入 tool_events，便于排查。 |

#### `tool_events`

- 位置：`services/agent_runtime.py:417`
- 类别：parameter
- 类型/形状：`list[dict[str, Any]]`
- 含义：本轮 Agent 的工具调用轨迹列表。
- 作用：串联规划、工具执行、前端展示、缓存和最终回答。
- 字段结构：列表，元素是工具事件字典。每个事件至少包含 tool_name、arguments、reason、observation、created_at。observation 是字符串，通常是工具 payload 的 JSON 文本。
- 风险备注：工具链路变量要保持名称、参数、观察结果一致，否则前端轨迹和模型上下文会错位。

完整示例：

```python
tool_events = [
    {
        "tool_name": "user_context_lookup",
        "arguments": {},
        "reason": "设备诊断前先确定当前用户和会话上下文。",
        "observation": "{\"user_id\": 1, \"username\": \"demo\", \"default_city\": \"上海\", ...}",
        "created_at": "2026-05-15T02:07:38Z",
    },
    {
        "tool_name": "weather_lookup",
        "arguments": {"city": "上海"},
        "reason": "先拿城市天气信息。",
        "observation": "{\"city\": \"上海\", \"天气\": \"多云\", \"湿度\": \"70%\", ...}",
        "created_at": "2026-05-15T02:07:40Z",
    },
]
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 初始化 | `tool_events = []` | stream() 一开始创建空列表，并写进 state_holder['tool_events']。 |
| 第一次工具后 | `[{"tool_name": "user_context_lookup", ...}]` | 用户上下文工具执行后 append 第一条事件。 |
| 第二次工具后 | `[{"tool_name": "user_context_lookup", ...}, {"tool_name": "weather_lookup", ...}]` | 天气、诊断、报表或知识库工具继续追加事件。 |
| 规划 scratchpad | `工具=weather_lookup \| 参数={"city": "上海"} \| 观察={...}` | _plan_next_step() 把列表压缩成多行文本，给规划模型判断下一步。 |
| 最终 prompt | `json.dumps(tool_events, ensure_ascii=False, indent=2)` | 完整工具轨迹作为 JSON 片段进入 final_prompt。 |
| SSE 前端 | `yield {"event": "tool", "data": event}` | 每条工具事件实时推给前端，前端 append 到自己的 tool_events。 |
| 缓存/持久化 | `set_tool_trace(conversation_id, tool_events)` | 流结束后写缓存；接口 finally 把它作为 tool_trace 保存。 |
| 数据库字段 | `tool_trace_json=json.dumps(tool_trace or [])` | Message 表中保存为 JSON 字符串。 |
| 历史还原 | `message["tool_trace"] = json.loads(tool_trace_json)` | 读取历史消息时重新变回列表，前端以 JSON 代码块展示。 |

### 模型上下文变化

这些变量会把工具观察、历史和最终要求改写成模型可读上下文。

#### `scratchpad`

- 位置：`services/agent_runtime.py:531`
- 类别：local variable
- 类型/形状：`BoolOp`
- 含义：已有工具观察压缩成的中间记录。
- 作用：让规划模型知道已经调用过哪些工具、参数和结果。
- 字段结构：字符串。它由 tool_events 列表压平成多行文本，是 ReAct 中间观察记录。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
scratchpad = """
工具=user_context_lookup | 参数={} | 观察={"user_id": 1, ...}
工具=weather_lookup | 参数={"city": "上海"} | 观察={"city": "上海", ...}
"""
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 来源 | `for event in tool_events` | 遍历已执行工具事件。 |
| 压平成文本 | `工具=... \| 参数=... \| 观察=...` | 每条事件变成一行，方便模型读。 |
| 空值兜底 | `"暂无工具观察。"` | 没有工具事件时给规划模型明确占位。 |
| 进入 planner | `已有观察：\n{scratchpad}` | 作为 planner_prompt 的一部分影响下一步计划。 |

#### `planner_prompt`

- 位置：`services/agent_runtime.py:535`
- 类别：local variable
- 类型/形状：`f-string`
- 含义：规划阶段发给模型的 ReAct 风格提示词。
- 作用：要求模型只返回下一步 JSON 计划。
- 字段结构：长字符串。包含工具清单、返回 JSON 格式要求、当前用户、历史对话、用户问题和 scratchpad。
- 风险备注：进入模型上下文前要控制长度，避免泄露敏感内容。

完整示例：

```python
planner_prompt = f"""
你是一个 ReAct 风格的客服 Agent。每一轮只能返回一个 JSON...

当前用户：
{json.dumps(user, ensure_ascii=False)}

用户问题：
{query}

已有观察：
{scratchpad}
"""
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 规则先行 | `heuristic_plan = _fallback_plan(...)` | 只有规则认为可收尾时才询问模型。 |
| 组装 prompt | `planner_prompt = f'''...'''` | 把用户、历史、问题和工具观察放入规划提示词。 |
| 模型调用 | `response = self.chat_model.invoke(planner_prompt)` | 模型应返回 tool/final JSON。 |
| 解析计划 | `parsed = safe_json_load(content, {})` | 把模型文本转回 plan 字典。 |

#### `observation_text`

- 位置：`services/agent_runtime.py:635`
- 类别：local variable
- 类型/形状：`self._tool_observation_to_text(...)`
- 含义：工具结果压缩后的文本表示。
- 作用：控制工具观察进入 prompt 的长度和可读性。
- 字段结构：字符串。它是 observation_payload 的模型可读压缩版；普通工具完整转 JSON，knowledge_search 只保留 answer/sources 摘要。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
observation_payload = {
    "city": "上海",
    "天气": "多云",
    "温度": "22℃",
    "湿度": "70%",
    "建议": "注意拖地后及时回充和通风",
}

observation_text = json.dumps(observation_payload, ensure_ascii=False)
event["observation"] = observation_text[:1000]
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 工具返回 | `observation_payload = {...}` | 真实工具返回结构化 dict。 |
| 压缩转换 | `json.dumps(payload, ensure_ascii=False)` | 转换成中文可读 JSON 字符串。 |
| 事件截断 | `event["observation"] = observation_text[:1000]` | 避免前端和 prompt 被超长工具结果撑爆。 |
| 规划上下文 | `scratchpad 中的 观察=...` | 下一轮规划模型看到的是 observation 字符串摘要。 |
| 最终上下文 | `tool_events JSON 中的 observation 字段` | 最终回答模型根据它组织自然语言答复。 |

#### `final_prompt`

- 位置：`services/agent_runtime.py:658`
- 类别：local variable
- 类型/形状：`f-string`
- 含义：最终回答阶段发给聊天模型的完整提示词。
- 作用：汇总当前用户、历史对话、用户问题和工具观察，约束最终答复格式。
- 字段结构：长字符串。它是最终回答模型的完整输入，包含当前用户、历史对话、用户问题、tool_events JSON 和回答要求。
- 风险备注：进入模型上下文前要控制长度，避免泄露敏感内容。

完整示例：

```python
final_prompt = f"""
当前用户：
{json.dumps(user, ensure_ascii=False)}

历史对话：
{history_text or "暂无历史"}

用户问题：
{query}

工具观察：
{json.dumps(tool_events, ensure_ascii=False, indent=2)}
"""
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 工具循环结束 | `tool_events 已经包含所有观察` | 最多 4 轮工具调用后进入最终回答阶段。 |
| JSON 化观察 | `json.dumps(tool_events, indent=2)` | 工具列表不再是 Python 对象，而是 prompt 里的 JSON 文本。 |
| 模型流式输出 | `for chunk in self.chat_model.stream(final_prompt)` | 模型按 chunk 逐段生成回答。 |
| 状态累加 | `state_holder['answer'] += text` | 最终答复逐段进入后端状态容器。 |
| 前端 token | `yield {"event": "token", "data": {"content": text}}` | 前端实时看到 Markdown 回答增长。 |

#### `chunk`

- 位置：`services/agent_runtime.py:108`
- 类别：parameter
- 类型/形状：`Any`
- 含义：模型流式输出的一段内容。
- 作用：把完整回答拆成可实时推送的 token 事件。
- 字段结构：模型流式接口返回的片段对象或字符串。chunk_to_text() 会把它统一转换成普通文本。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
for chunk in self.chat_model.stream(final_prompt):
    text = chunk_to_text(chunk)
    state_holder["answer"] += text
    yield {"event": "token", "data": {"content": text}}
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 模型输出 | `chunk = AIMessageChunk(content='...')` | LangChain 可能返回带 content 的对象。 |
| 文本归一 | `text = chunk_to_text(chunk)` | 统一转成字符串。 |
| 后端累加 | `state_holder['answer'] += text` | 保存完整助手回答。 |
| 前端显示 | `token event` | 以 SSE token 事件推给 Streamlit。 |

### 前后端与持久化

这些变量把一次流式回答串到前端、缓存和数据库里。

#### `conversation_id`

- 位置：`services/agent_runtime.py:162`
- 类别：parameter
- 类型/形状：`str`
- 含义：会话唯一标识。
- 作用：把消息、缓存、工具轨迹和 RAG 会话上下文串起来。
- 字段结构：字符串。通常类似 conv-xxx，用于关联会话、消息、缓存 key 和 RAG session。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
conversation_id = "conv-019e2123"

cache_key = f"conversation:{conversation_id}:tool_trace"
rag_session_id = f"agent-{conversation_id}"
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 会话创建 | `conversation.id = "conv-..."` | POST /api/conversations 创建。 |
| 前端状态 | `st.session_state["conversation_id"]` | Streamlit 保存当前会话。 |
| 请求体 | `{"conversation_id": conversation_id}` | 聊天请求带回后端。 |
| 缓存/RAG | `conversation:{id}:... / agent-{id}` | 用于缓存 key 和 RAG 会话区分。 |
| 模型上下文 | `用户上下文字段` | 可能作为元数据进入 prompt，但不是回答内容重点。 |

#### `state_holder`

- 位置：`services/agent_runtime.py:578`
- 类别：parameter
- 类型/形状：`dict[str, Any]`
- 含义：后端传入 stream() 的可变状态容器。
- 作用：在流式生成结束后，把完整 answer 和 tool_events 交回接口层持久化。
- 字段结构：可变字典。它跨越生成器内部和 FastAPI finally 块，用来拿回流式生成后的最终状态。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
state_holder = {}

# AgentRuntime.stream 内部
state_holder["answer"] = ""
state_holder["tool_events"] = tool_events

# chat_stream finally
answer_text = state_holder.get("answer", "").strip()
tool_events = state_holder.get("tool_events", [])
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 路由创建 | `state_holder = {}` | FastAPI 路由里的 event_stream 创建空字典。 |
| Agent 初始化 | `{"answer": "", "tool_events": []}` | stream() 写入 answer 和 tool_events。 |
| 模型输出中 | `state_holder["answer"] += text` | chunk 文本不断累积。 |
| 流结束 | `state_holder.get(...)` | finally 读取 answer/tool_events。 |
| 数据库保存 | `append_message(..., tool_trace=tool_events)` | 保存助手回答和工具轨迹。 |

#### `messages`

- 位置：`services/cache.py:118`
- 类别：parameter
- 类型/形状：`function argument`
- 含义：一个会话的消息列表。
- 作用：用于前端渲染历史气泡，也为 Agent 生成 history_text 提供来源。
- 字段结构：列表，元素是序列化后的 Message 字典。前端渲染历史消息，后端截取最近 8 条生成 history_text。
- 风险备注：进入模型上下文前要控制长度，避免泄露敏感内容。

完整示例：

```python
messages = [
    {"role": "user", "content": "今天湿度高怎么办？", "tool_trace": []},
    {"role": "assistant", "content": "建议拖地后通风...", "tool_trace": [...]},
]
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 数据库/缓存 | `load_conversation_messages(...)` | 从缓存命中或 Message 表查询。 |
| 序列化 | `serialize_message(message)` | tool_trace_json 被解析成 tool_trace 列表。 |
| Agent 历史 | `history_messages[-8:]` | 只取最近 8 条避免 prompt 过长。 |
| 文本上下文 | `history_text = '\n'.join(...)` | 转成 role: content 的多行文本进入模型。 |

#### `tool_trace_json`

- 位置：`storage/database.py:81`
- 类别：database field
- 类型/形状：`str`
- 含义：数据库中保存工具轨迹的 JSON 字符串字段。
- 作用：让历史助手消息可以带回当时的工具调用过程。
- 字段结构：数据库字符串字段。保存的是 tool_events/tool_trace 的 JSON 字符串版本。
- 风险备注：工具链路变量要保持名称、参数、观察结果一致，否则前端轨迹和模型上下文会错位。

完整示例：

```python
tool_trace_json = json.dumps(tool_events, ensure_ascii=False)

# 数据库中大致长这样：
"[{\"tool_name\": \"weather_lookup\", \"arguments\": {\"city\": \"上海\"}, ...}]"
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 内存列表 | `tool_events = [...]` | Agent 运行中是 list[dict]。 |
| 保存前 | `json.dumps(tool_trace or [], ensure_ascii=False)` | append_message() 转为字符串。 |
| 数据库 | `Message.tool_trace_json` | SQLite 中持久化为文本字段。 |
| 读取历史 | `json.loads(message.tool_trace_json)` | serialize_message() 转回列表。 |
| 前端展示 | `message["tool_trace"]` | Streamlit 用 JSON 代码块展示。 |

### 诊断与 RAG

这些变量承载诊断证据、严重程度和知识库会话上下文。

#### `report_result`

- 位置：`services/agent_runtime.py:302`
- 类别：local variable
- 类型/形状：`self._business_report_lookup(...)`
- 含义：业务报表查询结果。
- 作用：为设备诊断提供用户月度数据证据。
- 字段结构：诊断工具内部的报表查询结果 dict。关键字段通常包括 found、month、record、fallback_used、fallback_reason。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
report_result = {
    "found": True,
    "month": "2026-05",
    "record": {
        "用户ID": "1",
        "时间": "2026-05",
        "覆盖率": "87%",
        "回充失败次数": "3",
        "电池健康度": "72%",
    },
    "fallback_used": False,
    "fallback_reason": "",
}
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 指定月份查询 | `_business_report_lookup(user_id, month)` | 优先按用户指定 month 查报表。 |
| 兜底最新月 | `_latest_business_report_lookup(user_id)` | 指定月份无记录时替换为最新报表。 |
| 诊断输入 | `DeviceDiagnosticService.diagnose(report_result)` | record 中的业务数字成为诊断证据来源。 |
| 诊断输出 | `diagnosis = {...}` | report_result 不直接给模型，通常先产出诊断摘要。 |
| 工具观察 | `tool_events[-1]["observation"]` | 诊断摘要再进入工具事件和 final_prompt。 |

#### `issue_type`

- 位置：`services/device_diagnostic.py:69`
- 类别：local variable
- 类型/形状：`self._classify_issue(...)`
- 含义：设备诊断内部问题类型。
- 作用：决定证据提取、严重程度判断、可能原因和建议动作。
- 字段结构：字符串枚举式标签。它把自然语言问题归类成具体诊断方向，例如 charging_battery_issue、coverage_issue、water_mop_issue。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
issue_type = "charging_battery_issue"

diagnosis = {
    "issue_type": issue_type,
    "issue_name": "回充/电池相关问题",
    "severity": "medium",
}
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 用户问题 | `query = "为什么总是回充失败？"` | 诊断服务先读取用户问题。 |
| 问题分类 | `issue_type = "charging_battery_issue"` | _classify_issue() 根据关键词和报表内容分类。 |
| 证据提取 | `_collect_evidence(issue_type, record)` | 不同 issue_type 会读取不同报表字段。 |
| 严重度判断 | `_estimate_severity(issue_type, evidence)` | 分类影响 severity 和建议动作。 |
| 模型观察 | `"issue_type": "charging_battery_issue"` | 作为诊断结果字段进入 observation，最终模型据此组织回答。 |

#### `severity`

- 位置：`services/device_diagnostic.py:71`
- 类别：local variable
- 类型/形状：`self._estimate_severity(...)`
- 含义：设备问题严重程度，通常为 low、medium、high。
- 作用：决定最终回答的风险表达和处理优先级。
- 字段结构：字符串等级，通常是 low、medium、high。它表达诊断优先级，不是模型情绪。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
severity = "medium"

if battery_health < 60 or charge_failures >= 5:
    severity = "high"
elif charge_failures >= 2:
    severity = "medium"
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 报表数字 | `电池健康度 / 回充失败次数 / 覆盖率` | 从 report_result.record 读取可解释指标。 |
| 规则估计 | `severity = "medium"` | _estimate_severity() 输出等级。 |
| 诊断结果 | `"severity": severity` | 等级进入诊断 payload。 |
| 最终回答 | `优先级/风险表达` | 模型根据等级决定语气、排序和行动建议。 |

#### `evidence`

- 位置：`services/device_diagnostic.py:70`
- 类别：local variable
- 类型/形状：`self._collect_evidence(...)`
- 含义：支撑诊断结论的证据列表。
- 作用：让诊断结果可解释，避免模型凭空下结论。
- 字段结构：字符串列表。每一项是从业务报表里提炼出的证据，通常最多保留 6 条，帮助最终回答可追溯。
- 风险备注：主要关注类型、空值、调用顺序和字段兼容性。

完整示例：

```python
evidence = [
    "2026-05 回充失败次数为 3 次，高于正常观察阈值。",
    "电池健康度为 72%，存在轻度衰减。",
    "最近一次清洁后充电触点可能受潮，需要擦干再回充。",
]
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 报表字段 | `record["回充失败次数"] / record["电池健康度"]` | 从结构化报表提取原始数字。 |
| 证据列表 | `evidence = [str, str, ...]` | _collect_evidence() 生成可读证据。 |
| 长度控制 | `evidence[:6]` | 避免 observation 和 final_prompt 太长。 |
| 诊断结果 | `"evidence": evidence` | 进入诊断 payload。 |
| 最终回答 | `根据证据解释结论` | 模型用 evidence 支撑建议，减少凭空判断。 |

#### `session_id`

- 位置：`services/rag_tool.py:48`
- 类别：parameter
- 类型/形状：`str`
- 含义：RAG 或业务会话标识。
- 作用：区分不同用户/会话的知识库问答历史。
- 字段结构：字符串。RAG 场景里通常由 conversation_id 加前缀得到，用于区分不同会话的检索/问答上下文。
- 风险备注：可能包含认证、会话或敏感信息，示例和日志必须脱敏。

完整示例：

```python
<redacted>
```

阶段变化：

| 阶段 | 形态 | 说明 |
|---|---|---|
| 会话来源 | `conversation_id = "conv-..."` | 前端请求带回当前会话 ID。 |
| Agent 前缀 | `session_id = f"agent-{conversation_id}"` | 后端给 RAG 会话加命名空间。 |
| RAG 调用 | `answer(query, session_id=session_id)` | 知识库工具用它隔离会话上下文。 |
| 模型关系 | `不作为回答文本重点` | session_id 主要是运行态关联，不应展示给用户。 |

## 模块变量地图

- `backend/app.py`：125 项；重点：`WORKSPACE_ROOT`、`username`、`password`、`display_name`、`role`、`default_city`、`username`、`password`、`CreateConversationRequest`、`title`
- `frontend/app.py`：86 项；重点：`WORKSPACE_ROOT`、`API_BASE`、`st.session_state["access_token"]`、`response`、`load_conversations`、`st.session_state["access_token"]`、`response`、`conversation_id`、`load_messages`、`response`
- `services/agent_runtime.py`：150 项；重点：`ROOT_DIR`、`BUSINESS_DATA_PATH`、`LOG_PATH`、`chunk`、`chunk_to_text`、`AgentRuntime`、`__init__`、`cache_service`、`rag_tool_service`、`return`
- `services/auth.py`：49 项；重点：`SECRET_KEY`、`ALGORITHM`、`ACCESS_TOKEN_EXPIRE_MINUTES`、`ALLOW_ADMIN_SIGNUP`
- `services/cache.py`：32 项；重点：`conversation_id`、`get_messages`、`conversation_id`、`messages`、`set_messages`、`conversation_id`、`invalidate_conversation`、`conversation_id`、`set_tool_trace`、`tool_events`
- `services/device_diagnostic.py`：97 项；重点：`query`、`report_result`、`issue_type`、`evidence`、`severity`、`issue_type`、`severity`、`evidence`、`query`、`issue_type`
- `services/rag_tool.py`：17 项；重点：`WORKSPACE_ROOT`、`RagToolService`、`query`、`session_id`
- `storage/database.py`：31 项；重点：`ROOT_DIR`、`STORAGE_DIR`、`DB_PATH`、`id`、`username`、`password_hash`、`role`、`display_name`、`default_city`、`created_at`

## 全量变量索引

| 名称 | 类别 | 文件 | 行号 | 形状 | 含义 | 模型 |
|---|---|---|---:|---|---|---|
| `WORKSPACE_ROOT` | module constant | `backend/app.py` | 31 | `Subscript` | 外层工作区根目录，用于修正 import 搜索路径。 | 否 |
| `RegisterRequest` | class | `backend/app.py` | 56 | `type/class` | register / 请求。 | 否 |
| `username` | request field | `backend/app.py` | 59 | `str` | 用户登录名或注册名。 | 否 |
| `password` | request field | `backend/app.py` | 60 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `display_name` | request field | `backend/app.py` | 61 | `str` | 展示 / 名称。 | 否 |
| `role` | request field | `backend/app.py` | 62 | `str` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `default_city` | request field | `backend/app.py` | 63 | `str` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `LoginRequest` | class | `backend/app.py` | 66 | `type/class` | login / 请求。 | 否 |
| `username` | request field | `backend/app.py` | 69 | `str` | 用户登录名或注册名。 | 否 |
| `password` | request field | `backend/app.py` | 70 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `CreateConversationRequest` | class | `backend/app.py` | 73 | `type/class` | create / 会话 / 请求。 | 可能 |
| `title` | request field | `backend/app.py` | 76 | `str` | title。 | 否 |
| `ChatRequest` | class | `backend/app.py` | 79 | `type/class` | 聊天 / 请求。 | 否 |
| `conversation_id` | request field | `backend/app.py` | 82 | `str` | 会话唯一标识。 | 可能 |
| `message` | request field | `backend/app.py` | 83 | `str` | 消息。 | 可能 |
| `app` | module variable | `backend/app.py` | 87 | `FastAPI(...)` | FastAPI 或 Streamlit 应用对象，是注册路由或页面配置的入口。 | 否 |
| `security` | module variable | `backend/app.py` | 88 | `HTTPBearer(...)` | security。 | 否 |
| `cache_service` | module variable | `backend/app.py` | 89 | `CacheService(...)` | 缓存服务实例，统一封装 Redis/fakeredis 的读写。 | 否 |
| `rag_tool_service` | module variable | `backend/app.py` | 90 | `RagToolService(...)` | RAG 工具适配服务实例，把知识库能力暴露给 Agent。 | 可能 |
| `agent_runtime` | module variable | `backend/app.py` | 91 | `AgentRuntime(...)` | Agent 运行时实例，负责规划、调工具和生成最终回答。 | 可能 |
| `return` | return value | `backend/app.py` | 95 | `dict` | return。 | 否 |
| `serialize_user` | function | `backend/app.py` | 95 | `callable` | serialize / 用户。 | 否 |
| `user` | parameter | `backend/app.py` | 95 | `User` | 当前登录用户对象或用户快照。 | 否 |
| `id` | dict field | `backend/app.py` | 110 | `Attribute` | 标识。 | 否 |
| `username` | dict field | `backend/app.py` | 111 | `Attribute` | 用户登录名或注册名。 | 否 |
| `role` | dict field | `backend/app.py` | 112 | `Attribute` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `display_name` | dict field | `backend/app.py` | 113 | `Attribute` | 展示 / 名称。 | 否 |
| `default_city` | dict field | `backend/app.py` | 114 | `Attribute` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `created_at` | dict field | `backend/app.py` | 115 | `Attribute` | 创建时间字段，通常使用 UTC ISO 字符串。 | 否 |
| `message` | parameter | `backend/app.py` | 119 | `Message` | 消息。 | 可能 |
| `return` | return value | `backend/app.py` | 119 | `dict` | return。 | 否 |
| `serialize_message` | function | `backend/app.py` | 119 | `callable` | serialize / 消息。 | 可能 |
| `tool_trace` | local variable | `backend/app.py` | 134 | `json.loads(...)` | 工具 / 轨迹。 | 可能 |
| `id` | dict field | `backend/app.py` | 138 | `Attribute` | 标识。 | 否 |
| `conversation_id` | dict field | `backend/app.py` | 139 | `Attribute` | 会话唯一标识。 | 可能 |
| `role` | dict field | `backend/app.py` | 140 | `Attribute` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `content` | dict field | `backend/app.py` | 141 | `Attribute` | 消息正文、模型文本或响应内容。 | 否 |
| `tool_trace` | dict field | `backend/app.py` | 142 | `Name` | 工具 / 轨迹。 | 可能 |
| `created_at` | dict field | `backend/app.py` | 143 | `Attribute` | 创建时间字段，通常使用 UTC ISO 字符串。 | 否 |
| `conversation_id` | parameter | `backend/app.py` | 148 | `str` | 会话唯一标识。 | 可能 |
| `load_conversation_messages` | function | `backend/app.py` | 148 | `callable` | load / 会话 / 消息集合。 | 可能 |
| `return` | return value | `backend/app.py` | 148 | `list[dict]` | return。 | 否 |
| `session` | parameter | `backend/app.py` | 148 | `Session` | 会话。 | 否 |
| `cached` | local variable | `backend/app.py` | 162 | `cache_service.get_messages(...)` | cached。 | 否 |
| `messages` | local variable | `backend/app.py` | 165 | `session.exec(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id)).all(...)` | 一个会话的消息列表。 | 是 |
| `payload` | local variable | `backend/app.py` | 170 | `list comprehension` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `append_message` | function | `backend/app.py` | 176 | `callable` | append / 消息。 | 可能 |
| `session` | parameter | `backend/app.py` | 177 | `Session` | 会话。 | 否 |
| `conversation_id` | parameter | `backend/app.py` | 178 | `str` | 会话唯一标识。 | 可能 |
| `role` | parameter | `backend/app.py` | 179 | `str` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `content` | parameter | `backend/app.py` | 180 | `str` | 消息正文、模型文本或响应内容。 | 否 |
| `tool_trace` | parameter | `backend/app.py` | 181 | `list[dict] \| None` | 工具 / 轨迹。 | 可能 |
| `return` | return value | `backend/app.py` | 182 | `Message` | return。 | 否 |
| `message` | local variable | `backend/app.py` | 196 | `Message(...)` | 消息。 | 可能 |
| `conversation` | local variable | `backend/app.py` | 203 | `session.get(...)` | 会话。 | 可能 |
| `updated_at` | local variable | `backend/app.py` | 205 | `utc_now(...)` | 更新时间字段，用于会话列表排序或状态刷新。 | 否 |
| `require_admin` | function | `backend/app.py` | 213 | `callable` | require / admin。 | 否 |
| `return` | return value | `backend/app.py` | 213 | `None` | return。 | 否 |
| `user` | parameter | `backend/app.py` | 213 | `User` | 当前登录用户对象或用户快照。 | 否 |
| `get_current_user` | function | `backend/app.py` | 235 | `callable` | get / 当前 / 用户。 | 否 |
| `credentials` | parameter | `backend/app.py` | 236 | `HTTPAuthorizationCredentials \| None` | credentials。 | 否 |
| `session` | parameter | `backend/app.py` | 237 | `Session` | 会话。 | 否 |
| `return` | return value | `backend/app.py` | 238 | `User` | return。 | 否 |
| `exc` | exception | `backend/app.py` | 259 | `Exception` | exc。 | 否 |
| `get_accessible_conversation` | function | `backend/app.py` | 266 | `callable` | get / accessible / 会话。 | 可能 |
| `conversation_id` | parameter | `backend/app.py` | 267 | `str` | 会话唯一标识。 | 可能 |
| `current_user` | parameter | `backend/app.py` | 268 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `session` | parameter | `backend/app.py` | 269 | `Session` | 会话。 | 否 |
| `return` | return value | `backend/app.py` | 270 | `Conversation` | return。 | 否 |
| `conversation` | local variable | `backend/app.py` | 284 | `session.get(...)` | 会话。 | 可能 |
| `data` | parameter | `backend/app.py` | 292 | `dict` | 数据。 | 否 |
| `encode_sse` | function | `backend/app.py` | 292 | `callable` | encode / sse。 | 否 |
| `event_name` | parameter | `backend/app.py` | 292 | `str` | 事件 / 名称。 | 否 |
| `return` | return value | `backend/app.py` | 292 | `str` | return。 | 否 |
| `on_startup` | function | `backend/app.py` | 310 | `callable` | on / startup。 | 否 |
| `return` | return value | `backend/app.py` | 310 | `None` | return。 | 否 |
| `payload` | parameter | `backend/app.py` | 328 | `RegisterRequest` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `register` | function | `backend/app.py` | 328 | `callable` | register。 | 否 |
| `session` | parameter | `backend/app.py` | 328 | `Session` | 会话。 | 否 |
| `user` | local variable | `backend/app.py` | 345 | `register_user(...)` | 当前登录用户对象或用户快照。 | 否 |
| `exc` | exception | `backend/app.py` | 353 | `Exception` | exc。 | 否 |
| `user` | dict field | `backend/app.py` | 355 | `serialize_user(...)` | 当前登录用户对象或用户快照。 | 否 |
| `login` | function | `backend/app.py` | 359 | `callable` | login。 | 否 |
| `payload` | parameter | `backend/app.py` | 359 | `LoginRequest` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `session` | parameter | `backend/app.py` | 359 | `Session` | 会话。 | 否 |
| `user` | local variable | `backend/app.py` | 375 | `authenticate_user(...)` | 当前登录用户对象或用户快照。 | 否 |
| `token` | local variable | `backend/app.py` | 382 | `create_access_token(...)` | 令牌。 | 否 |
| `access_token` | dict field | `backend/app.py` | 384 | `Name` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `user` | dict field | `backend/app.py` | 386 | `serialize_user(...)` | 当前登录用户对象或用户快照。 | 否 |
| `list_conversations` | function | `backend/app.py` | 391 | `callable` | list / conversations。 | 可能 |
| `current_user` | parameter | `backend/app.py` | 392 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `session` | parameter | `backend/app.py` | 393 | `Session` | 会话。 | 否 |
| `conversations` | local variable | `backend/app.py` | 408 | `session.exec(select(Conversation).where(Conversation.user_id == current_user.id).order_by(Conversation.updated_at.desc())).all(...)` | conversations。 | 可能 |
| `items` | dict field | `backend/app.py` | 413 | `list comprehension` | items。 | 否 |
| `create_conversation` | function | `backend/app.py` | 417 | `callable` | create / 会话。 | 可能 |
| `payload` | parameter | `backend/app.py` | 418 | `CreateConversationRequest` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `current_user` | parameter | `backend/app.py` | 419 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `session` | parameter | `backend/app.py` | 420 | `Session` | 会话。 | 否 |
| `conversation` | local variable | `backend/app.py` | 435 | `Conversation(...)` | 会话。 | 可能 |
| `get_messages` | function | `backend/app.py` | 447 | `callable` | get / 消息集合。 | 可能 |
| `conversation_id` | parameter | `backend/app.py` | 448 | `str` | 会话唯一标识。 | 可能 |
| `current_user` | parameter | `backend/app.py` | 449 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `session` | parameter | `backend/app.py` | 450 | `Session` | 会话。 | 否 |
| `items` | dict field | `backend/app.py` | 466 | `load_conversation_messages(...)` | items。 | 否 |
| `chat_stream` | function | `backend/app.py` | 470 | `callable` | 聊天 / 流式。 | 否 |
| `payload` | parameter | `backend/app.py` | 471 | `ChatRequest` | 接口响应、JWT 内容或中间数据载荷。 | 可能 |
| `current_user` | parameter | `backend/app.py` | 472 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `session` | parameter | `backend/app.py` | 473 | `Session` | 会话。 | 否 |
| `conversation` | local variable | `backend/app.py` | 488 | `get_accessible_conversation(...)` | 会话。 | 可能 |
| `history_messages` | local variable | `backend/app.py` | 495 | `load_conversation_messages(...)` | 历史 / 消息集合。 | 可能 |
| `user_snapshot` | local variable | `backend/app.py` | 496 | `serialize_user(...)` | 用户 / snapshot。 | 可能 |
| `event_stream` | function | `backend/app.py` | 498 | `callable` | 事件 / 流式。 | 可能 |
| `state_holder` | local variable | `backend/app.py` | 512 | `dict` | 后端传入 stream() 的可变状态容器。 | 可能 |
| `event` | local variable | `backend/app.py` | 514 | `iteration item` | 事件。 | 可能 |
| `answer_text` | local variable | `backend/app.py` | 523 | `state_holder.get('answer', '').strip(...)` | answer / 文本。 | 可能 |
| `tool_events` | local variable | `backend/app.py` | 524 | `state_holder.get(...)` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `final_session` | local variable | `backend/app.py` | 526 | `context manager value` | 最终 / 会话。 | 否 |
| `knowledge_summary` | function | `backend/app.py` | 539 | `callable` | 知识库 / summary。 | 否 |
| `current_user` | parameter | `backend/app.py` | 540 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `upload_knowledge` | function | `backend/app.py` | 560 | `callable` | upload / 知识库。 | 否 |
| `files` | parameter | `backend/app.py` | 561 | `list[UploadFile]` | files。 | 否 |
| `current_user` | parameter | `backend/app.py` | 562 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `delete_knowledge` | function | `backend/app.py` | 582 | `callable` | delete / 知识库。 | 否 |
| `file_id` | parameter | `backend/app.py` | 583 | `str` | 文件 / 标识。 | 否 |
| `current_user` | parameter | `backend/app.py` | 584 | `User` | 前端保存的当前用户信息快照。 | 可能 |
| `WORKSPACE_ROOT` | module constant | `frontend/app.py` | 27 | `Subscript` | 外层工作区根目录，用于修正 import 搜索路径。 | 否 |
| `API_BASE` | module constant | `frontend/app.py` | 31 | `os.getenv(...)` | 前端请求后端接口的基础 URL。 | 否 |
| `auth_headers` | function | `frontend/app.py` | 36 | `callable` | 认证 / 请求头。 | 否 |
| `return` | return value | `frontend/app.py` | 36 | `dict[str, str]` | return。 | 否 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 50 | `session_state value` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `token` | local variable | `frontend/app.py` | 50 | `st.session_state.get(...)` | 令牌。 | 否 |
| `parse_sse_lines` | function | `frontend/app.py` | 54 | `callable` | parse / sse / lines。 | 否 |
| `response` | parameter | `frontend/app.py` | 54 | `function argument` | 模型或 HTTP 请求返回对象。 | 可能 |
| `event_name` | local variable | `frontend/app.py` | 68 | `str` | 事件 / 名称。 | 否 |
| `data_lines` | local variable | `frontend/app.py` | 69 | `list[str]` | 数据 / lines。 | 否 |
| `line` | local helper | `frontend/app.py` | 70 | `iteration item` | line。 | 否 |
| `load_conversations` | function | `frontend/app.py` | 83 | `callable` | load / conversations。 | 可能 |
| `return` | return value | `frontend/app.py` | 83 | `list[dict]` | return。 | 否 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 97 | `session_state value` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `response` | local variable | `frontend/app.py` | 99 | `requests.get(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `conversation_id` | parameter | `frontend/app.py` | 105 | `str` | 会话唯一标识。 | 可能 |
| `load_messages` | function | `frontend/app.py` | 105 | `callable` | load / 消息集合。 | 可能 |
| `return` | return value | `frontend/app.py` | 105 | `list[dict]` | return。 | 否 |
| `response` | local variable | `frontend/app.py` | 119 | `requests.get(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `ensure_conversation` | function | `frontend/app.py` | 129 | `callable` | ensure / 会话。 | 可能 |
| `return` | return value | `frontend/app.py` | 129 | `str \| None` | return。 | 否 |
| `conversation_id` | local variable | `frontend/app.py` | 143 | `st.session_state.get(...)` | 会话唯一标识。 | 可能 |
| `st.session_state["conversation_id"]` | frontend state | `frontend/app.py` | 143 | `session_state value` | 会话唯一标识。 | 可能 |
| `response` | local variable | `frontend/app.py` | 146 | `requests.post(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `payload` | local variable | `frontend/app.py` | 153 | `response.json(...)` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `render_login_register` | function | `frontend/app.py` | 159 | `callable` | render / login / register。 | 否 |
| `return` | return value | `frontend/app.py` | 159 | `None` | return。 | 否 |
| `login_tab` | local variable | `frontend/app.py` | 173 | `st.tabs(...)` | login / tab。 | 否 |
| `register_tab` | local variable | `frontend/app.py` | 173 | `st.tabs(...)` | register / tab。 | 否 |
| `username` | local variable | `frontend/app.py` | 177 | `st.text_input(...)` | 用户登录名或注册名。 | 否 |
| `password` | local variable | `frontend/app.py` | 178 | `st.text_input(...)` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `submitted` | local variable | `frontend/app.py` | 179 | `st.form_submit_button(...)` | submitted。 | 否 |
| `response` | local variable | `frontend/app.py` | 181 | `requests.post(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `password` | dict field | `frontend/app.py` | 183 | `Name` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `username` | dict field | `frontend/app.py` | 183 | `Name` | 用户登录名或注册名。 | 否 |
| `payload` | local variable | `frontend/app.py` | 187 | `response.json(...)` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 188 | `Subscript` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `st.session_state["current_user"]` | frontend state | `frontend/app.py` | 189 | `Subscript` | 前端保存的当前用户信息快照。 | 可能 |
| `display_name` | local variable | `frontend/app.py` | 198 | `st.text_input(...)` | 展示 / 名称。 | 否 |
| `role` | local variable | `frontend/app.py` | 199 | `st.selectbox(...)` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `default_city` | local variable | `frontend/app.py` | 200 | `st.text_input(...)` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `display_name` | dict field | `frontend/app.py` | 208 | `Name` | 展示 / 名称。 | 否 |
| `role` | dict field | `frontend/app.py` | 209 | `Name` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `default_city` | dict field | `frontend/app.py` | 210 | `Name` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `render_chat` | function | `frontend/app.py` | 220 | `callable` | render / 聊天。 | 否 |
| `return` | return value | `frontend/app.py` | 220 | `None` | return。 | 否 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 234 | `session_state value` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `conversations` | local variable | `frontend/app.py` | 238 | `load_conversations(...)` | conversations。 | 可能 |
| `left_column` | local variable | `frontend/app.py` | 239 | `st.columns(...)` | left / column。 | 否 |
| `right_column` | local variable | `frontend/app.py` | 239 | `st.columns(...)` | right / column。 | 否 |
| `st.session_state["conversation_id"]` | frontend state | `frontend/app.py` | 244 | `NoneType` | 会话唯一标识。 | 可能 |
| `conversation` | local variable | `frontend/app.py` | 247 | `iteration item` | 会话。 | 可能 |
| `label` | local variable | `frontend/app.py` | 248 | `BoolOp` | label。 | 否 |
| `conversation_id` | local variable | `frontend/app.py` | 254 | `ensure_conversation(...)` | 会话唯一标识。 | 可能 |
| `messages` | local variable | `frontend/app.py` | 260 | `load_messages(...)` | 一个会话的消息列表。 | 是 |
| `message` | local variable | `frontend/app.py` | 261 | `iteration item` | 消息。 | 可能 |
| `prompt` | local variable | `frontend/app.py` | 266 | `st.chat_input(...)` | 提示词。 | 可能 |
| `answer_placeholder` | local variable | `frontend/app.py` | 271 | `st.chat_message('assistant').empty(...)` | answer / placeholder。 | 否 |
| `trace_placeholder` | local variable | `frontend/app.py` | 272 | `st.empty(...)` | 轨迹 / placeholder。 | 否 |
| `full_answer` | local variable | `frontend/app.py` | 273 | `str` | full / answer。 | 否 |
| `tool_events` | local variable | `frontend/app.py` | 274 | `list[dict]` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `response` | local variable | `frontend/app.py` | 276 | `context manager value` | 模型或 HTTP 请求返回对象。 | 可能 |
| `conversation_id` | dict field | `frontend/app.py` | 279 | `Name` | 会话唯一标识。 | 可能 |
| `message` | dict field | `frontend/app.py` | 279 | `Name` | 消息。 | 可能 |
| `event_name` | local variable | `frontend/app.py` | 287 | `iteration item` | 事件 / 名称。 | 否 |
| `payload` | local variable | `frontend/app.py` | 287 | `iteration item` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `render_admin` | function | `frontend/app.py` | 301 | `callable` | render / admin。 | 否 |
| `return` | return value | `frontend/app.py` | 301 | `None` | return。 | 否 |
| `st.session_state["current_user"]` | frontend state | `frontend/app.py` | 315 | `session_state value` | 前端保存的当前用户信息快照。 | 可能 |
| `user` | local variable | `frontend/app.py` | 315 | `st.session_state.get(...)` | 当前登录用户对象或用户快照。 | 否 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 316 | `session_state value` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `knowledge_response` | local variable | `frontend/app.py` | 324 | `requests.get(...)` | 知识库 / 响应。 | 可能 |
| `items` | local variable | `frontend/app.py` | 330 | `Subscript` | items。 | 否 |
| `item` | local helper | `frontend/app.py` | 332 | `iteration item` | item。 | 否 |
| `left` | local variable | `frontend/app.py` | 333 | `st.columns(...)` | left。 | 否 |
| `right` | local variable | `frontend/app.py` | 333 | `st.columns(...)` | right。 | 否 |
| `delete_response` | local variable | `frontend/app.py` | 336 | `requests.delete(...)` | delete / 响应。 | 可能 |
| `uploaded_files` | local variable | `frontend/app.py` | 349 | `st.file_uploader(...)` | uploaded / files。 | 否 |
| `file_payload` | local variable | `frontend/app.py` | 355 | `list comprehension` | 文件 / 载荷。 | 否 |
| `response` | local variable | `frontend/app.py` | 359 | `requests.post(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `st.session_state["access_token"]` | frontend state | `frontend/app.py` | 374 | `str` | 登录成功后返回给前端的 JWT Bearer Token。 | 否 |
| `st.session_state["current_user"]` | frontend state | `frontend/app.py` | 376 | `NoneType` | 前端保存的当前用户信息快照。 | 可能 |
| `st.session_state["conversation_id"]` | frontend state | `frontend/app.py` | 378 | `NoneType` | 会话唯一标识。 | 可能 |
| `pages` | module variable | `frontend/app.py` | 381 | `list` | pages。 | 否 |
| `selected_page` | module variable | `frontend/app.py` | 382 | `st.sidebar.radio(...)` | selected / page。 | 否 |
| `current_user` | module variable | `frontend/app.py` | 385 | `Subscript` | 前端保存的当前用户信息快照。 | 可能 |
| `ROOT_DIR` | module constant | `services/agent_runtime.py` | 36 | `Subscript` | 当前平台项目根目录。 | 否 |
| `BUSINESS_DATA_PATH` | module constant | `services/agent_runtime.py` | 37 | `computed expression` | 业务 CSV 示例数据路径。 | 否 |
| `LOG_PATH` | module constant | `services/agent_runtime.py` | 38 | `computed expression` | 运行日志文件路径。 | 否 |
| `logger` | module variable | `services/agent_runtime.py` | 50 | `logging.getLogger(...)` | logger。 | 否 |
| `file_handler` | module variable | `services/agent_runtime.py` | 53 | `logging.FileHandler(...)` | 文件 / 处理器。 | 否 |
| `return` | return value | `services/agent_runtime.py` | 60 | `str` | return。 | 否 |
| `utc_now` | function | `services/agent_runtime.py` | 60 | `callable` | utc / now。 | 否 |
| `fallback` | parameter | `services/agent_runtime.py` | 77 | `dict[str, Any]` | fallback。 | 否 |
| `raw_text` | parameter | `services/agent_runtime.py` | 77 | `str` | raw / 文本。 | 否 |
| `return` | return value | `services/agent_runtime.py` | 77 | `dict[str, Any]` | return。 | 否 |
| `safe_json_load` | function | `services/agent_runtime.py` | 77 | `callable` | safe / JSON / load。 | 否 |
| `match` | local variable | `services/agent_runtime.py` | 99 | `re.search(...)` | match。 | 否 |
| `chunk` | parameter | `services/agent_runtime.py` | 108 | `Any` | 模型流式输出的一段内容。 | 是 |
| `chunk_to_text` | function | `services/agent_runtime.py` | 108 | `callable` | chunk / to / 文本。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 108 | `str` | return。 | 否 |
| `content` | local variable | `services/agent_runtime.py` | 127 | `getattr(...)` | 消息正文、模型文本或响应内容。 | 否 |
| `AgentRuntime` | class | `services/agent_runtime.py` | 134 | `type/class` | 智能体 / 运行时。 | 可能 |
| `__init__` | function | `services/agent_runtime.py` | 137 | `callable` | init。 | 可能 |
| `cache_service` | parameter | `services/agent_runtime.py` | 137 | `CacheService` | 缓存服务实例，统一封装 Redis/fakeredis 的读写。 | 可能 |
| `rag_tool_service` | parameter | `services/agent_runtime.py` | 137 | `RagToolService` | RAG 工具适配服务实例，把知识库能力暴露给 Agent。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 137 | `None` | return。 | 可能 |
| `self.cache_service` | instance field | `services/agent_runtime.py` | 157 | `Name` | 缓存服务实例，统一封装 Redis/fakeredis 的读写。 | 可能 |
| `self.rag_tool_service` | instance field | `services/agent_runtime.py` | 158 | `Name` | RAG 工具适配服务实例，把知识库能力暴露给 Agent。 | 可能 |
| `self.device_diagnostic_service` | instance field | `services/agent_runtime.py` | 159 | `DeviceDiagnosticService(...)` | device / diagnostic / service。 | 可能 |
| `self.chat_model` | instance field | `services/agent_runtime.py` | 160 | `ChatTongyi(...)` | 聊天 / 模型。 | 可能 |
| `_user_context_lookup` | function | `services/agent_runtime.py` | 162 | `callable` | 用户 / 上下文 / lookup。 | 可能 |
| `conversation_id` | parameter | `services/agent_runtime.py` | 162 | `str` | 会话唯一标识。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 162 | `dict[str, Any]` | return。 | 可能 |
| `user` | parameter | `services/agent_runtime.py` | 162 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `user_id` | dict field | `services/agent_runtime.py` | 181 | `Subscript` | 用户 / 标识。 | 可能 |
| `username` | dict field | `services/agent_runtime.py` | 182 | `Subscript` | 用户登录名或注册名。 | 可能 |
| `display_name` | dict field | `services/agent_runtime.py` | 183 | `Subscript` | 展示 / 名称。 | 可能 |
| `role` | dict field | `services/agent_runtime.py` | 184 | `Subscript` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 可能 |
| `default_city` | dict field | `services/agent_runtime.py` | 185 | `Subscript` | 用户默认城市，天气工具没有显式 city 时使用。 | 可能 |
| `conversation_id` | dict field | `services/agent_runtime.py` | 186 | `Name` | 会话唯一标识。 | 可能 |
| `_weather_lookup` | function | `services/agent_runtime.py` | 189 | `callable` | weather / lookup。 | 可能 |
| `city` | parameter | `services/agent_runtime.py` | 189 | `str \| None` | 城市。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 189 | `dict[str, Any]` | return。 | 可能 |
| `actual_city` | local variable | `services/agent_runtime.py` | 207 | `BoolOp` | actual / 城市。 | 可能 |
| `weather_map` | local variable | `services/agent_runtime.py` | 208 | `dict` | weather / map。 | 可能 |
| `_business_report_lookup` | function | `services/agent_runtime.py` | 215 | `callable` | business / report / lookup。 | 可能 |
| `month` | parameter | `services/agent_runtime.py` | 215 | `str \| None` | 业务报表查询月份，通常形如 YYYY-MM。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 215 | `dict[str, Any]` | return。 | 可能 |
| `user_id` | parameter | `services/agent_runtime.py` | 215 | `int` | 用户 / 标识。 | 可能 |
| `query_month` | local variable | `services/agent_runtime.py` | 234 | `BoolOp` | 查询 / month。 | 可能 |
| `found` | dict field | `services/agent_runtime.py` | 236 | `bool` | found。 | 可能 |
| `month` | dict field | `services/agent_runtime.py` | 236 | `Name` | 业务报表查询月份，通常形如 YYYY-MM。 | 可能 |
| `reason` | dict field | `services/agent_runtime.py` | 236 | `str` | 工具调用或错误处理的原因说明。 | 可能 |
| `handle` | local variable | `services/agent_runtime.py` | 237 | `context manager value` | handle。 | 可能 |
| `reader` | local variable | `services/agent_runtime.py` | 238 | `csv.DictReader(...)` | reader。 | 可能 |
| `row` | local helper | `services/agent_runtime.py` | 239 | `iteration item` | row。 | 可能 |
| `record` | dict field | `services/agent_runtime.py` | 241 | `Name` | CSV 或数据库中的单条业务记录。 | 可能 |
| `_latest_business_report_lookup` | function | `services/agent_runtime.py` | 244 | `callable` | latest / business / report / lookup。 | 可能 |
| `requested_month` | parameter | `services/agent_runtime.py` | 244 | `str` | requested / month。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 244 | `dict[str, Any]` | return。 | 可能 |
| `user_id` | parameter | `services/agent_runtime.py` | 244 | `int` | 用户 / 标识。 | 可能 |
| `found` | dict field | `services/agent_runtime.py` | 264 | `bool` | found。 | 可能 |
| `month` | dict field | `services/agent_runtime.py` | 264 | `Name` | 业务报表查询月份，通常形如 YYYY-MM。 | 可能 |
| `reason` | dict field | `services/agent_runtime.py` | 264 | `str` | 工具调用或错误处理的原因说明。 | 可能 |
| `matched_rows` | local variable | `services/agent_runtime.py` | 265 | `list[dict[str, Any]]` | matched / rows。 | 可能 |
| `handle` | local variable | `services/agent_runtime.py` | 266 | `context manager value` | handle。 | 可能 |
| `reader` | local variable | `services/agent_runtime.py` | 267 | `csv.DictReader(...)` | reader。 | 可能 |
| `row` | local helper | `services/agent_runtime.py` | 268 | `iteration item` | row。 | 可能 |
| `latest_row` | local variable | `services/agent_runtime.py` | 273 | `max(...)` | latest / row。 | 可能 |
| `record` | dict field | `services/agent_runtime.py` | 277 | `Name` | CSV 或数据库中的单条业务记录。 | 可能 |
| `fallback_used` | dict field | `services/agent_runtime.py` | 278 | `bool` | fallback / used。 | 可能 |
| `fallback_reason` | dict field | `services/agent_runtime.py` | 279 | `f-string` | fallback / reason。 | 可能 |
| `_device_diagnostic_lookup` | function | `services/agent_runtime.py` | 282 | `callable` | device / diagnostic / lookup。 | 可能 |
| `month` | parameter | `services/agent_runtime.py` | 282 | `str \| None` | 业务报表查询月份，通常形如 YYYY-MM。 | 可能 |
| `query` | parameter | `services/agent_runtime.py` | 282 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `return` | return value | `services/agent_runtime.py` | 282 | `dict[str, Any]` | return。 | 可能 |
| `user` | parameter | `services/agent_runtime.py` | 282 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `query_month` | local variable | `services/agent_runtime.py` | 301 | `BoolOp` | 查询 / month。 | 可能 |
| `report_result` | local variable | `services/agent_runtime.py` | 302 | `self._business_report_lookup(...)` | 业务报表查询结果。 | 可能 |
| `latest_report_result` | local variable | `services/agent_runtime.py` | 304 | `self._latest_business_report_lookup(...)` | latest / report / 结果。 | 可能 |
| `_knowledge_search` | function | `services/agent_runtime.py` | 309 | `callable` | 知识库 / search。 | 可能 |
| `conversation_id` | parameter | `services/agent_runtime.py` | 309 | `str` | 会话唯一标识。 | 可能 |
| `query` | parameter | `services/agent_runtime.py` | 309 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `return` | return value | `services/agent_runtime.py` | 309 | `dict[str, Any]` | return。 | 可能 |
| `_tool_observation_to_text` | function | `services/agent_runtime.py` | 329 | `callable` | 工具 / observation / to / 文本。 | 可能 |
| `payload` | parameter | `services/agent_runtime.py` | 329 | `dict[str, Any]` | 接口响应、JWT 内容或中间数据载荷。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 329 | `str` | return。 | 可能 |
| `tool_name` | parameter | `services/agent_runtime.py` | 329 | `str` | 工具名称字符串，表示 Agent 本轮计划调用哪个工具。 | 是 |
| `answer` | dict field | `services/agent_runtime.py` | 350 | `payload.get(...)` | answer。 | 可能 |
| `sources` | dict field | `services/agent_runtime.py` | 351 | `list comprehension` | sources。 | 可能 |
| `_dispatch_tool` | function | `services/agent_runtime.py` | 365 | `callable` | dispatch / 工具。 | 可能 |
| `tool_name` | parameter | `services/agent_runtime.py` | 367 | `str` | 工具名称字符串，表示 Agent 本轮计划调用哪个工具。 | 是 |
| `arguments` | parameter | `services/agent_runtime.py` | 368 | `dict[str, Any]` | 工具调用参数字典，例如城市、月份、查询文本。 | 是 |
| `user` | parameter | `services/agent_runtime.py` | 369 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `conversation_id` | parameter | `services/agent_runtime.py` | 370 | `str` | 会话唯一标识。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 371 | `dict[str, Any]` | return。 | 可能 |
| `requested_city` | local variable | `services/agent_runtime.py` | 393 | `BoolOp` | requested / 城市。 | 可能 |
| `_fallback_plan` | function | `services/agent_runtime.py` | 414 | `callable` | fallback / plan。 | 可能 |
| `query` | parameter | `services/agent_runtime.py` | 416 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `tool_events` | parameter | `services/agent_runtime.py` | 417 | `list[dict[str, Any]]` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `user` | parameter | `services/agent_runtime.py` | 418 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `return` | return value | `services/agent_runtime.py` | 419 | `dict[str, Any]` | return。 | 可能 |
| `query_lower` | local variable | `services/agent_runtime.py` | 439 | `query.lower(...)` | 查询 / lower。 | 可能 |
| `tool_names` | local variable | `services/agent_runtime.py` | 440 | `SetComp` | 工具 / names。 | 可能 |
| `diagnostic_keywords` | local variable | `services/agent_runtime.py` | 441 | `tuple` | diagnostic / keywords。 | 可能 |
| `type` | dict field | `services/agent_runtime.py` | 445 | `str` | 类型。 | 可能 |
| `tool_name` | dict field | `services/agent_runtime.py` | 446 | `str` | 工具名称字符串，表示 Agent 本轮计划调用哪个工具。 | 是 |
| `arguments` | dict field | `services/agent_runtime.py` | 447 | `dict` | 工具调用参数字典，例如城市、月份、查询文本。 | 是 |
| `reason` | dict field | `services/agent_runtime.py` | 448 | `str` | 工具调用或错误处理的原因说明。 | 可能 |
| `month` | dict field | `services/agent_runtime.py` | 454 | `datetime.now().strftime(...)` | 业务报表查询月份，通常形如 YYYY-MM。 | 可能 |
| `query` | dict field | `services/agent_runtime.py` | 454 | `Name` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `answer` | dict field | `services/agent_runtime.py` | 459 | `str` | answer。 | 可能 |
| `_plan_next_step` | function | `services/agent_runtime.py` | 502 | `callable` | plan / next / step。 | 可能 |
| `query` | parameter | `services/agent_runtime.py` | 504 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `history_text` | parameter | `services/agent_runtime.py` | 505 | `str` | 最近若干条历史消息拼接成的文本上下文。 | 是 |
| `user` | parameter | `services/agent_runtime.py` | 506 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `tool_events` | parameter | `services/agent_runtime.py` | 507 | `list[dict[str, Any]]` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `return` | return value | `services/agent_runtime.py` | 508 | `dict[str, Any]` | return。 | 可能 |
| `heuristic_plan` | local variable | `services/agent_runtime.py` | 527 | `self._fallback_plan(...)` | heuristic / plan。 | 可能 |
| `scratchpad` | local variable | `services/agent_runtime.py` | 531 | `BoolOp` | 已有工具观察压缩成的中间记录。 | 是 |
| `planner_prompt` | local variable | `services/agent_runtime.py` | 535 | `f-string` | 规划阶段发给模型的 ReAct 风格提示词。 | 是 |
| `response` | local variable | `services/agent_runtime.py` | 564 | `self.chat_model.invoke(...)` | 模型或 HTTP 请求返回对象。 | 可能 |
| `content` | local variable | `services/agent_runtime.py` | 565 | `chunk_to_text(...)` | 消息正文、模型文本或响应内容。 | 可能 |
| `parsed` | local variable | `services/agent_runtime.py` | 566 | `safe_json_load(...)` | parsed。 | 可能 |
| `stream` | function | `services/agent_runtime.py` | 572 | `callable` | 流式。 | 可能 |
| `user` | parameter | `services/agent_runtime.py` | 574 | `dict[str, Any]` | 当前登录用户对象或用户快照。 | 可能 |
| `conversation_id` | parameter | `services/agent_runtime.py` | 575 | `str` | 会话唯一标识。 | 可能 |
| `query` | parameter | `services/agent_runtime.py` | 576 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `history_messages` | parameter | `services/agent_runtime.py` | 577 | `list[dict[str, Any]]` | 历史 / 消息集合。 | 可能 |
| `state_holder` | parameter | `services/agent_runtime.py` | 578 | `dict[str, Any]` | 后端传入 stream() 的可变状态容器。 | 可能 |
| `tool_events` | local variable | `services/agent_runtime.py` | 597 | `list[dict[str, Any]]` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `state_holder[...]` | local variable | `services/agent_runtime.py` | 598 | `str` | 后端传入 stream() 的可变状态容器。 | 可能 |
| `event` | dict field | `services/agent_runtime.py` | 601 | `str` | 事件。 | 可能 |
| `data` | dict field | `services/agent_runtime.py` | 602 | `dict` | 数据。 | 可能 |
| `conversation_id` | dict field | `services/agent_runtime.py` | 603 | `Name` | 会话唯一标识。 | 可能 |
| `cache_backend` | dict field | `services/agent_runtime.py` | 604 | `Attribute` | 缓存 / 后端。 | 可能 |
| `history_text` | local variable | `services/agent_runtime.py` | 613 | `'\n'.join(...)` | 最近若干条历史消息拼接成的文本上下文。 | 是 |
| `plan` | local variable | `services/agent_runtime.py` | 617 | `self._plan_next_step(...)` | Agent 下一步动作计划，通常是调用工具或进入最终回答。 | 是 |
| `tool_name` | local variable | `services/agent_runtime.py` | 626 | `str(plan.get('tool_name', '')).strip(...)` | 工具名称字符串，表示 Agent 本轮计划调用哪个工具。 | 是 |
| `arguments` | local variable | `services/agent_runtime.py` | 627 | `BoolOp` | 工具调用参数字典，例如城市、月份、查询文本。 | 是 |
| `reason` | local variable | `services/agent_runtime.py` | 628 | `str(plan.get('reason', '')).strip(...)` | 工具调用或错误处理的原因说明。 | 可能 |
| `observation_payload` | local variable | `services/agent_runtime.py` | 629 | `self._dispatch_tool(...)` | 工具执行后的原始结构化返回值。 | 可能 |
| `observation_text` | local variable | `services/agent_runtime.py` | 635 | `self._tool_observation_to_text(...)` | 工具结果压缩后的文本表示。 | 是 |
| `event` | local variable | `services/agent_runtime.py` | 636 | `dict` | 事件。 | 可能 |
| `tool_name` | dict field | `services/agent_runtime.py` | 637 | `Name` | 工具名称字符串，表示 Agent 本轮计划调用哪个工具。 | 是 |
| `arguments` | dict field | `services/agent_runtime.py` | 638 | `Name` | 工具调用参数字典，例如城市、月份、查询文本。 | 是 |
| `reason` | dict field | `services/agent_runtime.py` | 639 | `Name` | 工具调用或错误处理的原因说明。 | 可能 |
| `observation` | dict field | `services/agent_runtime.py` | 640 | `Subscript` | observation。 | 可能 |
| `created_at` | dict field | `services/agent_runtime.py` | 641 | `utc_now(...)` | 创建时间字段，通常使用 UTC ISO 字符串。 | 可能 |
| `final_prompt` | local variable | `services/agent_runtime.py` | 658 | `f-string` | 最终回答阶段发给聊天模型的完整提示词。 | 是 |
| `chunk` | local variable | `services/agent_runtime.py` | 679 | `iteration item` | 模型流式输出的一段内容。 | 是 |
| `text` | local variable | `services/agent_runtime.py` | 680 | `chunk_to_text(...)` | 文本。 | 可能 |
| `content` | dict field | `services/agent_runtime.py` | 684 | `Name` | 消息正文、模型文本或响应内容。 | 可能 |
| `answer` | dict field | `services/agent_runtime.py` | 694 | `Subscript` | answer。 | 可能 |
| `tool_events` | dict field | `services/agent_runtime.py` | 695 | `Name` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `pwd_context` | module variable | `services/auth.py` | 29 | `CryptContext(...)` | pwd / 上下文。 | 否 |
| `SECRET_KEY` | module constant | `services/auth.py` | 30 | `os.getenv(...)` | secret / 键。 | 否 |
| `ALGORITHM` | module constant | `services/auth.py` | 31 | `str` | algorithm。 | 否 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | module constant | `services/auth.py` | 32 | `int(...)` | access / 令牌 / expire / minutes。 | 否 |
| `ALLOW_ADMIN_SIGNUP` | module constant | `services/auth.py` | 33 | `bool expression` | 允许 / admin / signup。 | 否 |
| `hash_password` | function | `services/auth.py` | 36 | `callable` | hash / password。 | 否 |
| `password` | parameter | `services/auth.py` | 36 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `return` | return value | `services/auth.py` | 36 | `str` | return。 | 否 |
| `hashed_password` | parameter | `services/auth.py` | 53 | `str` | hashed / password。 | 否 |
| `password` | parameter | `services/auth.py` | 53 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `return` | return value | `services/auth.py` | 53 | `bool` | return。 | 否 |
| `verify_password` | function | `services/auth.py` | 53 | `callable` | verify / password。 | 否 |
| `create_access_token` | function | `services/auth.py` | 70 | `callable` | create / access / 令牌。 | 否 |
| `return` | return value | `services/auth.py` | 70 | `str` | return。 | 否 |
| `user` | parameter | `services/auth.py` | 70 | `User` | 当前登录用户对象或用户快照。 | 否 |
| `expire_at` | local variable | `services/auth.py` | 84 | `computed expression` | expire / at。 | 否 |
| `payload` | local variable | `services/auth.py` | 85 | `dict` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `username` | dict field | `services/auth.py` | 87 | `Attribute` | 用户登录名或注册名。 | 否 |
| `role` | dict field | `services/auth.py` | 88 | `Attribute` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `decode_access_token` | function | `services/auth.py` | 94 | `callable` | decode / access / 令牌。 | 否 |
| `return` | return value | `services/auth.py` | 94 | `dict` | return。 | 否 |
| `token` | parameter | `services/auth.py` | 94 | `str` | 令牌。 | 否 |
| `register_user` | function | `services/auth.py` | 112 | `callable` | register / 用户。 | 否 |
| `session` | parameter | `services/auth.py` | 113 | `Session` | 会话。 | 否 |
| `username` | parameter | `services/auth.py` | 114 | `str` | 用户登录名或注册名。 | 否 |
| `password` | parameter | `services/auth.py` | 115 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `display_name` | parameter | `services/auth.py` | 116 | `str` | 展示 / 名称。 | 否 |
| `default_city` | parameter | `services/auth.py` | 117 | `str` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `requested_role` | parameter | `services/auth.py` | 118 | `str` | requested / 角色。 | 否 |
| `return` | return value | `services/auth.py` | 119 | `User` | return。 | 否 |
| `existing` | local variable | `services/auth.py` | 133 | `session.exec(select(User).where(User.username == username)).first(...)` | existing。 | 否 |
| `first_user` | local variable | `services/auth.py` | 137 | `bool expression` | first / 用户。 | 否 |
| `normalized_role` | local variable | `services/auth.py` | 138 | `conditional expression` | normalized / 角色。 | 否 |
| `resolved_role` | local variable | `services/auth.py` | 139 | `conditional expression` | resolved / 角色。 | 否 |
| `user` | local variable | `services/auth.py` | 142 | `User(...)` | 当前登录用户对象或用户快照。 | 否 |
| `authenticate_user` | function | `services/auth.py` | 155 | `callable` | authenticate / 用户。 | 否 |
| `password` | parameter | `services/auth.py` | 155 | `str` | 用户输入的明文密码，只应短暂用于校验或哈希。 | 否 |
| `return` | return value | `services/auth.py` | 155 | `User \| None` | return。 | 否 |
| `session` | parameter | `services/auth.py` | 155 | `Session` | 会话。 | 否 |
| `username` | parameter | `services/auth.py` | 155 | `str` | 用户登录名或注册名。 | 否 |
| `user` | local variable | `services/auth.py` | 169 | `session.exec(select(User).where(User.username == username)).first(...)` | 当前登录用户对象或用户快照。 | 否 |
| `resolve_user_from_token` | function | `services/auth.py` | 177 | `callable` | resolve / 用户 / from / 令牌。 | 否 |
| `return` | return value | `services/auth.py` | 177 | `User` | return。 | 否 |
| `session` | parameter | `services/auth.py` | 177 | `Session` | 会话。 | 否 |
| `token` | parameter | `services/auth.py` | 177 | `str` | 令牌。 | 否 |
| `payload` | local variable | `services/auth.py` | 192 | `decode_access_token(...)` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `exc` | exception | `services/auth.py` | 193 | `Exception` | exc。 | 否 |
| `user_id` | local variable | `services/auth.py` | 195 | `payload.get(...)` | 用户 / 标识。 | 否 |
| `user` | local variable | `services/auth.py` | 198 | `session.get(...)` | 当前登录用户对象或用户快照。 | 否 |
| `CacheService` | class | `services/cache.py` | 24 | `type/class` | 缓存 / service。 | 否 |
| `__init__` | function | `services/cache.py` | 27 | `callable` | init。 | 否 |
| `return` | return value | `services/cache.py` | 27 | `None` | return。 | 否 |
| `self.ttl_seconds` | instance field | `services/cache.py` | 41 | `int(...)` | 缓存过期秒数。 | 否 |
| `self.backend_name` | instance field | `services/cache.py` | 42 | `str` | 后端 / 名称。 | 否 |
| `self.client` | instance field | `services/cache.py` | 43 | `self._connect(...)` | 客户端。 | 否 |
| `_connect` | function | `services/cache.py` | 45 | `callable` | connect。 | 否 |
| `redis_url` | local variable | `services/cache.py` | 59 | `os.getenv(...)` | redis / 地址。 | 否 |
| `client` | local variable | `services/cache.py` | 61 | `redis.Redis.from_url(...)` | 客户端。 | 否 |
| `self.backend_name` | instance field | `services/cache.py` | 63 | `str` | 后端 / 名称。 | 否 |
| `_load_json` | function | `services/cache.py` | 69 | `callable` | load / JSON。 | 否 |
| `key` | parameter | `services/cache.py` | 69 | `str` | 键。 | 否 |
| `payload` | local variable | `services/cache.py` | 83 | `self.client.get(...)` | 接口响应、JWT 内容或中间数据载荷。 | 否 |
| `_save_json` | function | `services/cache.py` | 86 | `callable` | save / JSON。 | 否 |
| `key` | parameter | `services/cache.py` | 86 | `str` | 键。 | 否 |
| `return` | return value | `services/cache.py` | 86 | `None` | return。 | 否 |
| `value` | parameter | `services/cache.py` | 86 | `function argument` | 值。 | 否 |
| `conversation_id` | parameter | `services/cache.py` | 102 | `str` | 会话唯一标识。 | 可能 |
| `get_messages` | function | `services/cache.py` | 102 | `callable` | get / 消息集合。 | 可能 |
| `conversation_id` | parameter | `services/cache.py` | 118 | `str` | 会话唯一标识。 | 可能 |
| `messages` | parameter | `services/cache.py` | 118 | `function argument` | 一个会话的消息列表。 | 是 |
| `return` | return value | `services/cache.py` | 118 | `None` | return。 | 否 |
| `set_messages` | function | `services/cache.py` | 118 | `callable` | set / 消息集合。 | 可能 |
| `conversation_id` | parameter | `services/cache.py` | 134 | `str` | 会话唯一标识。 | 可能 |
| `invalidate_conversation` | function | `services/cache.py` | 134 | `callable` | invalidate / 会话。 | 可能 |
| `return` | return value | `services/cache.py` | 134 | `None` | return。 | 否 |
| `conversation_id` | parameter | `services/cache.py` | 150 | `str` | 会话唯一标识。 | 可能 |
| `return` | return value | `services/cache.py` | 150 | `None` | return。 | 否 |
| `set_tool_trace` | function | `services/cache.py` | 150 | `callable` | set / 工具 / 轨迹。 | 可能 |
| `tool_events` | parameter | `services/cache.py` | 150 | `function argument` | 本轮 Agent 的工具调用轨迹列表。 | 是 |
| `conversation_id` | parameter | `services/cache.py` | 166 | `str` | 会话唯一标识。 | 可能 |
| `get_tool_trace` | function | `services/cache.py` | 166 | `callable` | get / 工具 / 轨迹。 | 可能 |
| `DeviceDiagnosticService` | class | `services/device_diagnostic.py` | 20 | `type/class` | device / diagnostic / service。 | 否 |
| `ISSUE_NAMES` | class field | `services/device_diagnostic.py` | 23 | `dict` | issue / names。 | 否 |
| `ISSUE_KEYWORDS` | class field | `services/device_diagnostic.py` | 33 | `dict` | issue / keywords。 | 否 |
| `EVIDENCE_KEYWORDS` | class field | `services/device_diagnostic.py` | 42 | `dict` | evidence / keywords。 | 否 |
| `diagnose` | function | `services/device_diagnostic.py` | 52 | `callable` | diagnose。 | 否 |
| `query` | parameter | `services/device_diagnostic.py` | 52 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `report_result` | parameter | `services/device_diagnostic.py` | 52 | `dict[str, Any]` | 业务报表查询结果。 | 可能 |
| `return` | return value | `services/device_diagnostic.py` | 52 | `dict[str, Any]` | return。 | 否 |
| `record` | local variable | `services/device_diagnostic.py` | 67 | `BoolOp` | CSV 或数据库中的单条业务记录。 | 否 |
| `record_text` | local variable | `services/device_diagnostic.py` | 68 | `self._record_to_text(...)` | 记录 / 文本。 | 否 |
| `issue_type` | local variable | `services/device_diagnostic.py` | 69 | `self._classify_issue(...)` | 设备诊断内部问题类型。 | 可能 |
| `evidence` | local variable | `services/device_diagnostic.py` | 70 | `self._collect_evidence(...)` | 支撑诊断结论的证据列表。 | 可能 |
| `severity` | local variable | `services/device_diagnostic.py` | 71 | `self._estimate_severity(...)` | 设备问题严重程度，通常为 low、medium、high。 | 可能 |
| `likely_causes` | local variable | `services/device_diagnostic.py` | 72 | `self._likely_causes(...)` | likely / causes。 | 否 |
| `recommended_actions` | local variable | `services/device_diagnostic.py` | 73 | `self._recommended_actions(...)` | recommended / actions。 | 否 |
| `issue_type` | dict field | `services/device_diagnostic.py` | 75 | `Name` | 设备诊断内部问题类型。 | 可能 |
| `issue_name` | dict field | `services/device_diagnostic.py` | 76 | `self.ISSUE_NAMES.get(...)` | issue / 名称。 | 否 |
| `severity` | dict field | `services/device_diagnostic.py` | 77 | `Name` | 设备问题严重程度，通常为 low、medium、high。 | 可能 |
| `evidence` | dict field | `services/device_diagnostic.py` | 78 | `Name` | 支撑诊断结论的证据列表。 | 可能 |
| `record_summary` | dict field | `services/device_diagnostic.py` | 81 | `self._record_summary(...)` | 记录 / summary。 | 否 |
| `_record_to_text` | function | `services/device_diagnostic.py` | 84 | `callable` | 记录 / to / 文本。 | 否 |
| `record` | parameter | `services/device_diagnostic.py` | 84 | `dict[str, Any]` | CSV 或数据库中的单条业务记录。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 84 | `str` | return。 | 否 |
| `lines` | local variable | `services/device_diagnostic.py` | 98 | `list[str]` | lines。 | 否 |
| `key` | local helper | `services/device_diagnostic.py` | 99 | `iteration item` | 键。 | 否 |
| `value` | local helper | `services/device_diagnostic.py` | 99 | `iteration item` | 值。 | 否 |
| `normalized_value` | local variable | `services/device_diagnostic.py` | 102 | `self._normalize_metric_text(...)` | normalized / 值。 | 否 |
| `_normalize_metric_text` | function | `services/device_diagnostic.py` | 106 | `callable` | normalize / metric / 文本。 | 否 |
| `raw_value` | parameter | `services/device_diagnostic.py` | 106 | `Any` | raw / 值。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 106 | `str` | return。 | 否 |
| `_classify_issue` | function | `services/device_diagnostic.py` | 122 | `callable` | classify / issue。 | 否 |
| `query` | parameter | `services/device_diagnostic.py` | 122 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `record_text` | parameter | `services/device_diagnostic.py` | 122 | `str` | 记录 / 文本。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 122 | `str` | return。 | 否 |
| `issue_type` | local variable | `services/device_diagnostic.py` | 136 | `iteration item` | 设备诊断内部问题类型。 | 可能 |
| `keywords` | local variable | `services/device_diagnostic.py` | 136 | `iteration item` | keywords。 | 否 |
| `_collect_evidence` | function | `services/device_diagnostic.py` | 144 | `callable` | collect / evidence。 | 否 |
| `issue_type` | parameter | `services/device_diagnostic.py` | 144 | `str` | 设备诊断内部问题类型。 | 可能 |
| `record` | parameter | `services/device_diagnostic.py` | 144 | `dict[str, Any]` | CSV 或数据库中的单条业务记录。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 144 | `list[str]` | return。 | 否 |
| `keywords` | local variable | `services/device_diagnostic.py` | 158 | `self.EVIDENCE_KEYWORDS.get(...)` | keywords。 | 否 |
| `evidence` | local variable | `services/device_diagnostic.py` | 159 | `list[str]` | 支撑诊断结论的证据列表。 | 可能 |
| `field_name` | local variable | `services/device_diagnostic.py` | 160 | `iteration item` | field / 名称。 | 否 |
| `raw_value` | local variable | `services/device_diagnostic.py` | 160 | `iteration item` | raw / 值。 | 否 |
| `normalized_value` | local variable | `services/device_diagnostic.py` | 163 | `self._normalize_metric_text(...)` | normalized / 值。 | 否 |
| `line` | local helper | `services/device_diagnostic.py` | 164 | `iteration item` | line。 | 否 |
| `text` | local variable | `services/device_diagnostic.py` | 165 | `f'{field_name}: {line}'.strip(...)` | 文本。 | 否 |
| `_estimate_severity` | function | `services/device_diagnostic.py` | 172 | `callable` | estimate / severity。 | 否 |
| `evidence` | parameter | `services/device_diagnostic.py` | 172 | `list[str]` | 支撑诊断结论的证据列表。 | 可能 |
| `issue_type` | parameter | `services/device_diagnostic.py` | 172 | `str` | 设备诊断内部问题类型。 | 可能 |
| `record_text` | parameter | `services/device_diagnostic.py` | 172 | `str` | 记录 / 文本。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 172 | `str` | return。 | 否 |
| `combined_text` | local variable | `services/device_diagnostic.py` | 186 | `computed expression` | combined / 文本。 | 否 |
| `coverage` | local variable | `services/device_diagnostic.py` | 189 | `self._extract_percent(...)` | coverage。 | 否 |
| `auto_charge` | local variable | `services/device_diagnostic.py` | 190 | `self._extract_percent(...)` | auto / charge。 | 否 |
| `battery_decay` | local variable | `services/device_diagnostic.py` | 191 | `self._extract_percent(...)` | battery / decay。 | 否 |
| `low_life_percent` | local variable | `services/device_diagnostic.py` | 192 | `self._extract_min_percent_after_keywords(...)` | low / life / percent。 | 否 |
| `failure_count` | local variable | `services/device_diagnostic.py` | 193 | `self._extract_max_count(...)` | failure / count。 | 否 |
| `_extract_percent` | function | `services/device_diagnostic.py` | 220 | `callable` | extract / percent。 | 否 |
| `label` | parameter | `services/device_diagnostic.py` | 220 | `str` | label。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 220 | `int \| None` | return。 | 否 |
| `text` | parameter | `services/device_diagnostic.py` | 220 | `str` | 文本。 | 否 |
| `match` | local variable | `services/device_diagnostic.py` | 234 | `re.search(...)` | match。 | 否 |
| `_extract_min_percent_after_keywords` | function | `services/device_diagnostic.py` | 239 | `callable` | extract / min / percent / after / keywords。 | 否 |
| `keywords` | parameter | `services/device_diagnostic.py` | 239 | `tuple[str, ...]` | keywords。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 239 | `int \| None` | return。 | 否 |
| `text` | parameter | `services/device_diagnostic.py` | 239 | `str` | 文本。 | 否 |
| `values` | local variable | `services/device_diagnostic.py` | 253 | `list[int]` | values。 | 否 |
| `keyword` | local variable | `services/device_diagnostic.py` | 254 | `iteration item` | keyword。 | 否 |
| `match` | local variable | `services/device_diagnostic.py` | 255 | `iteration item` | match。 | 否 |
| `_extract_max_count` | function | `services/device_diagnostic.py` | 261 | `callable` | extract / max / count。 | 否 |
| `return` | return value | `services/device_diagnostic.py` | 261 | `int \| None` | return。 | 否 |
| `suffixes` | parameter | `services/device_diagnostic.py` | 261 | `tuple[str, ...]` | suffixes。 | 否 |
| `text` | parameter | `services/device_diagnostic.py` | 261 | `str` | 文本。 | 否 |
| `values` | local variable | `services/device_diagnostic.py` | 275 | `list[int]` | values。 | 否 |
| `suffix` | local variable | `services/device_diagnostic.py` | 276 | `iteration item` | suffix。 | 否 |
| `match` | local variable | `services/device_diagnostic.py` | 277 | `iteration item` | match。 | 否 |
| `_likely_causes` | function | `services/device_diagnostic.py` | 283 | `callable` | likely / causes。 | 否 |
| `issue_type` | parameter | `services/device_diagnostic.py` | 283 | `str` | 设备诊断内部问题类型。 | 可能 |
| `return` | return value | `services/device_diagnostic.py` | 283 | `list[str]` | return。 | 否 |
| `severity` | parameter | `services/device_diagnostic.py` | 283 | `str` | 设备问题严重程度，通常为 low、medium、high。 | 可能 |
| `causes_map` | local variable | `services/device_diagnostic.py` | 297 | `dict` | causes / map。 | 否 |
| `causes` | local variable | `services/device_diagnostic.py` | 306 | `list(...)` | causes。 | 否 |
| `_recommended_actions` | function | `services/device_diagnostic.py` | 311 | `callable` | recommended / actions。 | 否 |
| `issue_type` | parameter | `services/device_diagnostic.py` | 311 | `str` | 设备诊断内部问题类型。 | 可能 |
| `return` | return value | `services/device_diagnostic.py` | 311 | `list[str]` | return。 | 否 |
| `severity` | parameter | `services/device_diagnostic.py` | 311 | `str` | 设备问题严重程度，通常为 low、medium、high。 | 可能 |
| `actions_map` | local variable | `services/device_diagnostic.py` | 325 | `dict` | actions / map。 | 否 |
| `actions` | local variable | `services/device_diagnostic.py` | 334 | `list(...)` | actions。 | 否 |
| `_record_summary` | function | `services/device_diagnostic.py` | 339 | `callable` | 记录 / summary。 | 否 |
| `record` | parameter | `services/device_diagnostic.py` | 339 | `dict[str, Any]` | CSV 或数据库中的单条业务记录。 | 否 |
| `report_result` | parameter | `services/device_diagnostic.py` | 339 | `dict[str, Any]` | 业务报表查询结果。 | 可能 |
| `return` | return value | `services/device_diagnostic.py` | 339 | `dict[str, Any]` | return。 | 否 |
| `found` | dict field | `services/device_diagnostic.py` | 354 | `bool(...)` | found。 | 否 |
| `month` | dict field | `services/device_diagnostic.py` | 355 | `report_result.get(...)` | 业务报表查询月份，通常形如 YYYY-MM。 | 否 |
| `fallback_used` | dict field | `services/device_diagnostic.py` | 356 | `bool(...)` | fallback / used。 | 否 |
| `fallback_reason` | dict field | `services/device_diagnostic.py` | 357 | `report_result.get(...)` | fallback / reason。 | 否 |
| `WORKSPACE_ROOT` | module constant | `services/rag_tool.py` | 21 | `Subscript` | 外层工作区根目录，用于修正 import 搜索路径。 | 否 |
| `RagToolService` | class | `services/rag_tool.py` | 29 | `type/class` | rag / 工具 / service。 | 可能 |
| `__init__` | function | `services/rag_tool.py` | 32 | `callable` | init。 | 否 |
| `return` | return value | `services/rag_tool.py` | 32 | `None` | return。 | 否 |
| `self.rag` | instance field | `services/rag_tool.py` | 46 | `get_rag_service(...)` | rag。 | 否 |
| `knowledge_search` | function | `services/rag_tool.py` | 48 | `callable` | 知识库 / search。 | 否 |
| `query` | parameter | `services/rag_tool.py` | 48 | `str` | 用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。 | 是 |
| `return` | return value | `services/rag_tool.py` | 48 | `dict[str, Any]` | return。 | 否 |
| `session_id` | parameter | `services/rag_tool.py` | 48 | `str` | RAG 或业务会话标识。 | 可能 |
| `files` | parameter | `services/rag_tool.py` | 64 | `Sequence[Any]` | files。 | 否 |
| `ingest_uploads` | function | `services/rag_tool.py` | 64 | `callable` | ingest / uploads。 | 否 |
| `return` | return value | `services/rag_tool.py` | 64 | `dict[str, Any]` | return。 | 否 |
| `delete_file` | function | `services/rag_tool.py` | 80 | `callable` | delete / 文件。 | 否 |
| `file_id` | parameter | `services/rag_tool.py` | 80 | `str` | 文件 / 标识。 | 否 |
| `return` | return value | `services/rag_tool.py` | 80 | `dict[str, Any]` | return。 | 否 |
| `knowledge_summary` | function | `services/rag_tool.py` | 96 | `callable` | 知识库 / summary。 | 否 |
| `return` | return value | `services/rag_tool.py` | 96 | `dict[str, Any]` | return。 | 否 |
| `ROOT_DIR` | module constant | `storage/database.py` | 26 | `Subscript` | 当前平台项目根目录。 | 否 |
| `STORAGE_DIR` | module constant | `storage/database.py` | 27 | `computed expression` | 存储 / 目录。 | 否 |
| `DB_PATH` | module constant | `storage/database.py` | 29 | `computed expression` | SQLite 数据库文件路径。 | 否 |
| `return` | return value | `storage/database.py` | 32 | `str` | return。 | 否 |
| `utc_now` | function | `storage/database.py` | 32 | `callable` | utc / now。 | 否 |
| `User` | class | `storage/database.py` | 50 | `type/class` | 用户。 | 否 |
| `id` | database field | `storage/database.py` | 53 | `Optional[int]` | 标识。 | 否 |
| `username` | database field | `storage/database.py` | 54 | `str` | 用户登录名或注册名。 | 否 |
| `password_hash` | database field | `storage/database.py` | 55 | `str` | password / hash。 | 否 |
| `role` | database field | `storage/database.py` | 56 | `str` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `display_name` | database field | `storage/database.py` | 57 | `str` | 展示 / 名称。 | 否 |
| `default_city` | database field | `storage/database.py` | 58 | `str` | 用户默认城市，天气工具没有显式 city 时使用。 | 否 |
| `created_at` | database field | `storage/database.py` | 59 | `str` | 创建时间字段，通常使用 UTC ISO 字符串。 | 否 |
| `Conversation` | class | `storage/database.py` | 63 | `type/class` | 会话。 | 可能 |
| `id` | database field | `storage/database.py` | 66 | `str` | 标识。 | 否 |
| `user_id` | database field | `storage/database.py` | 67 | `int` | 用户 / 标识。 | 否 |
| `title` | database field | `storage/database.py` | 68 | `str` | title。 | 否 |
| `created_at` | database field | `storage/database.py` | 69 | `str` | 创建时间字段，通常使用 UTC ISO 字符串。 | 否 |
| `updated_at` | database field | `storage/database.py` | 70 | `str` | 更新时间字段，用于会话列表排序或状态刷新。 | 否 |
| `Message` | class | `storage/database.py` | 74 | `type/class` | 消息。 | 可能 |
| `id` | database field | `storage/database.py` | 77 | `Optional[int]` | 标识。 | 否 |
| `conversation_id` | database field | `storage/database.py` | 78 | `str` | 会话唯一标识。 | 可能 |
| `role` | database field | `storage/database.py` | 79 | `str` | 用户角色或消息角色，例如 admin/user、user/assistant。 | 否 |
| `content` | database field | `storage/database.py` | 80 | `str` | 消息正文、模型文本或响应内容。 | 否 |
| `tool_trace_json` | database field | `storage/database.py` | 81 | `str` | 数据库中保存工具轨迹的 JSON 字符串字段。 | 可能 |
| `created_at` | database field | `storage/database.py` | 82 | `str` | 创建时间字段，通常使用 UTC ISO 字符串。 | 否 |
| `engine` | module variable | `storage/database.py` | 86 | `create_engine(...)` | 数据库引擎。 | 否 |
| `init_db` | function | `storage/database.py` | 92 | `callable` | init / 数据库。 | 否 |
| `return` | return value | `storage/database.py` | 92 | `None` | return。 | 否 |
| `get_session` | function | `storage/database.py` | 109 | `callable` | get / 会话。 | 否 |
| `session` | local variable | `storage/database.py` | 123 | `context manager value` | 会话。 | 否 |
