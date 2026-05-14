#!/usr/bin/env python3
"""Build a variable atlas for resume_agent_platform from scratch.

This script deliberately does not import or reuse any previous atlas generator.
It scans the real platform source tree with Python's AST and emits:

- docs/variable_atlas/index.html
- docs/variable_atlas/variable_atlas.docx
- docs/variable_atlas/variable_atlas.md
- docs/variable_atlas/variables.json
"""

from __future__ import annotations

import ast
import html
import json
import re
import textwrap
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "docs" / "variable_atlas"
SCAN_DIRS = ("backend", "frontend", "services", "storage")
IGNORE_PARTS = {"__pycache__", ".pytest_cache", ".venv", "docs", "tools"}

SENSITIVE_HINTS = (
    "access_token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "jwt",
    "password",
    "password_hash",
    "secret",
    "session",
    "token",
)

MODEL_HINTS = (
    "agent",
    "arguments",
    "chunk",
    "conversation",
    "final_prompt",
    "history",
    "message",
    "messages",
    "model",
    "observation",
    "plan",
    "planner_prompt",
    "prompt",
    "query",
    "response",
    "scratchpad",
    "state_holder",
    "tool",
    "tool_events",
    "tool_name",
)

CONFIG_HINTS = ("base", "config", "dir", "env", "host", "model", "path", "port", "root", "ttl", "url")

DICT_FIELD_NAMES = {
    "access_token",
    "answer",
    "arguments",
    "cache_backend",
    "content",
    "conversation_id",
    "created_at",
    "current_user",
    "data",
    "default_city",
    "display_name",
    "error",
    "event",
    "evidence",
    "fallback_reason",
    "fallback_used",
    "file_id",
    "found",
    "id",
    "input",
    "issue_name",
    "issue_type",
    "items",
    "message",
    "month",
    "observation",
    "output",
    "password",
    "query",
    "reason",
    "record",
    "record_summary",
    "role",
    "severity",
    "sources",
    "status",
    "tool_events",
    "tool_name",
    "tool_trace",
    "tool_trace_json",
    "type",
    "updated_at",
    "user",
    "user_id",
    "username",
}


CORE_VARIABLES: dict[str, dict[str, str]] = {
    "query": {
        "meaning": "用户本轮输入的问题文本，是 Agent 规划、检索和最终回答的起点。",
        "role": "驱动工具选择、知识库检索和最终回答生成。",
        "created": "由前端聊天输入或后端 ChatRequest.message 传入。",
        "changes": "单轮请求内保持不变；下一轮聊天会产生新的 query。",
        "consumed": "被 _fallback_plan、_plan_next_step、knowledge_search、device_diagnostic_lookup 和 final_prompt 使用。",
        "model": "是",
        "model_lifecycle": "进入 planner_prompt 和 final_prompt，作为模型理解用户意图的核心文本。",
    },
    "history_text": {
        "meaning": "最近若干条历史消息拼接成的文本上下文。",
        "role": "帮助规划器和最终回答理解会话前文。",
        "created": "stream() 从 history_messages 的最后 8 条消息拼接生成。",
        "changes": "单次 stream 内生成一次；新消息持久化后，下轮请求的历史会更新。",
        "consumed": "进入 planner_prompt 和 final_prompt。",
        "model": "是",
        "model_lifecycle": "作为模型上下文的一部分，影响下一步工具计划和自然语言回答。",
    },
    "plan": {
        "meaning": "Agent 下一步动作计划，通常是调用工具或进入最终回答。",
        "role": "连接规划阶段和执行阶段，决定 tool_name、arguments 与 reason。",
        "created": "由 _plan_next_step() 返回，优先来自规则兜底，必要时来自模型 JSON。",
        "changes": "工具循环每轮重新生成；执行工具后会根据 tool_events 再规划下一步。",
        "consumed": "stream() 读取 plan['type']、plan['tool_name']、plan['arguments'] 和 plan['reason']。",
        "model": "是",
        "model_lifecycle": "模型可生成 plan JSON；运行时解析后执行，再把结果沉淀为 tool_events。",
    },
    "tool_name": {
        "meaning": "工具名称字符串，表示 Agent 本轮计划调用哪个工具。",
        "role": "作为工具分发键，把规划结果路由到真实 Python 方法。",
        "created": "从 plan 字典读取并清理空白得到。",
        "changes": "每轮工具调用可能不同；一次具体工具调用内应保持稳定。",
        "consumed": "_dispatch_tool()、_tool_observation_to_text()、tool_events、日志和前端工具轨迹使用它。",
        "model": "是",
        "model_lifecycle": "模型或规则生成 tool_name，执行后写入 tool_events，后续规划用它避免重复调用。",
    },
    "arguments": {
        "meaning": "工具调用参数字典，例如城市、月份、查询文本。",
        "role": "承载工具执行所需输入，但敏感上下文由后端补齐。",
        "created": "从 plan['arguments'] 读取，缺失时回退为空字典。",
        "changes": "不同 tool_name 会使用不同参数形状；单次工具执行前固定。",
        "consumed": "_dispatch_tool() 根据工具类型读取 query、month、city 等字段。",
        "model": "是",
        "model_lifecycle": "作为工具计划的一部分可能由模型生成，执行后被记录到 tool_events。",
    },
    "observation_payload": {
        "meaning": "工具执行后的原始结构化返回值。",
        "role": "保存工具真实结果，是最终回答和调试轨迹的依据。",
        "created": "_dispatch_tool() 调用具体工具函数后返回。",
        "changes": "随工具类型变化，可能是天气、报表、诊断或 RAG 结果。",
        "consumed": "_tool_observation_to_text() 将其压缩成模型可读文本。",
        "model": "可能",
        "model_lifecycle": "原始 payload 不一定完整进入模型，通常会先被压缩为 observation_text。",
    },
    "observation_text": {
        "meaning": "工具结果压缩后的文本表示。",
        "role": "控制工具观察进入 prompt 的长度和可读性。",
        "created": "_tool_observation_to_text(tool_name, observation_payload) 生成。",
        "changes": "知识库结果会只保留 answer 和 sources 摘要；其他工具结果转 JSON。",
        "consumed": "写入 tool_events['observation']，后续进入 planner scratchpad 和 final_prompt。",
        "model": "是",
        "model_lifecycle": "作为工具观察进入模型上下文，帮助模型继续规划或生成最终答复。",
    },
    "tool_events": {
        "meaning": "本轮 Agent 的工具调用轨迹列表。",
        "role": "串联规划、工具执行、前端展示、缓存和最终回答。",
        "created": "stream() 开始时初始化为空列表，并写入 state_holder。",
        "changes": "每次工具执行后 append 一条包含 tool_name、arguments、reason、observation、created_at 的事件。",
        "consumed": "前端 SSE、cache_service.set_tool_trace()、final_prompt、done 事件和接口持久化流程使用它。",
        "model": "是",
        "model_lifecycle": "由运行时持续追加，随后作为工具观察进入 final_prompt，也给下一轮规划判断已调用工具。",
    },
    "state_holder": {
        "meaning": "后端传入 stream() 的可变状态容器。",
        "role": "在流式生成结束后，把完整 answer 和 tool_events 交回接口层持久化。",
        "created": "backend/app.py 在调用 agent_runtime.stream() 前创建普通 dict。",
        "changes": "stream() 初始化 answer/tool_events；模型流式输出时持续累加 answer。",
        "consumed": "chat_stream() 的 finally 块读取它保存助手消息和工具轨迹。",
        "model": "可能",
        "model_lifecycle": "本身不进入模型，但其中的 answer 来自模型输出，tool_events 会进入 final_prompt。",
    },
    "final_prompt": {
        "meaning": "最终回答阶段发给聊天模型的完整提示词。",
        "role": "汇总当前用户、历史对话、用户问题和工具观察，约束最终答复格式。",
        "created": "stream() 完成工具循环后用 f-string 构造。",
        "changes": "每轮请求重新生成，内容随 user、history_text、query 和 tool_events 改变。",
        "consumed": "self.chat_model.stream(final_prompt) 使用它生成最终回答。",
        "model": "是",
        "model_lifecycle": "作为最终模型调用的直接输入，生成 token 流并累积进 state_holder['answer']。",
    },
    "planner_prompt": {
        "meaning": "规划阶段发给模型的 ReAct 风格提示词。",
        "role": "要求模型只返回下一步 JSON 计划。",
        "created": "_plan_next_step() 在规则认为可收尾时构造。",
        "changes": "随用户、历史、query 和 scratchpad 更新。",
        "consumed": "self.chat_model.invoke(planner_prompt) 使用它生成 plan 候选。",
        "model": "是",
        "model_lifecycle": "进入模型后返回 JSON 文本，再由 safe_json_load 解析为 plan。",
    },
    "scratchpad": {
        "meaning": "已有工具观察压缩成的中间记录。",
        "role": "让规划模型知道已经调用过哪些工具、参数和结果。",
        "created": "_plan_next_step() 从 tool_events 拼接生成。",
        "changes": "每新增一条 tool_events，下一轮 scratchpad 就会多一条观察。",
        "consumed": "进入 planner_prompt。",
        "model": "是",
        "model_lifecycle": "作为 ReAct 中间状态进入模型，影响是否继续调用工具。",
    },
    "response": {
        "meaning": "模型或 HTTP 请求返回对象。",
        "role": "承载外部调用结果，需要根据来源解析 content、JSON 或状态码。",
        "created": "由 chat_model.invoke()、requests.get/post/delete() 等调用返回。",
        "changes": "每次外部调用生成新的 response。",
        "consumed": "chunk_to_text()、response.json()、response.ok 等逻辑读取。",
        "model": "可能",
        "model_lifecycle": "如果来自模型调用，content 会被解析为 plan 或自然语言；如果来自 HTTP，则只在前端本地处理。",
    },
    "chunk": {
        "meaning": "模型流式输出的一段内容。",
        "role": "把完整回答拆成可实时推送的 token 事件。",
        "created": "self.chat_model.stream(final_prompt) 迭代产生。",
        "changes": "流式生成过程中不断出现新 chunk。",
        "consumed": "chunk_to_text() 转成 text 后累加进 state_holder['answer'] 并 yield 给前端。",
        "model": "是",
        "model_lifecycle": "来自模型输出流，是最终回答从模型到前端的最小传输单元。",
    },
    "access_token": {
        "meaning": "登录成功后返回给前端的 JWT Bearer Token。",
        "role": "证明当前用户身份，后续接口请求会放入 Authorization 头。",
        "created": "create_access_token(user) 生成，登录接口返回给前端。",
        "changes": "登录时刷新；过期或重新登录后更换。",
        "consumed": "frontend.auth_headers()、FastAPI HTTPBearer、resolve_user_from_token() 使用。",
        "model": "否",
        "model_lifecycle": "认证凭据不应进入模型上下文、日志或前端工具轨迹。",
    },
    "current_user": {
        "meaning": "前端保存的当前用户信息快照。",
        "role": "控制页面展示和管理员功能入口。",
        "created": "登录成功后从后端 payload['user'] 写入 st.session_state。",
        "changes": "登录、退出或重新注册登录后更新。",
        "consumed": "前端侧边栏、权限展示和交互流程读取。",
        "model": "可能",
        "model_lifecycle": "后端 user 快照会进入 Agent prompt；前端 current_user 本身不直接进入模型。",
    },
    "conversation_id": {
        "meaning": "会话唯一标识。",
        "role": "把消息、缓存、工具轨迹和 RAG 会话上下文串起来。",
        "created": "创建会话接口生成 conv- 前缀 ID，前端保存到 session_state。",
        "changes": "用户切换会话或新建会话时变化。",
        "consumed": "消息接口、chat stream、缓存 key、RAG session_id 前缀和数据库 Message 使用。",
        "model": "可能",
        "model_lifecycle": "作为元数据可能进入 prompt 的当前用户上下文，但主要用于后端状态关联。",
    },
    "messages": {
        "meaning": "一个会话的消息列表。",
        "role": "用于前端渲染历史气泡，也为 Agent 生成 history_text 提供来源。",
        "created": "从缓存或 Message 表加载并序列化生成。",
        "changes": "每追加用户/助手消息后缓存失效，下次重新加载。",
        "consumed": "frontend.render_chat()、backend.load_conversation_messages()、AgentRuntime.stream() 使用。",
        "model": "是",
        "model_lifecycle": "最近消息会被压缩为 history_text 进入模型上下文。",
    },
    "tool_trace_json": {
        "meaning": "数据库中保存工具轨迹的 JSON 字符串字段。",
        "role": "让历史助手消息可以带回当时的工具调用过程。",
        "created": "append_message() 将 tool_trace 列表 json.dumps 后写入 Message。",
        "changes": "每条助手消息保存时确定；历史消息读取时反序列化为 tool_trace。",
        "consumed": "serialize_message() 读取并解析。",
        "model": "可能",
        "model_lifecycle": "历史工具轨迹通常用于前端展示；若后续作为 history_messages 回传，可能间接影响上下文。",
    },
    "report_result": {
        "meaning": "业务报表查询结果。",
        "role": "为设备诊断提供用户月度数据证据。",
        "created": "_business_report_lookup() 或 _latest_business_report_lookup() 返回。",
        "changes": "指定月份未命中时，诊断工具会尝试替换为最新月份报表。",
        "consumed": "DeviceDiagnosticService.diagnose() 读取 record、month 和 fallback 信息。",
        "model": "可能",
        "model_lifecycle": "诊断结果会进入 tool_events；原始 report_result 通常不完整进入模型。",
    },
    "issue_type": {
        "meaning": "设备诊断内部问题类型。",
        "role": "决定证据提取、严重程度判断、可能原因和建议动作。",
        "created": "_classify_issue() 根据 query 和报表文本生成。",
        "changes": "每次诊断重新判断；单次诊断内固定。",
        "consumed": "_collect_evidence()、_estimate_severity()、_likely_causes()、_recommended_actions() 使用。",
        "model": "可能",
        "model_lifecycle": "作为诊断结果字段进入工具观察，模型据此组织最终回答。",
    },
    "severity": {
        "meaning": "设备问题严重程度，通常为 low、medium、high。",
        "role": "决定最终回答的风险表达和处理优先级。",
        "created": "_estimate_severity() 根据报表数字和风险词生成。",
        "changes": "随覆盖率、失败次数、耗材寿命、电池衰减等证据变化。",
        "consumed": "诊断结果、建议动作和最终回答使用。",
        "model": "可能",
        "model_lifecycle": "作为工具观察进入模型，影响回答语气和行动建议。",
    },
    "evidence": {
        "meaning": "支撑诊断结论的证据列表。",
        "role": "让诊断结果可解释，避免模型凭空下结论。",
        "created": "_collect_evidence() 从报表字段中提取。",
        "changes": "按 issue_type 选择关键词，最多保留 6 条关键证据。",
        "consumed": "_estimate_severity() 和最终诊断结果使用。",
        "model": "可能",
        "model_lifecycle": "作为工具观察进入模型，帮助最终回答引用依据。",
    },
    "session_id": {
        "meaning": "RAG 或业务会话标识。",
        "role": "区分不同用户/会话的知识库问答历史。",
        "created": "Agent 平台将 conversation_id 传给 RagToolService，并加 agent- 前缀。",
        "changes": "随会话切换而变化。",
        "consumed": "resume_rag 底层 answer(query, session_id=...) 使用。",
        "model": "可能",
        "model_lifecycle": "主要用于 RAG 服务状态关联，不应作为用户可见内容暴露。",
    },
    "ttl_seconds": {
        "meaning": "缓存过期秒数。",
        "role": "控制消息缓存和工具轨迹缓存存活时间。",
        "created": "CacheService.__init__ 从 CACHE_TTL_SECONDS 环境变量读取。",
        "changes": "进程启动时确定；修改环境变量需重启服务生效。",
        "consumed": "_save_json() 调用 setex 时使用。",
        "model": "否",
        "model_lifecycle": "缓存配置不进入模型，只影响运行时数据保留时间。",
    },
}


CORE_GROUPS: list[dict[str, Any]] = [
    {
        "id": "agent-main",
        "title": "Agent 主链路",
        "description": "从用户输入到工具计划，再到工具事件沉淀的主变量。",
        "variables": ["query", "plan", "tool_name", "arguments", "tool_events"],
    },
    {
        "id": "model-context",
        "title": "模型上下文变化",
        "description": "这些变量会把工具观察、历史和最终要求改写成模型可读上下文。",
        "variables": ["scratchpad", "planner_prompt", "observation_text", "final_prompt", "chunk"],
    },
    {
        "id": "frontend-persistence",
        "title": "前后端与持久化",
        "description": "这些变量把一次流式回答串到前端、缓存和数据库里。",
        "variables": ["conversation_id", "state_holder", "messages", "tool_trace_json"],
    },
    {
        "id": "diagnostic-rag",
        "title": "诊断与 RAG",
        "description": "这些变量承载诊断证据、严重程度和知识库会话上下文。",
        "variables": ["report_result", "issue_type", "severity", "evidence", "session_id"],
    },
]


CORE_DETAILS: dict[str, dict[str, Any]] = {
    "query": {
        "shape_notes": "普通字符串。它通常来自前端聊天输入，后端以 ChatRequest.message 接收，再作为 AgentRuntime.stream(query=...) 的参数传入。",
        "example_block": 'query = "上海今天比较潮，扫地机器人拖地后需要注意什么？"',
        "model_stage_flow": [
            {"stage": "前端输入", "shape": 'prompt = "..."', "detail": "用户在 Streamlit 聊天输入框提交文本。"},
            {"stage": "请求体", "shape": '{"conversation_id": "conv-123", "message": query}', "detail": "前端把它放入 /api/chat/stream 的 message 字段。"},
            {"stage": "后端路由", "shape": "payload.message", "detail": "FastAPI/Pydantic 校验后转成 ChatRequest.message。"},
            {"stage": "Agent 入参", "shape": "stream(..., query=payload.message, ...)", "detail": "query 成为规划和最终回答的核心输入。"},
            {"stage": "模型上下文", "shape": "用户问题：\\n{query}", "detail": "query 被写进 planner_prompt 和 final_prompt。"},
        ],
    },
    "plan": {
        "shape_notes": "字典。核心字段是 type；当 type=tool 时包含 tool_name、arguments、reason；当 type=final 时包含 answer。",
        "example_block": textwrap.dedent(
            """
            plan = {
                "type": "tool",
                "tool_name": "weather_lookup",
                "arguments": {"city": "上海"},
                "reason": "天气相关问题需要先拿城市天气信息。",
            }
            """
        ).strip(),
        "model_stage_flow": [
            {"stage": "规则规划", "shape": "heuristic_plan = self._fallback_plan(...)", "detail": "优先由确定性规则生成，避免模型不稳定导致工具链路断掉。"},
            {"stage": "模型规划", "shape": 'parsed = safe_json_load(content, {})', "detail": "规则认为可收尾时，模型可返回 JSON 计划。"},
            {"stage": "执行判断", "shape": 'if plan.get("type") == "final": break', "detail": "type 决定继续调工具还是进入最终回答。"},
            {"stage": "工具拆解", "shape": 'tool_name = str(plan.get("tool_name", "")).strip()', "detail": "tool plan 被拆成 tool_name、arguments、reason。"},
            {"stage": "事件沉淀", "shape": "tool_events.append(event)", "detail": "plan 的工具名和参数进入工具事件。"},
        ],
    },
    "tool_name": {
        "shape_notes": "字符串。它不是函数本身，而是 _dispatch_tool() 用来选择真实 Python 工具方法的路由键。",
        "example_block": textwrap.dedent(
            """
            plan = {
                "type": "tool",
                "tool_name": "weather_lookup",
                "arguments": {"city": "上海"},
            }

            tool_name = str(plan.get("tool_name", "")).strip()
            """
        ).strip(),
        "model_stage_flow": [
            {"stage": "计划里", "shape": 'plan["tool_name"] = "weather_lookup"', "detail": "由规则或模型规划生成。"},
            {"stage": "运行时变量", "shape": 'tool_name = "weather_lookup"', "detail": "stream() 从 plan 中取出并清理空白。"},
            {"stage": "工具分发", "shape": 'if tool_name == "weather_lookup": ...', "detail": "_dispatch_tool() 根据它调用真实函数。"},
            {"stage": "观察压缩", "shape": "_tool_observation_to_text(tool_name, payload)", "detail": "不同工具名会触发不同压缩规则，例如 knowledge_search 单独摘要 sources。"},
            {"stage": "事件字段", "shape": 'event["tool_name"] = tool_name', "detail": "工具名被保存在 tool_events 中，供前端展示和后续规划去重。"},
        ],
    },
    "arguments": {
        "shape_notes": "字典。不同工具的参数不同；后端仍会用登录态补齐 user_id 等敏感上下文，避免前端伪造。",
        "example_block": textwrap.dedent(
            """
            arguments = {
                "query": "扫地机器人总是回充失败，帮我诊断一下",
                "month": "2026-05",
            }
            """
        ).strip(),
        "model_stage_flow": [
            {"stage": "计划字段", "shape": 'plan["arguments"]', "detail": "由规则或模型给出工具所需参数。"},
            {"stage": "兜底清洗", "shape": "arguments = plan.get('arguments', {}) or {}", "detail": "缺失或 None 时回退为空字典。"},
            {"stage": "分发读取", "shape": 'arguments.get("query", "")', "detail": "_dispatch_tool() 按工具类型读取需要的字段。"},
            {"stage": "安全补齐", "shape": 'user_id=user["id"]', "detail": "用户 ID 等敏感上下文来自后端 user，不从 arguments 信任前端。"},
            {"stage": "事件记录", "shape": 'event["arguments"] = arguments', "detail": "实际调用参数进入 tool_events，便于排查。"},
        ],
    },
    "tool_events": {
        "shape_notes": "列表，元素是工具事件字典。每个事件至少包含 tool_name、arguments、reason、observation、created_at。observation 是字符串，通常是工具 payload 的 JSON 文本。",
        "example_block": textwrap.dedent(
            '''
            tool_events = [
                {
                    "tool_name": "user_context_lookup",
                    "arguments": {},
                    "reason": "设备诊断前先确定当前用户和会话上下文。",
                    "observation": "{\\"user_id\\": 1, \\"username\\": \\"demo\\", \\"default_city\\": \\"上海\\", ...}",
                    "created_at": "2026-05-15T02:07:38Z",
                },
                {
                    "tool_name": "weather_lookup",
                    "arguments": {"city": "上海"},
                    "reason": "先拿城市天气信息。",
                    "observation": "{\\"city\\": \\"上海\\", \\"天气\\": \\"多云\\", \\"湿度\\": \\"70%\\", ...}",
                    "created_at": "2026-05-15T02:07:40Z",
                },
            ]
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "初始化", "shape": "tool_events = []", "detail": "stream() 一开始创建空列表，并写进 state_holder['tool_events']。"},
            {"stage": "第一次工具后", "shape": '[{"tool_name": "user_context_lookup", ...}]', "detail": "用户上下文工具执行后 append 第一条事件。"},
            {"stage": "第二次工具后", "shape": '[{"tool_name": "user_context_lookup", ...}, {"tool_name": "weather_lookup", ...}]', "detail": "天气、诊断、报表或知识库工具继续追加事件。"},
            {"stage": "规划 scratchpad", "shape": '工具=weather_lookup | 参数={"city": "上海"} | 观察={...}', "detail": "_plan_next_step() 把列表压缩成多行文本，给规划模型判断下一步。"},
            {"stage": "最终 prompt", "shape": "json.dumps(tool_events, ensure_ascii=False, indent=2)", "detail": "完整工具轨迹作为 JSON 片段进入 final_prompt。"},
            {"stage": "SSE 前端", "shape": 'yield {"event": "tool", "data": event}', "detail": "每条工具事件实时推给前端，前端 append 到自己的 tool_events。"},
            {"stage": "缓存/持久化", "shape": "set_tool_trace(conversation_id, tool_events)", "detail": "流结束后写缓存；接口 finally 把它作为 tool_trace 保存。"},
            {"stage": "数据库字段", "shape": "tool_trace_json=json.dumps(tool_trace or [])", "detail": "Message 表中保存为 JSON 字符串。"},
            {"stage": "历史还原", "shape": 'message["tool_trace"] = json.loads(tool_trace_json)', "detail": "读取历史消息时重新变回列表，前端以 JSON 代码块展示。"},
        ],
    },
    "observation_payload": {
        "shape_notes": "工具执行后的原始结构化对象，通常是 dict。它比 observation_text 更完整，可能包含业务报表、诊断字段、天气字段或 RAG sources。",
        "example_block": textwrap.dedent(
            '''
            observation_payload = {
                "city": "上海",
                "天气": "多云",
                "温度": "22℃",
                "湿度": "70%",
                "建议": "湿度较高，拖地后保持通风，回充前擦干充电触点。",
            }
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "工具分发", "shape": "payload = self._dispatch_tool(tool_name, arguments, user, session_id)", "detail": "真实工具函数返回结构化结果。"},
            {"stage": "工具差异", "shape": "weather/report/diagnostic/rag dict", "detail": "不同 tool_name 返回不同字段形状。"},
            {"stage": "文本压缩", "shape": "observation_text = _tool_observation_to_text(tool_name, payload)", "detail": "原始对象被压成模型和前端可读的短文本。"},
            {"stage": "事件记录", "shape": 'event["observation"] = observation_text[:1000]', "detail": "tool_events 保存的是压缩后的字符串，不是完整 payload。"},
            {"stage": "最终回答", "shape": "final_prompt 中的 observation 字段", "detail": "模型通常看到压缩后的观察，而不是完整原始对象。"},
        ],
    },
    "observation_text": {
        "shape_notes": "字符串。它是 observation_payload 的模型可读压缩版；普通工具完整转 JSON，knowledge_search 只保留 answer/sources 摘要。",
        "example_block": textwrap.dedent(
            '''
            observation_payload = {
                "city": "上海",
                "天气": "多云",
                "温度": "22℃",
                "湿度": "70%",
                "建议": "注意拖地后及时回充和通风",
            }

            observation_text = json.dumps(observation_payload, ensure_ascii=False)
            event["observation"] = observation_text[:1000]
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "工具返回", "shape": "observation_payload = {...}", "detail": "真实工具返回结构化 dict。"},
            {"stage": "压缩转换", "shape": "json.dumps(payload, ensure_ascii=False)", "detail": "转换成中文可读 JSON 字符串。"},
            {"stage": "事件截断", "shape": 'event["observation"] = observation_text[:1000]', "detail": "避免前端和 prompt 被超长工具结果撑爆。"},
            {"stage": "规划上下文", "shape": "scratchpad 中的 观察=...", "detail": "下一轮规划模型看到的是 observation 字符串摘要。"},
            {"stage": "最终上下文", "shape": "tool_events JSON 中的 observation 字段", "detail": "最终回答模型根据它组织自然语言答复。"},
        ],
    },
    "scratchpad": {
        "shape_notes": "字符串。它由 tool_events 列表压平成多行文本，是 ReAct 中间观察记录。",
        "example_block": textwrap.dedent(
            '''
            scratchpad = """
            工具=user_context_lookup | 参数={} | 观察={"user_id": 1, ...}
            工具=weather_lookup | 参数={"city": "上海"} | 观察={"city": "上海", ...}
            """
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "来源", "shape": "for event in tool_events", "detail": "遍历已执行工具事件。"},
            {"stage": "压平成文本", "shape": "工具=... | 参数=... | 观察=...", "detail": "每条事件变成一行，方便模型读。"},
            {"stage": "空值兜底", "shape": '"暂无工具观察。"', "detail": "没有工具事件时给规划模型明确占位。"},
            {"stage": "进入 planner", "shape": "已有观察：\\n{scratchpad}", "detail": "作为 planner_prompt 的一部分影响下一步计划。"},
        ],
    },
    "planner_prompt": {
        "shape_notes": "长字符串。包含工具清单、返回 JSON 格式要求、当前用户、历史对话、用户问题和 scratchpad。",
        "example_block": textwrap.dedent(
            '''
            planner_prompt = f"""
            你是一个 ReAct 风格的客服 Agent。每一轮只能返回一个 JSON...

            当前用户：
            {json.dumps(user, ensure_ascii=False)}

            用户问题：
            {query}

            已有观察：
            {scratchpad}
            """
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "规则先行", "shape": "heuristic_plan = _fallback_plan(...)", "detail": "只有规则认为可收尾时才询问模型。"},
            {"stage": "组装 prompt", "shape": "planner_prompt = f'''...'''", "detail": "把用户、历史、问题和工具观察放入规划提示词。"},
            {"stage": "模型调用", "shape": "response = self.chat_model.invoke(planner_prompt)", "detail": "模型应返回 tool/final JSON。"},
            {"stage": "解析计划", "shape": "parsed = safe_json_load(content, {})", "detail": "把模型文本转回 plan 字典。"},
        ],
    },
    "final_prompt": {
        "shape_notes": "长字符串。它是最终回答模型的完整输入，包含当前用户、历史对话、用户问题、tool_events JSON 和回答要求。",
        "example_block": textwrap.dedent(
            '''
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
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "工具循环结束", "shape": "tool_events 已经包含所有观察", "detail": "最多 4 轮工具调用后进入最终回答阶段。"},
            {"stage": "JSON 化观察", "shape": "json.dumps(tool_events, indent=2)", "detail": "工具列表不再是 Python 对象，而是 prompt 里的 JSON 文本。"},
            {"stage": "模型流式输出", "shape": "for chunk in self.chat_model.stream(final_prompt)", "detail": "模型按 chunk 逐段生成回答。"},
            {"stage": "状态累加", "shape": "state_holder['answer'] += text", "detail": "最终答复逐段进入后端状态容器。"},
            {"stage": "前端 token", "shape": 'yield {"event": "token", "data": {"content": text}}', "detail": "前端实时看到 Markdown 回答增长。"},
        ],
    },
    "chunk": {
        "shape_notes": "模型流式接口返回的片段对象或字符串。chunk_to_text() 会把它统一转换成普通文本。",
        "example_block": textwrap.dedent(
            '''
            for chunk in self.chat_model.stream(final_prompt):
                text = chunk_to_text(chunk)
                state_holder["answer"] += text
                yield {"event": "token", "data": {"content": text}}
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "模型输出", "shape": "chunk = AIMessageChunk(content='...')", "detail": "LangChain 可能返回带 content 的对象。"},
            {"stage": "文本归一", "shape": "text = chunk_to_text(chunk)", "detail": "统一转成字符串。"},
            {"stage": "后端累加", "shape": "state_holder['answer'] += text", "detail": "保存完整助手回答。"},
            {"stage": "前端显示", "shape": "token event", "detail": "以 SSE token 事件推给 Streamlit。"},
        ],
    },
    "state_holder": {
        "shape_notes": "可变字典。它跨越生成器内部和 FastAPI finally 块，用来拿回流式生成后的最终状态。",
        "example_block": textwrap.dedent(
            '''
            state_holder = {}

            # AgentRuntime.stream 内部
            state_holder["answer"] = ""
            state_holder["tool_events"] = tool_events

            # chat_stream finally
            answer_text = state_holder.get("answer", "").strip()
            tool_events = state_holder.get("tool_events", [])
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "路由创建", "shape": "state_holder = {}", "detail": "FastAPI 路由里的 event_stream 创建空字典。"},
            {"stage": "Agent 初始化", "shape": '{"answer": "", "tool_events": []}', "detail": "stream() 写入 answer 和 tool_events。"},
            {"stage": "模型输出中", "shape": 'state_holder["answer"] += text', "detail": "chunk 文本不断累积。"},
            {"stage": "流结束", "shape": "state_holder.get(...)", "detail": "finally 读取 answer/tool_events。"},
            {"stage": "数据库保存", "shape": "append_message(..., tool_trace=tool_events)", "detail": "保存助手回答和工具轨迹。"},
        ],
    },
    "conversation_id": {
        "shape_notes": "字符串。通常类似 conv-xxx，用于关联会话、消息、缓存 key 和 RAG session。",
        "example_block": textwrap.dedent(
            '''
            conversation_id = "conv-019e2123"

            cache_key = f"conversation:{conversation_id}:tool_trace"
            rag_session_id = f"agent-{conversation_id}"
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "会话创建", "shape": 'conversation.id = "conv-..."', "detail": "POST /api/conversations 创建。"},
            {"stage": "前端状态", "shape": 'st.session_state["conversation_id"]', "detail": "Streamlit 保存当前会话。"},
            {"stage": "请求体", "shape": '{"conversation_id": conversation_id}', "detail": "聊天请求带回后端。"},
            {"stage": "缓存/RAG", "shape": "conversation:{id}:... / agent-{id}", "detail": "用于缓存 key 和 RAG 会话区分。"},
            {"stage": "模型上下文", "shape": "用户上下文字段", "detail": "可能作为元数据进入 prompt，但不是回答内容重点。"},
        ],
    },
    "messages": {
        "shape_notes": "列表，元素是序列化后的 Message 字典。前端渲染历史消息，后端截取最近 8 条生成 history_text。",
        "example_block": textwrap.dedent(
            '''
            messages = [
                {"role": "user", "content": "今天湿度高怎么办？", "tool_trace": []},
                {"role": "assistant", "content": "建议拖地后通风...", "tool_trace": [...]},
            ]
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "数据库/缓存", "shape": "load_conversation_messages(...)", "detail": "从缓存命中或 Message 表查询。"},
            {"stage": "序列化", "shape": "serialize_message(message)", "detail": "tool_trace_json 被解析成 tool_trace 列表。"},
            {"stage": "Agent 历史", "shape": "history_messages[-8:]", "detail": "只取最近 8 条避免 prompt 过长。"},
            {"stage": "文本上下文", "shape": "history_text = '\\n'.join(...)", "detail": "转成 role: content 的多行文本进入模型。"},
        ],
    },
    "tool_trace_json": {
        "shape_notes": "数据库字符串字段。保存的是 tool_events/tool_trace 的 JSON 字符串版本。",
        "example_block": textwrap.dedent(
            '''
            tool_trace_json = json.dumps(tool_events, ensure_ascii=False)

            # 数据库中大致长这样：
            "[{\\"tool_name\\": \\"weather_lookup\\", \\"arguments\\": {\\"city\\": \\"上海\\"}, ...}]"
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "内存列表", "shape": "tool_events = [...]", "detail": "Agent 运行中是 list[dict]。"},
            {"stage": "保存前", "shape": "json.dumps(tool_trace or [], ensure_ascii=False)", "detail": "append_message() 转为字符串。"},
            {"stage": "数据库", "shape": "Message.tool_trace_json", "detail": "SQLite 中持久化为文本字段。"},
            {"stage": "读取历史", "shape": "json.loads(message.tool_trace_json)", "detail": "serialize_message() 转回列表。"},
            {"stage": "前端展示", "shape": 'message["tool_trace"]', "detail": "Streamlit 用 JSON 代码块展示。"},
        ],
    },
    "report_result": {
        "shape_notes": "诊断工具内部的报表查询结果 dict。关键字段通常包括 found、month、record、fallback_used、fallback_reason。",
        "example_block": textwrap.dedent(
            '''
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
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "指定月份查询", "shape": "_business_report_lookup(user_id, month)", "detail": "优先按用户指定 month 查报表。"},
            {"stage": "兜底最新月", "shape": "_latest_business_report_lookup(user_id)", "detail": "指定月份无记录时替换为最新报表。"},
            {"stage": "诊断输入", "shape": "DeviceDiagnosticService.diagnose(report_result)", "detail": "record 中的业务数字成为诊断证据来源。"},
            {"stage": "诊断输出", "shape": "diagnosis = {...}", "detail": "report_result 不直接给模型，通常先产出诊断摘要。"},
            {"stage": "工具观察", "shape": 'tool_events[-1]["observation"]', "detail": "诊断摘要再进入工具事件和 final_prompt。"},
        ],
    },
    "issue_type": {
        "shape_notes": "字符串枚举式标签。它把自然语言问题归类成具体诊断方向，例如 charging_battery_issue、coverage_issue、water_mop_issue。",
        "example_block": textwrap.dedent(
            '''
            issue_type = "charging_battery_issue"

            diagnosis = {
                "issue_type": issue_type,
                "issue_name": "回充/电池相关问题",
                "severity": "medium",
            }
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "用户问题", "shape": 'query = "为什么总是回充失败？"', "detail": "诊断服务先读取用户问题。"},
            {"stage": "问题分类", "shape": 'issue_type = "charging_battery_issue"', "detail": "_classify_issue() 根据关键词和报表内容分类。"},
            {"stage": "证据提取", "shape": "_collect_evidence(issue_type, record)", "detail": "不同 issue_type 会读取不同报表字段。"},
            {"stage": "严重度判断", "shape": "_estimate_severity(issue_type, evidence)", "detail": "分类影响 severity 和建议动作。"},
            {"stage": "模型观察", "shape": '"issue_type": "charging_battery_issue"', "detail": "作为诊断结果字段进入 observation，最终模型据此组织回答。"},
        ],
    },
    "severity": {
        "shape_notes": "字符串等级，通常是 low、medium、high。它表达诊断优先级，不是模型情绪。",
        "example_block": textwrap.dedent(
            '''
            severity = "medium"

            if battery_health < 60 or charge_failures >= 5:
                severity = "high"
            elif charge_failures >= 2:
                severity = "medium"
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "报表数字", "shape": "电池健康度 / 回充失败次数 / 覆盖率", "detail": "从 report_result.record 读取可解释指标。"},
            {"stage": "规则估计", "shape": 'severity = "medium"', "detail": "_estimate_severity() 输出等级。"},
            {"stage": "诊断结果", "shape": '"severity": severity', "detail": "等级进入诊断 payload。"},
            {"stage": "最终回答", "shape": "优先级/风险表达", "detail": "模型根据等级决定语气、排序和行动建议。"},
        ],
    },
    "evidence": {
        "shape_notes": "字符串列表。每一项是从业务报表里提炼出的证据，通常最多保留 6 条，帮助最终回答可追溯。",
        "example_block": textwrap.dedent(
            '''
            evidence = [
                "2026-05 回充失败次数为 3 次，高于正常观察阈值。",
                "电池健康度为 72%，存在轻度衰减。",
                "最近一次清洁后充电触点可能受潮，需要擦干再回充。",
            ]
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "报表字段", "shape": 'record["回充失败次数"] / record["电池健康度"]', "detail": "从结构化报表提取原始数字。"},
            {"stage": "证据列表", "shape": "evidence = [str, str, ...]", "detail": "_collect_evidence() 生成可读证据。"},
            {"stage": "长度控制", "shape": "evidence[:6]", "detail": "避免 observation 和 final_prompt 太长。"},
            {"stage": "诊断结果", "shape": '"evidence": evidence', "detail": "进入诊断 payload。"},
            {"stage": "最终回答", "shape": "根据证据解释结论", "detail": "模型用 evidence 支撑建议，减少凭空判断。"},
        ],
    },
    "session_id": {
        "shape_notes": "字符串。RAG 场景里通常由 conversation_id 加前缀得到，用于区分不同会话的检索/问答上下文。",
        "example_block": textwrap.dedent(
            '''
            conversation_id = "conv-019e2123"
            session_id = f"agent-{conversation_id}"

            rag_result = self.rag_tool_service.answer(
                query=query,
                session_id=session_id,
            )
            '''
        ).strip(),
        "model_stage_flow": [
            {"stage": "会话来源", "shape": 'conversation_id = "conv-..."', "detail": "前端请求带回当前会话 ID。"},
            {"stage": "Agent 前缀", "shape": 'session_id = f"agent-{conversation_id}"', "detail": "后端给 RAG 会话加命名空间。"},
            {"stage": "RAG 调用", "shape": "answer(query, session_id=session_id)", "detail": "知识库工具用它隔离会话上下文。"},
            {"stage": "模型关系", "shape": "不作为回答文本重点", "detail": "session_id 主要是运行态关联，不应展示给用户。"},
        ],
    },
}


@dataclass
class VariableRecord:
    name: str
    kind: str
    module: str
    file: str
    line: int
    scope: str
    type_shape: str
    example: str
    meaning: str = ""
    role: str = ""
    created_at_flow: str = ""
    changes_over_time: str = ""
    consumed_by: str = ""
    model_visibility: str = "否"
    model_lifecycle: str = ""
    example_block: str = ""
    shape_notes: str = ""
    model_stage_flow: list[dict[str, str]] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    confidence: str = "medium"
    source_basis: str = "AST 静态扫描"
    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)

    def key(self) -> tuple[str, str, str, str]:
        return (self.file, self.scope, self.kind, self.name)

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "module": self.module,
            "file": self.file,
            "line": self.line,
            "scope": self.scope,
            "type_shape": self.type_shape,
            "example": self.example,
            "meaning": self.meaning,
            "role": self.role,
            "created_at_flow": self.created_at_flow,
            "changes_over_time": self.changes_over_time,
            "consumed_by": self.consumed_by,
            "model_visibility": self.model_visibility,
            "model_lifecycle": self.model_lifecycle,
            "example_block": self.example_block,
            "shape_notes": self.shape_notes,
            "model_stage_flow": self.model_stage_flow,
            "risks": self.risks,
            "confidence": self.confidence,
            "source_basis": self.source_basis,
            "reads": self.reads,
            "writes": self.writes,
        }


class SourceVisitor(ast.NodeVisitor):
    """Collect variables and important runtime fields from one Python file."""

    def __init__(self, path: Path, module: str) -> None:
        self.path = path
        self.module = module
        self.records: list[VariableRecord] = []
        self.reads: dict[str, set[int]] = defaultdict(set)
        self.writes: dict[str, set[int]] = defaultdict(set)
        self.scope_stack: list[str] = ["module"]
        self.class_kind_stack: list[str] = []

    @property
    def scope(self) -> str:
        return ".".join(self.scope_stack)

    @property
    def current_class_kind(self) -> str | None:
        return self.class_kind_stack[-1] if self.class_kind_stack else None

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        class_kind = self._class_kind(node)
        self._record(node.name, node.lineno, "class", "type/class", "", "AST 类定义")
        self.scope_stack.append(node.name)
        self.class_kind_stack.append(class_kind)
        for stmt in node.body:
            self.visit(stmt)
        self.class_kind_stack.pop()
        self.scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._record(node.name, node.lineno, "function", "callable", "", "AST 函数定义")
        self.scope_stack.append(node.name)
        self._collect_arguments(node.args)
        if node.returns is not None:
            self._record(
                "return",
                getattr(node.returns, "lineno", node.lineno),
                "return value",
                self._annotation_to_text(node.returns),
                "",
                "AST 返回类型标注",
            )
        for stmt in node.body:
            self.visit(stmt)
        self.scope_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        shape = self._value_shape(node.value)
        example = self._example(node.value, "")
        for target in node.targets:
            self._collect_target(target, node.lineno, shape, example)
        self.visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        shape = self._annotation_to_text(node.annotation) or self._value_shape(node.value)
        example = self._example(node.value, "")
        self._collect_target(node.target, node.lineno, shape, example)
        if node.value is not None:
            self.visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self._collect_target(node.target, node.lineno, "updated value", "")
        self.visit(node.target)
        self.visit(node.value)

    def visit_For(self, node: ast.For) -> None:
        self._collect_target(node.target, node.lineno, "iteration item", "")
        self.generic_visit(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.visit_For(node)

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            if item.optional_vars is not None:
                self._collect_target(item.optional_vars, node.lineno, "context manager value", "")
        self.generic_visit(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self.visit_With(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self._record(node.name, node.lineno, "exception", "Exception", "", "AST 异常处理变量")
        self.generic_visit(node)

    def visit_Dict(self, node: ast.Dict) -> None:
        for key_node, value_node in zip(node.keys, node.values):
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                key = key_node.value
                if key in DICT_FIELD_NAMES:
                    self._record(
                        key,
                        getattr(key_node, "lineno", getattr(node, "lineno", 0)),
                        "dict field",
                        self._value_shape(value_node),
                        self._example(value_node, key),
                        "AST 字典字面量字段",
                    )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        session_key = self._session_state_get_key(node)
        if session_key:
            name = f'st.session_state["{session_key}"]'
            self._record(
                name,
                node.lineno,
                "frontend state",
                "session_state value",
                "",
                "AST st.session_state.get(...)",
            )
            self.reads[name].add(node.lineno)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        session_key = self._session_state_subscript_key(node)
        if session_key:
            name = f'st.session_state["{session_key}"]'
            action = "writes" if isinstance(node.ctx, ast.Store) else "reads"
            self._record(
                name,
                node.lineno,
                "frontend state",
                "session_state value",
                "",
                "AST st.session_state[...]",
            )
            getattr(self, action)[name].add(node.lineno)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.reads[node.id].add(node.lineno)
        elif isinstance(node.ctx, (ast.Store, ast.Del)):
            self.writes[node.id].add(node.lineno)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            name = f"self.{node.attr}"
            if isinstance(node.ctx, ast.Load):
                self.reads[name].add(node.lineno)
            elif isinstance(node.ctx, (ast.Store, ast.Del)):
                self.writes[name].add(node.lineno)
        self.generic_visit(node)

    def _class_kind(self, node: ast.ClassDef) -> str:
        base_text = " ".join(self._node_to_text(base) for base in node.bases)
        keyword_text = " ".join(f"{kw.arg}={self._node_to_text(kw.value)}" for kw in node.keywords)
        combined = f"{base_text} {keyword_text}"
        if "BaseModel" in combined:
            return "request model"
        if "SQLModel" in combined or "table=True" in combined:
            return "database model"
        return "class"

    def _collect_arguments(self, args: ast.arguments) -> None:
        all_args = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
        if args.vararg is not None:
            all_args.append(args.vararg)
        if args.kwarg is not None:
            all_args.append(args.kwarg)
        for arg in all_args:
            if arg.arg in {"self", "cls"}:
                continue
            shape = self._annotation_to_text(arg.annotation) if arg.annotation else "function argument"
            self._record(arg.arg, arg.lineno, "parameter", shape, "", "AST 函数参数")

    def _collect_target(self, target: ast.AST, line: int, shape: str, example: str) -> None:
        for name in self._target_names(target):
            kind = self._kind_for_target(name)
            self._record(name, line, kind, shape or "unknown", self._example_text_for_name(name, example), "AST 赋值目标")
            self.writes[name].add(line)

    def _target_names(self, target: ast.AST) -> Iterable[str]:
        if isinstance(target, ast.Name):
            yield target.id
        elif isinstance(target, ast.Attribute):
            if isinstance(target.value, ast.Name) and target.value.id == "self":
                yield f"self.{target.attr}"
            else:
                yield target.attr
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                yield from self._target_names(item)
        elif isinstance(target, ast.Subscript):
            key = self._session_state_subscript_key(target)
            if key:
                yield f'st.session_state["{key}"]'
            elif isinstance(target.value, ast.Name):
                yield f"{target.value.id}[...]"

    def _kind_for_target(self, name: str) -> str:
        if name.startswith('st.session_state["'):
            return "frontend state"
        if name.startswith("self."):
            return "instance field"
        in_class_body = self.current_class_kind is not None and len(self.scope_stack) == 2
        if in_class_body and self.current_class_kind == "request model":
            return "request field"
        if in_class_body and self.current_class_kind == "database model":
            return "database field"
        if in_class_body and self.current_class_kind == "class":
            return "class field"
        clean = clean_name(name)
        if self.scope == "module" and clean.isupper():
            return "module constant"
        if self.scope == "module" and any(hint in clean.lower() for hint in CONFIG_HINTS):
            return "module config"
        if self.scope == "module":
            return "module variable"
        if clean in {"i", "j", "k", "idx", "item", "row", "line", "key", "value"}:
            return "local helper"
        return "local variable"

    def _record(
        self,
        name: str,
        line: int,
        kind: str,
        shape: str,
        example: str,
        basis: str,
    ) -> None:
        if name == "_":
            return
        record = VariableRecord(
            name=name,
            kind=kind,
            module=self.module,
            file=str(self.path.relative_to(PROJECT_ROOT)),
            line=line,
            scope=self.scope,
            type_shape=shape or "unknown",
            example=example,
            source_basis=basis,
        )
        enrich_record(record)
        self.records.append(record)

    def _annotation_to_text(self, annotation: ast.AST | None) -> str:
        return self._node_to_text(annotation) if annotation is not None else ""

    def _value_shape(self, value: ast.AST | None) -> str:
        if value is None:
            return "unknown"
        if isinstance(value, ast.Constant):
            return type(value.value).__name__
        if isinstance(value, ast.Dict):
            return "dict"
        if isinstance(value, ast.List):
            return "list"
        if isinstance(value, ast.Tuple):
            return "tuple"
        if isinstance(value, ast.Set):
            return "set"
        if isinstance(value, ast.Call):
            return f"{self._node_to_text(value.func)}(...)"
        if isinstance(value, ast.JoinedStr):
            return "f-string"
        if isinstance(value, ast.BinOp):
            return "computed expression"
        if isinstance(value, ast.Compare):
            return "bool expression"
        if isinstance(value, ast.IfExp):
            return "conditional expression"
        if isinstance(value, ast.ListComp):
            return "list comprehension"
        if isinstance(value, ast.DictComp):
            return "dict comprehension"
        if isinstance(value, ast.GeneratorExp):
            return "generator expression"
        return value.__class__.__name__

    def _example(self, value: ast.AST | None, name_hint: str) -> str:
        if value is None:
            return ""
        text = self._node_to_text(value)
        return self._example_text_for_name(name_hint, text)

    def _example_text_for_name(self, name: str, text: str) -> str:
        if not text:
            return ""
        if is_sensitive(name) or is_sensitive(text):
            return "<redacted>"
        compact = " ".join(text.split())
        if len(compact) > 150:
            return compact[:147] + "..."
        return compact

    def _node_to_text(self, node: ast.AST | None) -> str:
        if node is None:
            return ""
        try:
            return ast.unparse(node)
        except Exception:
            return node.__class__.__name__

    def _session_state_subscript_key(self, node: ast.Subscript) -> str | None:
        if not self._is_session_state(node.value):
            return None
        if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            return node.slice.value
        return None

    def _session_state_get_key(self, node: ast.Call) -> str | None:
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "get":
            return None
        if not self._is_session_state(func.value):
            return None
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            return node.args[0].value
        return None

    def _is_session_state(self, node: ast.AST) -> bool:
        return (
            isinstance(node, ast.Attribute)
            and node.attr == "session_state"
            and isinstance(node.value, ast.Name)
            and node.value.id == "st"
        )


def discover_python_files() -> list[Path]:
    files: list[Path] = []
    for directory in SCAN_DIRS:
        root = PROJECT_ROOT / directory
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            rel_parts = set(path.relative_to(PROJECT_ROOT).parts)
            if rel_parts & IGNORE_PARTS:
                continue
            files.append(path)
    return sorted(files)


def scan_file(path: Path) -> tuple[list[VariableRecord], str | None]:
    module = path.relative_to(PROJECT_ROOT).with_suffix("").as_posix().replace("/", ".")
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return [], f"{path.relative_to(PROJECT_ROOT)}:{exc.lineno}: {exc.msg}"
    except UnicodeDecodeError as exc:
        return [], f"{path.relative_to(PROJECT_ROOT)}: decode failed: {exc}"

    visitor = SourceVisitor(path, module)
    visitor.visit(tree)
    enrich_usage(visitor.records, visitor.reads, visitor.writes)
    return merge_records(visitor.records), None


def merge_records(records: list[VariableRecord]) -> list[VariableRecord]:
    merged: dict[tuple[str, str, str, str], VariableRecord] = {}
    for record in records:
        key = record.key()
        existing = merged.get(key)
        if existing is None:
            merged[key] = record
            continue
        if record.line < existing.line:
            record.reads = sorted(set(record.reads + existing.reads), key=line_number)
            record.writes = sorted(set(record.writes + existing.writes), key=line_number)
            merged[key] = record
        else:
            existing.reads = sorted(set(existing.reads + record.reads), key=line_number)
            existing.writes = sorted(set(existing.writes + record.writes), key=line_number)
    return sorted(merged.values(), key=lambda item: (item.file, item.line, item.name, item.kind))


def enrich_usage(
    records: list[VariableRecord],
    reads: dict[str, set[int]],
    writes: dict[str, set[int]],
) -> None:
    for record in records:
        aliases = {record.name, clean_name(record.name)}
        read_lines = set()
        write_lines = set()
        for alias in aliases:
            read_lines.update(reads.get(alias, set()))
            write_lines.update(writes.get(alias, set()))
        record.reads = [f"L{line}" for line in sorted(read_lines)]
        record.writes = [f"L{line}" for line in sorted(write_lines)]
        if not record.writes and record.kind in {"parameter", "function", "class", "request field", "database field"}:
            record.writes = [f"L{record.line}"]


def line_number(value: str) -> int:
    match = re.search(r"\d+", value)
    return int(match.group()) if match else 0


def clean_name(name: str) -> str:
    if name.startswith("self."):
        return name.split(".", 1)[1]
    match = re.search(r'st\.session_state\["([^"]+)"\]', name)
    if match:
        return match.group(1)
    if name.endswith("[...]"):
        return name[:-5]
    return name.strip("_")


def is_sensitive(text: str) -> bool:
    lowered = text.lower()
    return any(hint in lowered for hint in SENSITIVE_HINTS)


def enrich_record(record: VariableRecord) -> None:
    key = clean_name(record.name)
    lowered = key.lower()
    core = CORE_VARIABLES.get(key)
    if core:
        record.meaning = core["meaning"]
        record.role = core["role"]
        record.created_at_flow = core["created"]
        record.changes_over_time = core["changes"]
        record.consumed_by = core["consumed"]
        record.model_visibility = core["model"]
        record.model_lifecycle = core["model_lifecycle"]
        record.confidence = "high"
        record.source_basis = f"{record.source_basis} + 核心变量人工规则"
        details = CORE_DETAILS.get(key)
        if details:
            record.example_block = details["example_block"]
            record.shape_notes = details["shape_notes"]
            record.model_stage_flow = details["model_stage_flow"]
            record.example = first_line(details["example_block"])
    else:
        record.meaning = guess_meaning(key, record.kind)
        record.role = guess_role(key, record.kind, record.scope)
        record.created_at_flow = guess_created(record.kind, record.scope)
        record.changes_over_time = guess_changes(key, record.kind)
        record.consumed_by = guess_consumed(key, record.kind, record.scope)
        record.model_visibility, record.model_lifecycle = guess_model_flow(key, record.kind, record.scope)
        record.confidence = guess_confidence(record.kind, record.type_shape)
    if not record.example_block:
        record.example_block = build_default_example_block(record)
    if not record.shape_notes:
        record.shape_notes = build_default_shape_notes(record)
    if not record.model_stage_flow:
        record.model_stage_flow = build_default_stage_flow(record)
    record.risks = guess_risks(key, record.kind)
    if is_sensitive(key) or is_sensitive(record.name):
        record.example = "<redacted>"
        record.example_block = "<redacted>"


def first_line(value: str) -> str:
    return next((line.strip() for line in value.splitlines() if line.strip()), "")


def build_default_example_block(record: VariableRecord) -> str:
    if record.example:
        return f"{record.name} = {record.example}"
    if record.kind in {"request field", "database field"}:
        return f"{record.name}: {record.type_shape}"
    if record.kind == "parameter":
        return f"def some_function({record.name}: {record.type_shape}): ..."
    return f"{record.name}  # {record.type_shape}"


def build_default_shape_notes(record: VariableRecord) -> str:
    if record.kind == "dict field":
        return "字典字段，形状取决于构造该字典的业务场景；字段名需要和消费端约定一致。"
    if record.kind in {"request field", "database field"}:
        return f"{record.kind}，类型标注为 {record.type_shape}。"
    return f"{record.kind}，静态扫描识别到的形状是 {record.type_shape}。"


def build_default_stage_flow(record: VariableRecord) -> list[dict[str, str]]:
    return [
        {"stage": "创建/传入", "shape": record.example or record.type_shape, "detail": record.created_at_flow},
        {"stage": "运行中", "shape": record.type_shape, "detail": record.changes_over_time},
        {"stage": "消费", "shape": record.name, "detail": record.consumed_by},
    ]


def guess_meaning(name: str, kind: str) -> str:
    dictionary = {
        "app": "FastAPI 或 Streamlit 应用对象，是注册路由或页面配置的入口。",
        "cache_service": "缓存服务实例，统一封装 Redis/fakeredis 的读写。",
        "rag_tool_service": "RAG 工具适配服务实例，把知识库能力暴露给 Agent。",
        "agent_runtime": "Agent 运行时实例，负责规划、调工具和生成最终回答。",
        "user": "当前登录用户对象或用户快照。",
        "username": "用户登录名或注册名。",
        "password": "用户输入的明文密码，只应短暂用于校验或哈希。",
        "payload": "接口响应、JWT 内容或中间数据载荷。",
        "content": "消息正文、模型文本或响应内容。",
        "role": "用户角色或消息角色，例如 admin/user、user/assistant。",
        "month": "业务报表查询月份，通常形如 YYYY-MM。",
        "record": "CSV 或数据库中的单条业务记录。",
        "reason": "工具调用或错误处理的原因说明。",
        "created_at": "创建时间字段，通常使用 UTC ISO 字符串。",
        "updated_at": "更新时间字段，用于会话列表排序或状态刷新。",
        "default_city": "用户默认城市，天气工具没有显式 city 时使用。",
        "API_BASE": "前端请求后端接口的基础 URL。",
        "DB_PATH": "SQLite 数据库文件路径。",
        "LOG_PATH": "运行日志文件路径。",
        "BUSINESS_DATA_PATH": "业务 CSV 示例数据路径。",
        "ROOT_DIR": "当前平台项目根目录。",
        "WORKSPACE_ROOT": "外层工作区根目录，用于修正 import 搜索路径。",
    }
    if name in dictionary:
        return dictionary[name]
    words = split_identifier(name)
    if not words:
        return f"{kind}，需结合 `{name}` 所在作用域理解。"
    return " / ".join(translate_word(word) for word in words) + "。"


def guess_role(name: str, kind: str, scope: str) -> str:
    lowered = name.lower()
    if kind == "request field":
        return "约束接口请求体字段，FastAPI/Pydantic 会据此校验前端输入。"
    if kind == "database field":
        return "映射到 SQLite 数据表字段，负责持久化业务状态。"
    if kind == "frontend state":
        return "保存在 Streamlit 页面会话状态中，让脚本重跑后仍能记住用户操作。"
    if kind in {"module constant", "module config"}:
        return "控制模块运行配置或固定路径，通常在模块加载时确定。"
    if kind == "instance field":
        return "保存在对象实例上，供同一服务类的多个方法复用。"
    if kind == "parameter":
        return f"作为 `{scope}` 的入参，决定本次调用的上下文或数据输入。"
    if "tool" in lowered:
        return "参与工具调用链路，影响工具路由、观察记录或前端轨迹展示。"
    if "message" in lowered or "prompt" in lowered:
        return "参与消息或提示词构造，可能影响模型看到的上下文。"
    if is_sensitive(lowered):
        return "参与认证或会话保护，只应在受控范围内读取。"
    if kind in {"function", "class"}:
        return "定义可复用行为或数据结构，是模块能力边界的一部分。"
    return "在当前作用域内承接中间状态，帮助完成局部计算、分支或返回。"


def guess_created(kind: str, scope: str) -> str:
    if kind in {"module constant", "module config", "module variable", "function", "class"}:
        return "模块导入时创建或定义，通常随进程生命周期存在。"
    if kind in {"request field", "database field", "class field"}:
        return "类定义时声明，实例创建或请求解析时获得具体值。"
    if kind == "frontend state":
        return "页面交互或接口响应后写入 st.session_state。"
    if kind == "instance field":
        return "对象初始化或方法执行时写入 self。"
    if kind == "parameter":
        return "调用函数或方法时由调用方传入。"
    if kind == "dict field":
        return "构造字典、接口响应、SSE 事件或工具事件时写入。"
    return "执行到对应代码块时创建。"


def guess_changes(name: str, kind: str) -> str:
    if kind in {"module constant", "module config", "function", "class"}:
        return "通常保持稳定，修改需要改代码或重启进程。"
    if kind == "frontend state":
        return "随用户登录、切换会话、提交表单或接口响应而更新。"
    if kind == "database field":
        return "随数据库写入、提交事务或业务更新而变化。"
    if kind == "request field":
        return "每次请求由前端输入决定，单次请求内通常不变。"
    if "event" in name.lower() or "messages" in name.lower():
        return "通常以列表形式随流程推进追加新元素。"
    if kind == "local helper":
        return "循环或局部计算中频繁变化，生命周期很短。"
    return "在当前函数调用内读取、计算、更新或随分支替换。"


def guess_consumed(name: str, kind: str, scope: str) -> str:
    if kind == "request field":
        return "被对应 API 路由函数读取，并传入服务层或数据库层。"
    if kind == "database field":
        return "被 SQLModel 查询、序列化函数和接口响应读取。"
    if kind == "frontend state":
        return "被前端渲染函数、请求头生成函数或页面流程判断读取。"
    if kind == "dict field":
        return "被前端、SSE 消费端、模型提示词或服务层按 key 读取。"
    if kind == "parameter":
        return f"被 `{scope}` 内部逻辑读取。"
    return "被同一模块后续表达式、函数调用或返回值消费。"


def guess_model_flow(name: str, kind: str, scope: str) -> tuple[str, str]:
    lowered = name.lower()
    if is_sensitive(lowered):
        return "否", "认证、令牌或密码类变量不应进入模型上下文。"
    if any(hint in lowered for hint in MODEL_HINTS):
        return "可能", "命名显示它靠近 Agent、模型、消息或工具链路，需关注是否进入 prompt、messages 或 tool_events。"
    if any(hint in scope.lower() for hint in ("agentruntime", "_plan_next_step", "stream")):
        return "可能", "所属作用域位于 Agent 运行时，可能参与规划、工具调用或最终回答生成。"
    return "否", "未发现直接进入模型上下文，主要服务于本地控制流、接口或持久化。"


def guess_confidence(kind: str, shape: str) -> str:
    if kind in {"request field", "database field", "frontend state", "dict field"}:
        return "high"
    if shape not in {"unknown", ""}:
        return "medium"
    return "low"


def guess_risks(name: str, kind: str) -> list[str]:
    risks: list[str] = []
    lowered = name.lower()
    if is_sensitive(lowered):
        risks.append("可能包含认证、会话或敏感信息，示例和日志必须脱敏。")
    if kind in {"module variable", "module config"} and not name.isupper():
        risks.append("模块级状态会被多请求共享，修改时注意进程级影响。")
    if kind == "dict field":
        risks.append("字段名需要和前后端约定保持一致，改名会影响解析。")
    if "tool" in lowered:
        risks.append("工具链路变量要保持名称、参数、观察结果一致，否则前端轨迹和模型上下文会错位。")
    if "prompt" in lowered or "message" in lowered:
        risks.append("进入模型上下文前要控制长度，避免泄露敏感内容。")
    if not risks:
        risks.append("主要关注类型、空值、调用顺序和字段兼容性。")
    return risks


def split_identifier(name: str) -> list[str]:
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name.strip("_"))
    return [part.lower() for part in re.split(r"[^A-Za-z0-9]+|_", normalized) if part]


def translate_word(word: str) -> str:
    dictionary = {
        "agent": "智能体",
        "allow": "允许",
        "app": "应用",
        "auth": "认证",
        "backend": "后端",
        "base": "基础",
        "body": "正文",
        "cache": "缓存",
        "chat": "聊天",
        "city": "城市",
        "client": "客户端",
        "config": "配置",
        "content": "内容",
        "context": "上下文",
        "conversation": "会话",
        "created": "创建",
        "current": "当前",
        "data": "数据",
        "db": "数据库",
        "default": "默认",
        "dir": "目录",
        "display": "展示",
        "engine": "数据库引擎",
        "error": "错误",
        "event": "事件",
        "events": "事件集合",
        "file": "文件",
        "final": "最终",
        "frontend": "前端",
        "handler": "处理器",
        "headers": "请求头",
        "history": "历史",
        "id": "标识",
        "input": "输入",
        "json": "JSON",
        "key": "键",
        "knowledge": "知识库",
        "log": "日志",
        "message": "消息",
        "messages": "消息集合",
        "model": "模型",
        "name": "名称",
        "output": "输出",
        "path": "路径",
        "payload": "载荷",
        "prompt": "提示词",
        "query": "查询",
        "record": "记录",
        "request": "请求",
        "response": "响应",
        "result": "结果",
        "role": "角色",
        "runtime": "运行时",
        "session": "会话",
        "state": "状态",
        "status": "状态",
        "storage": "存储",
        "stream": "流式",
        "text": "文本",
        "time": "时间",
        "token": "令牌",
        "tool": "工具",
        "trace": "轨迹",
        "type": "类型",
        "updated": "更新",
        "url": "地址",
        "user": "用户",
        "value": "值",
    }
    return dictionary.get(word, word)


def build_lifecycle_steps() -> list[tuple[str, str]]:
    return [
        ("前端输入", "message 写入 ChatRequest，conversation_id 标识当前会话。"),
        ("后端准备", "user、history_messages、state_holder 交给 AgentRuntime.stream。"),
        ("规划", "query、history_text、scratchpad 形成 planner_prompt，返回 plan。"),
        ("工具执行", "plan 拆出 tool_name 和 arguments，经 _dispatch_tool 产生 observation_payload。"),
        ("轨迹沉淀", "observation_text 进入 tool_events，同时通过 SSE 发给前端。"),
        ("最终回答", "final_prompt 汇总 tool_events，模型 chunk 持续累加到 state_holder['answer']。"),
        ("持久化", "answer 与 tool_events 变成 Message.content 和 tool_trace_json。"),
    ]


def summarize(records: list[VariableRecord], syntax_errors: list[str]) -> dict[str, Any]:
    by_kind = Counter(record.kind for record in records)
    by_module = Counter(record.file for record in records)
    core_names = set(CORE_VARIABLES)
    core_count = sum(1 for record in records if clean_name(record.name) in core_names)
    model_count = sum(1 for record in records if record.model_visibility != "否")
    sensitive_count = sum(1 for record in records if is_sensitive(clean_name(record.name)))
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "project_root": str(PROJECT_ROOT),
        "scan_dirs": list(SCAN_DIRS),
        "total_variables": len(records),
        "core_variables": core_count,
        "model_related": model_count,
        "sensitive_variables": sensitive_count,
        "modules": len(by_module),
        "by_kind": dict(by_kind.most_common()),
        "by_module": dict(by_module.most_common()),
        "syntax_errors": syntax_errors,
    }


def core_records(records: list[VariableRecord]) -> list[VariableRecord]:
    return [record for group in grouped_core_records(records) for record in group["records"]]


def grouped_core_records(records: list[VariableRecord]) -> list[dict[str, Any]]:
    selected: list[VariableRecord] = []
    by_name: dict[str, list[VariableRecord]] = defaultdict(list)
    for record in records:
        by_name[clean_name(record.name)].append(record)
    groups: list[dict[str, Any]] = []
    for group in CORE_GROUPS:
        group_records: list[VariableRecord] = []
        for name in group["variables"]:
            matches = sorted(
                by_name.get(name, []),
                key=lambda item: (
                    item.model_visibility != "是",
                    item.file != "services/agent_runtime.py",
                    item.kind not in {"local variable", "parameter", "database field", "request field"},
                    item.line,
                ),
            )
            if matches:
                group_records.append(matches[0])
        groups.append({**group, "records": group_records})
        selected.extend(group_records)
    return groups


def module_map(records: list[VariableRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for file_name in sorted({record.file for record in records}):
        module_records = [record for record in records if record.file == file_name]
        important = [
            record.name
            for record in module_records
            if record.model_visibility != "否"
            or record.kind in {"module constant", "module config", "request field", "database field", "frontend state"}
        ][:10]
        rows.append(
            {
                "file": file_name,
                "count": len(module_records),
                "important": important,
                "kinds": dict(Counter(record.kind for record in module_records).most_common()),
            }
        )
    return rows


def render_markdown(data: dict[str, Any]) -> str:
    summary = data["summary"]
    variables = [VariableRecord(**item) for item in data["variables"]]
    core_groups = grouped_core_records(variables)
    lines = [
        "# resume_agent_platform 变量图谱",
        "",
        f"生成时间：{summary['generated_at']}",
        "",
        "## 首页摘要",
        "",
        f"- 项目根目录：`{summary['project_root']}`",
        f"- 扫描目录：`{', '.join(summary['scan_dirs'])}`",
        f"- 全量变量/字段/符号：{summary['total_variables']}",
        f"- 核心变量命中：{summary['core_variables']}",
        f"- 模型上下文相关：{summary['model_related']}",
        f"- 敏感变量：{summary['sensitive_variables']}",
        "",
        "## 阅读说明",
        "",
        "正文优先解释跨模块、模型上下文、接口字段、持久化字段和前端状态变量；附录保留 AST 扫描得到的全量索引。",
        "敏感变量的示例统一脱敏。`confidence` 表示说明来源的可靠程度：核心规则和明确字段为 high，命名启发为 medium/low。",
        "",
        "## Agent 变量生命周期",
        "",
        "```mermaid",
        "flowchart LR",
    ]
    for index, (title, desc) in enumerate(build_lifecycle_steps(), 1):
        node = f"N{index}"
        safe_label = f"{title}<br/>{desc}"
        lines.append(f'  {node}["{safe_label}"]')
        if index > 1:
            lines.append(f"  N{index - 1} --> {node}")
    lines.extend(["```", "", "## 核心变量卡片", ""])
    for group in core_groups:
        lines.extend([f"### {group['title']}", "", group["description"], ""])
        for record in group["records"]:
            lines.extend(
                [
                    f"#### `{record.name}`",
                    "",
                    f"- 位置：`{record.file}:{record.line}`",
                    f"- 类别：{record.kind}",
                    f"- 类型/形状：`{record.type_shape}`",
                    f"- 含义：{record.meaning}",
                    f"- 作用：{record.role}",
                    f"- 字段结构：{record.shape_notes}",
                    f"- 风险备注：{'；'.join(record.risks)}",
                    "",
                    "完整示例：",
                    "",
                    "```python",
                    record.example_block or "无直接示例",
                    "```",
                    "",
                    "阶段变化：",
                    "",
                    "| 阶段 | 形态 | 说明 |",
                    "|---|---|---|",
                ]
            )
            for stage in record.model_stage_flow:
                lines.append(
                    f"| {escape_pipe(stage['stage'])} | `{escape_pipe(stage['shape'])}` | {escape_pipe(stage['detail'])} |"
                )
            lines.append("")
    lines.extend(["## 模块变量地图", ""])
    for row in data["module_map"]:
        important = "、".join(f"`{name}`" for name in row["important"]) or "无重点变量"
        lines.append(f"- `{row['file']}`：{row['count']} 项；重点：{important}")
    lines.extend(["", "## 全量变量索引", ""])
    lines.append("| 名称 | 类别 | 文件 | 行号 | 形状 | 含义 | 模型 |")
    lines.append("|---|---|---|---:|---|---|---|")
    for record in variables:
        lines.append(
            f"| `{escape_pipe(record.name)}` | {escape_pipe(record.kind)} | `{escape_pipe(record.file)}` | {record.line} | `{escape_pipe(record.type_shape)}` | {escape_pipe(record.meaning)} | {record.model_visibility} |"
        )
    return "\n".join(lines) + "\n"


def escape_pipe(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def html_anchor(name: str) -> str:
    cleaned = clean_name(name).lower()
    anchor = re.sub(r"[^a-z0-9_-]+", "-", cleaned).strip("-")
    return anchor or "variable"


def render_html(data: dict[str, Any]) -> str:
    summary = data["summary"]
    variables = data["variables"]
    core_groups = grouped_core_records([VariableRecord(**item) for item in variables])
    kinds = sorted({record["kind"] for record in variables})
    modules = sorted({record["file"] for record in variables})
    kind_options = "\n".join(f'<option value="{html.escape(kind)}">{html.escape(kind)}</option>' for kind in kinds)
    module_options = "\n".join(f'<option value="{html.escape(module)}">{html.escape(module)}</option>' for module in modules)
    core_sections = "\n".join(render_core_group(group) for group in core_groups)
    core_nav = "\n".join(
        f'<a href="#core-{html.escape(group["id"])}">{html.escape(group["title"])}</a>' for group in core_groups
    )
    module_rows = "\n".join(render_module_row(row) for row in data["module_map"])
    index_rows = "\n".join(render_index_row(record) for record in variables)
    lifecycle = "\n".join(
        f'<div class="flow-step"><b>{html.escape(title)}</b><span>{html.escape(desc)}</span></div>'
        for title, desc in build_lifecycle_steps()
    )
    kind_chips = "\n".join(
        f'<span class="chip">{html.escape(kind)} <strong>{count}</strong></span>'
        for kind, count in summary["by_kind"].items()
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>resume_agent_platform 变量图谱</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --paper: #ffffff;
      --ink: #18212f;
      --muted: #667085;
      --line: #d9dee8;
      --nav: #17324d;
      --blue: #246a93;
      --green: #3f7256;
      --gold: #8a6116;
      --red: #a33d3d;
      --violet: #66528f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      letter-spacing: 0;
    }}
    .layout {{
      display: grid;
      grid-template-columns: 278px minmax(0, 1fr);
      min-height: 100vh;
    }}
    aside {{
      position: sticky;
      top: 0;
      height: 100vh;
      overflow: auto;
      padding: 26px 20px;
      color: #f5f8fb;
      background: var(--nav);
    }}
    aside h1 {{
      margin: 0 0 10px;
      font-size: 23px;
      line-height: 1.15;
    }}
    aside p {{
      margin: 0 0 20px;
      color: #cbd6df;
      font-size: 13px;
      line-height: 1.55;
    }}
    aside a {{
      display: block;
      margin: 7px 0;
      padding: 8px 10px;
      color: #f5f8fb;
      border: 1px solid rgba(255,255,255,.15);
      border-radius: 8px;
      text-decoration: none;
      font-size: 13px;
      overflow-wrap: anywhere;
    }}
    aside .subnav {{
      margin: 0 0 12px 10px;
    }}
    aside .subnav a {{
      margin: 5px 0;
      padding: 6px 9px;
      color: #dce8f2;
      font-size: 12px;
      background: rgba(255,255,255,.05);
    }}
    main {{
      width: 100%;
      max-width: 1440px;
      padding: 30px;
    }}
    .hero, .panel {{
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: 0 12px 34px rgba(24, 33, 47, .06);
    }}
    .hero {{
      padding: 30px;
    }}
    .hero h2 {{
      margin: 0 0 12px;
      font-size: 42px;
      line-height: 1.05;
    }}
    .hero p {{
      margin: 0;
      max-width: 880px;
      color: var(--muted);
      font-size: 15px;
      line-height: 1.7;
    }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 12px;
      margin-top: 22px;
    }}
    .stat {{
      min-height: 92px;
      padding: 15px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #f9fafb;
    }}
    .stat b {{
      display: block;
      font-size: 28px;
      line-height: 1;
      color: var(--blue);
    }}
    .stat span {{
      display: block;
      margin-top: 10px;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.35;
    }}
    .toolbar {{
      position: sticky;
      top: 0;
      z-index: 5;
      display: grid;
      grid-template-columns: minmax(220px, 1fr) 220px 220px 150px;
      gap: 10px;
      margin: 18px 0;
      padding: 12px;
      background: rgba(255,255,255,.96);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: 0 8px 26px rgba(24,33,47,.08);
    }}
    input, select {{
      min-height: 40px;
      width: 100%;
      padding: 0 11px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fff;
      color: var(--ink);
      font: inherit;
    }}
    .search-hint {{
      grid-column: 1 / -1;
      color: var(--muted);
      font-size: 12px;
      line-height: 1.45;
    }}
    section {{
      margin-top: 18px;
    }}
    .panel {{
      padding: 22px;
    }}
    .panel h2 {{
      margin: 0 0 14px;
      font-size: 22px;
    }}
    .panel p {{
      margin: 0;
      color: var(--muted);
      font-size: 14px;
      line-height: 1.65;
    }}
    .chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .chip {{
      display: inline-flex;
      gap: 7px;
      align-items: center;
      padding: 7px 10px;
      border: 1px solid var(--line);
      border-radius: 999px;
      color: var(--muted);
      background: #fbfcfd;
      font-size: 12px;
    }}
    .chip strong {{ color: var(--blue); }}
    .flow {{
      display: grid;
      grid-template-columns: repeat(7, minmax(128px, 1fr));
      gap: 10px;
      overflow-x: auto;
      padding-bottom: 4px;
    }}
    .flow-step {{
      min-height: 132px;
      padding: 13px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #f8fbfd;
    }}
    .flow-step b {{
      display: block;
      margin-bottom: 8px;
      color: var(--blue);
      font-size: 14px;
    }}
    .flow-step span {{
      color: var(--muted);
      font-size: 12px;
      line-height: 1.5;
    }}
    .core-nav {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 10px;
      margin-top: 20px;
    }}
    .core-nav a {{
      display: block;
      padding: 12px 14px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfd;
      color: var(--blue);
      text-decoration: none;
      font-weight: 650;
      font-size: 13px;
    }}
    .core-group {{
      margin-top: 34px;
      padding: 24px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #ffffff;
      box-shadow: 0 14px 34px rgba(24, 33, 47, .07);
    }}
    .core-group + .core-group {{
      margin-top: 42px;
    }}
    .group-head {{
      display: flex;
      justify-content: space-between;
      gap: 18px;
      align-items: flex-start;
      margin-bottom: 18px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--line);
    }}
    .group-head h2 {{
      margin: 0 0 6px;
      font-size: 24px;
      line-height: 1.2;
    }}
    .group-head p {{
      margin: 0;
      color: var(--muted);
      font-size: 14px;
      line-height: 1.6;
    }}
    .group-count {{
      flex: 0 0 auto;
      padding: 6px 10px;
      border-radius: 999px;
      background: #eef6f2;
      color: var(--green);
      font-size: 12px;
      font-weight: 700;
    }}
    .core-grid {{
      display: grid;
      grid-template-columns: minmax(0, 1fr);
      gap: 22px;
    }}
    .card {{
      display: grid;
      gap: 16px;
      padding: 20px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbfcfe;
      scroll-margin-top: 92px;
      transition: border-color .2s ease, box-shadow .2s ease, background .2s ease;
    }}
    .card.jump-highlight {{
      border-color: var(--blue);
      background: #f3f9fd;
      box-shadow: 0 0 0 4px rgba(36, 106, 147, .16), 0 16px 36px rgba(24, 33, 47, .12);
    }}
    .card header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 10px;
    }}
    .card h3 {{
      margin: 0;
      font-size: 20px;
      overflow-wrap: anywhere;
    }}
    .meta-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      color: var(--muted);
      font-size: 12px;
    }}
    code {{
      padding: 1px 5px;
      border: 1px solid #dbe2ea;
      border-radius: 6px;
      background: #f5f7fa;
      font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
      font-size: .92em;
      overflow-wrap: anywhere;
    }}
    .badge {{
      flex: 0 0 auto;
      padding: 5px 8px;
      border-radius: 999px;
      color: #fff;
      background: var(--green);
      font-size: 11px;
      white-space: nowrap;
    }}
    .badge.yes {{ background: var(--blue); }}
    .badge.maybe {{ background: var(--gold); }}
    .badge.no {{ background: var(--green); }}
    dl {{
      display: grid;
      grid-template-columns: 88px minmax(0, 1fr);
      gap: 8px 10px;
      margin: 0;
      font-size: 13px;
      line-height: 1.55;
    }}
    dt {{ color: var(--muted); }}
    dd {{ margin: 0; overflow-wrap: anywhere; }}
    .risk {{
      padding-left: 10px;
      border-left: 3px solid var(--gold);
      color: #59472e;
      font-size: 13px;
      line-height: 1.55;
    }}
    .shape-note {{
      padding: 12px 14px;
      border: 1px solid #dce7ee;
      border-radius: 8px;
      background: #f7fbfd;
      color: #344054;
      font-size: 13px;
      line-height: 1.65;
    }}
    .code-block {{
      margin: 0;
      padding: 14px;
      max-height: 360px;
      overflow: auto;
      border: 1px solid #d8e0ea;
      border-radius: 8px;
      background: #111827;
      color: #eef2f7;
      font-size: 12px;
      line-height: 1.55;
      white-space: pre;
    }}
    .code-block code {{
      padding: 0;
      border: 0;
      background: transparent;
      color: inherit;
      font-size: inherit;
    }}
    .stage-table {{
      min-width: 0;
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow: hidden;
    }}
    .stage-row {{
      display: grid;
      grid-template-columns: 150px minmax(180px, .9fr) minmax(0, 1.4fr);
      border-top: 1px solid var(--line);
    }}
    .stage-row:first-child {{
      border-top: 0;
      background: #eaf1f6;
      color: #20364c;
      font-weight: 700;
    }}
    .stage-row span {{
      padding: 10px;
      border-left: 1px solid var(--line);
      font-size: 12px;
      line-height: 1.5;
      overflow-wrap: anywhere;
    }}
    .stage-row span:first-child {{
      border-left: 0;
    }}
    .module-grid {{
      display: grid;
      gap: 10px;
    }}
    .module-row {{
      padding: 12px 0;
      border-top: 1px solid var(--line);
    }}
    .module-row h3 {{
      margin: 0 0 6px;
      font-size: 15px;
      overflow-wrap: anywhere;
    }}
    .module-row p {{
      margin: 0;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.5;
    }}
    .table-wrap {{
      overflow-x: auto;
      border: 1px solid var(--line);
      border-radius: 8px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      min-width: 1120px;
      background: #fff;
    }}
    th, td {{
      padding: 9px 10px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
      font-size: 12px;
      line-height: 1.45;
    }}
    th {{
      position: sticky;
      top: 65px;
      background: #eaf1f6;
      color: #20364c;
      z-index: 2;
    }}
    td {{ color: #2e3a49; }}
    .hidden {{ display: none; }}
    @media (max-width: 980px) {{
      .layout {{ grid-template-columns: 1fr; }}
      aside {{ position: static; height: auto; }}
      main {{ padding: 16px; }}
      .toolbar, .stats, .core-nav {{ grid-template-columns: 1fr; }}
      .hero h2 {{ font-size: 32px; }}
      .stage-row {{ grid-template-columns: 1fr; }}
      .stage-row span {{ border-left: 0; border-top: 1px solid var(--line); }}
      .stage-row span:first-child {{ border-top: 0; }}
    }}
  </style>
</head>
<body>
  <div class="layout">
    <aside>
      <h1>变量图谱</h1>
      <p>从真实源码生成，解释变量是什么、长什么样、有什么作用，以及在模型链路中如何变化。</p>
      <a href="#overview">总览</a>
      <a href="#lifecycle">Agent 生命周期</a>
      <a href="#core">核心变量分组</a>
      <div class="subnav">{core_nav}</div>
      <a href="#modules">模块变量地图</a>
      <a href="#index">全量变量索引</a>
    </aside>
    <main>
      <section class="hero" id="overview">
        <h2>resume_agent_platform 变量图谱</h2>
        <p>双层文档：正文解释关键业务、状态、接口、持久化和模型变量；附录保留 AST 全量索引。生成时间：{html.escape(summary['generated_at'])}</p>
        <div class="stats">
          <div class="stat"><b>{summary['total_variables']}</b><span>全量变量/字段/符号</span></div>
          <div class="stat"><b>{summary['core_variables']}</b><span>核心变量命中</span></div>
          <div class="stat"><b>{summary['model_related']}</b><span>模型上下文相关</span></div>
          <div class="stat"><b>{summary['sensitive_variables']}</b><span>敏感变量已脱敏</span></div>
          <div class="stat"><b>{summary['modules']}</b><span>覆盖源码文件</span></div>
        </div>
      </section>

      <div class="toolbar" aria-label="全量变量筛选">
        <input id="search" type="search" placeholder="搜索变量；输入核心变量名会自动跳转，例如 tool_events">
        <select id="kind"><option value="">全部类别</option>{kind_options}</select>
        <select id="module"><option value="">全部模块</option>{module_options}</select>
        <select id="model"><option value="">模型关系</option><option value="是">是</option><option value="可能">可能</option><option value="否">否</option></select>
        <div id="searchStatus" class="search-hint">搜索会筛选底部索引；输入完整核心变量名会自动跳到对应卡片。</div>
      </div>

      <section class="panel">
        <h2>分类概览</h2>
        <div class="chips">{kind_chips}</div>
      </section>

      <section class="panel" id="lifecycle">
        <h2>Agent 变量生命周期</h2>
        <div class="flow">{lifecycle}</div>
      </section>

      <section class="panel" id="core">
        <h2>核心变量分组</h2>
        <p>按 Agent 主链路、模型上下文、前后端持久化、诊断与 RAG 分段阅读。每张卡片都保留完整示例和阶段变化，重点看变量在不同阶段“长什么样”。</p>
        <div class="core-nav">{core_nav}</div>
      </section>
      {core_sections}

      <section class="panel" id="modules">
        <h2>模块变量地图</h2>
        <div class="module-grid">{module_rows}</div>
      </section>

      <section class="panel" id="index">
        <h2>全量变量索引</h2>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>名称</th><th>类别</th><th>文件</th><th>行</th><th>形状</th><th>含义</th><th>模型</th><th>置信度</th>
              </tr>
            </thead>
            <tbody>{index_rows}</tbody>
          </table>
        </div>
      </section>
    </main>
  </div>
  <script>
    const search = document.getElementById("search");
    const kind = document.getElementById("kind");
    const moduleSelect = document.getElementById("module");
    const model = document.getElementById("model");
    const searchStatus = document.getElementById("searchStatus");
    const rows = Array.from(document.querySelectorAll("tbody tr"));
    const coreCards = Array.from(document.querySelectorAll("[data-var-name]"));
    let jumpTimer = null;
    let highlightTimer = null;
    function normalized(value) {{
      return value.trim().toLowerCase();
    }}
    function applyFilters() {{
      const q = normalized(search.value);
      const selectedKind = kind.value;
      const selectedModule = moduleSelect.value;
      const selectedModel = model.value;
      rows.forEach((row) => {{
        const okSearch = !q || row.dataset.search.includes(q);
        const okKind = !selectedKind || row.dataset.kind === selectedKind;
        const okModule = !selectedModule || row.dataset.module === selectedModule;
        const okModel = !selectedModel || row.dataset.model === selectedModel;
        row.classList.toggle("hidden", !(okSearch && okKind && okModule && okModel));
      }});
      scheduleJump();
    }}
    function findCoreCard(q) {{
      if (!q) return null;
      return coreCards.find((card) => card.dataset.varName === q || card.dataset.varAlias.toLowerCase() === q);
    }}
    function jumpToCoreMatch() {{
      const q = normalized(search.value);
      const target = findCoreCard(q);
      if (!target) {{
        searchStatus.textContent = q ? "已筛选底部索引；没有匹配到核心变量卡片。" : "搜索会筛选底部索引；输入完整核心变量名会自动跳到对应卡片。";
        return;
      }}
      coreCards.forEach((card) => card.classList.remove("jump-highlight"));
      target.scrollIntoView({{ behavior: "smooth", block: "start" }});
      target.classList.add("jump-highlight");
      searchStatus.textContent = `已跳转到核心变量：${{target.dataset.varAlias}}`;
      if (target.id) {{
        history.replaceState(null, "", "#" + target.id);
      }}
      window.clearTimeout(highlightTimer);
      highlightTimer = window.setTimeout(() => target.classList.remove("jump-highlight"), 2200);
    }}
    function scheduleJump() {{
      window.clearTimeout(jumpTimer);
      jumpTimer = window.setTimeout(jumpToCoreMatch, 350);
    }}
    [search, kind, moduleSelect, model].forEach((node) => node.addEventListener("input", applyFilters));
    search.addEventListener("keydown", (event) => {{
      if (event.key === "Enter") {{
        event.preventDefault();
        window.clearTimeout(jumpTimer);
        jumpToCoreMatch();
      }}
    }});
  </script>
</body>
</html>
"""


def render_core_group(group: dict[str, Any]) -> str:
    cards = "\n".join(render_core_card(record) for record in group["records"])
    return f"""
<section class="core-group" id="core-{html.escape(group['id'])}">
  <div class="group-head">
    <div>
      <h2>{html.escape(group['title'])}</h2>
      <p>{html.escape(group['description'])}</p>
    </div>
    <span class="group-count">{len(group['records'])} 个变量</span>
  </div>
  <div class="core-grid">{cards}</div>
</section>"""


def render_stage_rows(record: VariableRecord) -> str:
    rows = ['<div class="stage-row"><span>阶段</span><span>变量形态</span><span>说明</span></div>']
    for stage in record.model_stage_flow:
        rows.append(
            "<div class=\"stage-row\">"
            f"<span>{html.escape(stage.get('stage', ''))}</span>"
            f"<span><code>{html.escape(stage.get('shape', ''))}</code></span>"
            f"<span>{html.escape(stage.get('detail', ''))}</span>"
            "</div>"
        )
    return "\n".join(rows)


def render_core_card(record: VariableRecord) -> str:
    model_class = {"是": "yes", "可能": "maybe", "否": "no"}.get(record.model_visibility, "no")
    risks = "；".join(record.risks)
    example_block = record.example_block or "无直接示例"
    anchor = html_anchor(record.name)
    alias = clean_name(record.name)
    return f"""
<article class="card" id="var-{html.escape(anchor)}" data-var-name="{html.escape(alias.lower())}" data-var-alias="{html.escape(alias)}">
  <header>
    <h3><code>{html.escape(record.name)}</code></h3>
    <span class="badge {model_class}">模型：{html.escape(record.model_visibility)}</span>
  </header>
  <div class="meta-row">
    <span>位置 <code>{html.escape(record.file)}:{record.line}</code></span>
    <span>类别 <code>{html.escape(record.kind)}</code></span>
    <span>形状 <code>{html.escape(record.type_shape)}</code></span>
  </div>
  <div class="shape-note">{html.escape(record.shape_notes)}</div>
  <dl>
    <dt>含义</dt><dd>{html.escape(record.meaning)}</dd>
    <dt>作用</dt><dd>{html.escape(record.role)}</dd>
    <dt>创建</dt><dd>{html.escape(record.created_at_flow)}</dd>
    <dt>消费</dt><dd>{html.escape(record.consumed_by)}</dd>
  </dl>
  <pre class="code-block"><code>{html.escape(example_block)}</code></pre>
  <div class="stage-table">{render_stage_rows(record)}</div>
  <dl>
    <dt>模型变化</dt><dd>{html.escape(record.model_lifecycle)}</dd>
    <dt>运行变化</dt><dd>{html.escape(record.changes_over_time)}</dd>
  </dl>
  <div class="risk">{html.escape(risks)}</div>
</article>"""


def render_module_row(row: dict[str, Any]) -> str:
    important = "、".join(f"`{name}`" for name in row["important"]) or "无重点变量"
    kind_text = "，".join(f"{kind}:{count}" for kind, count in row["kinds"].items())
    return f"""
<div class="module-row">
  <h3>{html.escape(row['file'])}</h3>
  <p>变量数：{row['count']}；重点变量：{html.escape(important)}；类别分布：{html.escape(kind_text)}</p>
</div>"""


def render_index_row(record: dict[str, Any]) -> str:
    searchable = " ".join(
        str(record.get(key, ""))
        for key in (
            "name",
            "kind",
            "file",
            "type_shape",
            "meaning",
            "role",
            "model_lifecycle",
            "shape_notes",
            "example_block",
            "model_stage_flow",
        )
    ).lower()
    return f"""
<tr data-search="{html.escape(searchable)}" data-kind="{html.escape(record['kind'])}" data-module="{html.escape(record['file'])}" data-model="{html.escape(record['model_visibility'])}">
  <td><code>{html.escape(record['name'])}</code></td>
  <td>{html.escape(record['kind'])}</td>
  <td><code>{html.escape(record['file'])}</code></td>
  <td>{record['line']}</td>
  <td><code>{html.escape(record['type_shape'])}</code></td>
  <td>{html.escape(record['meaning'])}</td>
  <td>{html.escape(record['model_visibility'])}</td>
  <td>{html.escape(record['confidence'])}</td>
</tr>"""


def xml_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def paragraph(text: str, style: str = "Normal") -> str:
    runs: list[str] = []
    for index, part in enumerate(text.split("\n")):
        if index:
            runs.append("<w:r><w:br/></w:r>")
        preserve = ' xml:space="preserve"' if part.startswith(" ") or part.endswith(" ") else ""
        runs.append(f"<w:r><w:t{preserve}>{xml_escape(part)}</w:t></w:r>")
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{"".join(runs)}</w:p>'


def cell(text: str, width: int, style: str = "TableText", fill: str | None = None) -> str:
    fill_xml = f'<w:shd w:fill="{fill}"/>' if fill else ""
    return (
        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{fill_xml}'
        '<w:tcMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
        '<w:start w:w="120" w:type="dxa"/><w:end w:w="120" w:type="dxa"/></w:tcMar>'
        f"</w:tcPr>{paragraph(text, style)}</w:tc>"
    )


def table(rows: list[list[str]], widths: list[int], header: bool = True) -> str:
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    row_xml: list[str] = []
    for row_index, row in enumerate(rows):
        fill = "E8EEF5" if header and row_index == 0 else None
        style = "TableHeader" if fill else "TableText"
        cells = "".join(cell(value, widths[index], style=style, fill=fill) for index, value in enumerate(row))
        row_xml.append(f"<w:tr>{cells}</w:tr>")
    return (
        '<w:tbl><w:tblPr><w:tblStyle w:val="AtlasTable"/><w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblInd w:w="120" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
        '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="D9DEE8"/>'
        '<w:left w:val="single" w:sz="4" w:color="D9DEE8"/>'
        '<w:bottom w:val="single" w:sz="4" w:color="D9DEE8"/>'
        '<w:right w:val="single" w:sz="4" w:color="D9DEE8"/>'
        '<w:insideH w:val="single" w:sz="4" w:color="D9DEE8"/>'
        '<w:insideV w:val="single" w:sz="4" w:color="D9DEE8"/></w:tblBorders></w:tblPr>'
        f"<w:tblGrid>{grid}</w:tblGrid>{''.join(row_xml)}</w:tbl>"
    )


def create_docx(path: Path, data: dict[str, Any]) -> None:
    summary = data["summary"]
    variables = [VariableRecord(**item) for item in data["variables"]]
    core_groups = grouped_core_records(variables)
    parts: list[str] = [
        paragraph("resume_agent_platform 变量图谱", "Title"),
        paragraph("双层文档：正文解释关键变量，附录保留全量变量索引；核心变量包含完整示例和模型阶段变化。", "Subtitle"),
        paragraph(f"生成时间：{summary['generated_at']}"),
        paragraph("首页摘要", "Heading1"),
        table(
            [
                ["指标", "值"],
                ["项目根目录", summary["project_root"]],
                ["扫描目录", ", ".join(summary["scan_dirs"])],
                ["全量变量/字段/符号", str(summary["total_variables"])],
                ["核心变量命中", str(summary["core_variables"])],
                ["模型上下文相关", str(summary["model_related"])],
                ["敏感变量", f"{summary['sensitive_variables']}（示例已脱敏）"],
            ],
            [2700, 6660],
        ),
        paragraph("阅读说明", "Heading1"),
        paragraph(
            "本文档从真实源码静态扫描生成，并对 Agent、工具、认证、会话、缓存、诊断和前端状态变量做人工规则增强。正文优先服务学习、面试讲解和维护理解；全量索引放在附录。"
        ),
        paragraph("Agent 变量生命周期", "Heading1"),
        table([["阶段", "变量变化"]] + [list(step) for step in build_lifecycle_steps()], [1900, 7460]),
        paragraph("核心变量卡片", "Heading1"),
        paragraph("核心变量按链路分组阅读。每个变量先说明字段结构，再给出多行示例，最后用阶段表展示它在运行时和模型上下文中的形态变化。"),
    ]
    for group in core_groups:
        parts.append(paragraph(group["title"], "Heading2"))
        parts.append(paragraph(group["description"]))
        for record in group["records"]:
            parts.append(paragraph(record.name, "Heading3"))
            parts.append(
                table(
                    [
                        ["字段", "说明"],
                        ["位置", f"{record.file}:{record.line}"],
                        ["类别", record.kind],
                        ["类型/形状", record.type_shape],
                        ["含义", record.meaning],
                        ["作用", record.role],
                        ["字段结构", record.shape_notes],
                        ["创建时机", record.created_at_flow],
                        ["变化方式", record.changes_over_time],
                        ["消费位置", record.consumed_by],
                        ["是否进入模型上下文", record.model_visibility],
                        ["模型中如何变化", record.model_lifecycle],
                        ["风险备注", "；".join(record.risks)],
                    ],
                    [2200, 7160],
                )
            )
            parts.append(paragraph("完整示例", "Heading3"))
            parts.append(paragraph(record.example_block or "无直接示例", "CodeBlock"))
            stage_rows = [["阶段", "变量形态", "说明"]]
            for stage in record.model_stage_flow:
                stage_rows.append([stage.get("stage", ""), stage.get("shape", ""), stage.get("detail", "")])
            parts.append(table(stage_rows, [1600, 3100, 4660]))
    parts.append(paragraph("模块索引", "Heading1"))
    parts.append(
        table(
            [["模块", "变量数", "重点变量"]]
            + [
                [row["file"], str(row["count"]), "、".join(row["important"]) or "无重点变量"]
                for row in data["module_map"]
            ],
            [3500, 1200, 4660],
        )
    )
    parts.append(paragraph("全量变量索引", "Heading1"))
    appendix_rows = [["名称", "类别", "文件:行", "形状", "模型"]]
    for record in variables:
        appendix_rows.append(
            [
                record.name,
                record.kind,
                f"{record.file}:{record.line}",
                record.type_shape,
                record.model_visibility,
            ]
        )
    parts.append(table(appendix_rows, [2100, 1600, 2500, 2300, 860]))
    document_xml = document_template("".join(parts))
    styles_xml = styles_template()
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
    doc_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>"""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types)
        docx.writestr("_rels/.rels", rels)
        docx.writestr("word/document.xml", document_xml)
        docx.writestr("word/styles.xml", styles_xml)
        docx.writestr("word/_rels/document.xml.rels", doc_rels)


def document_template(body: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    {body}
    <w:sectPr>
      <w:pgSz w:w="12240" w:h="15840"/>
      <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>"""


def styles_template() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:color w:val="18212F"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/>
    <w:pPr><w:spacing w:after="200"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:sz w:val="48"/><w:szCs w:val="48"/><w:color w:val="17324D"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Subtitle">
    <w:name w:val="Subtitle"/>
    <w:pPr><w:spacing w:after="160" w:line="300" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:color w:val="667085"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:pPr><w:spacing w:before="360" w:after="200" w:line="300" w:lineRule="auto"/><w:keepNext/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:sz w:val="32"/><w:szCs w:val="32"/><w:color w:val="2E74B5"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:pPr><w:spacing w:before="280" w:after="140" w:line="300" w:lineRule="auto"/><w:keepNext/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:sz w:val="26"/><w:szCs w:val="26"/><w:color w:val="2E74B5"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:pPr><w:spacing w:before="220" w:after="110" w:line="280" w:lineRule="auto"/><w:keepNext/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:sz w:val="22"/><w:szCs w:val="22"/><w:color w:val="17324D"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="CodeBlock">
    <w:name w:val="CodeBlock"/>
    <w:pPr><w:spacing w:after="140" w:line="240" w:lineRule="auto"/><w:ind w:left="240"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="Microsoft YaHei"/><w:sz w:val="17"/><w:szCs w:val="17"/><w:color w:val="253044"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="TableText">
    <w:name w:val="TableText"/>
    <w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:sz w:val="18"/><w:szCs w:val="18"/><w:color w:val="18212F"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="TableHeader">
    <w:name w:val="TableHeader"/>
    <w:pPr><w:spacing w:after="0" w:line="280" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Microsoft YaHei"/><w:b/><w:sz w:val="18"/><w:szCs w:val="18"/><w:color w:val="17324D"/></w:rPr>
  </w:style>
  <w:style w:type="table" w:styleId="AtlasTable">
    <w:name w:val="AtlasTable"/>
    <w:tblPr><w:tblCellMar><w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:start w:w="120" w:type="dxa"/><w:end w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr>
  </w:style>
</w:styles>"""


def write_outputs(data: dict[str, Any]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "variables.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUTPUT_DIR / "variable_atlas.md").write_text(render_markdown(data), encoding="utf-8")
    (OUTPUT_DIR / "index.html").write_text(render_html(data), encoding="utf-8")
    create_docx(OUTPUT_DIR / "variable_atlas.docx", data)
    (OUTPUT_DIR / "README.md").write_text(
        textwrap.dedent(
            """
            # resume_agent_platform 变量图谱

            本目录由 `tools/build_variable_atlas.py` 从头生成，不依赖旧生成器。
            生成器已经支持核心变量的多行示例、字段结构说明和模型/运行阶段变化表。
            推荐优先打开 `index.html` 阅读，界面按 Agent 主链路、模型上下文、前后端持久化、诊断与 RAG 分组。
            在 `index.html` 的搜索框输入完整核心变量名（如 `tool_events`）会自动跳转到对应变量卡片，同时筛选底部全量索引。

            - `index.html`：可搜索、可筛选的主阅读界面，核心变量分组展示
            - `variable_atlas.docx`：整洁阅读版，包含示例代码块和阶段变化表
            - `variable_atlas.md`：Markdown 归档版，适合检索和版本追踪
            - `variables.json`：全量结构化变量索引

            重新生成：

            ```bash
            python3 tools/build_variable_atlas.py
            ```
            """
        ).strip()
        + "\n",
        encoding="utf-8",
    )


def build_data() -> dict[str, Any]:
    all_records: list[VariableRecord] = []
    syntax_errors: list[str] = []
    for path in discover_python_files():
        records, error = scan_file(path)
        all_records.extend(records)
        if error:
            syntax_errors.append(error)
    records = merge_records(sorted(all_records, key=lambda item: (item.file, item.line, item.name, item.kind)))
    return {
        "summary": summarize(records, syntax_errors),
        "lifecycle": [{"title": title, "description": desc} for title, desc in build_lifecycle_steps()],
        "module_map": module_map(records),
        "variables": [record.to_json() for record in records],
    }


def main() -> int:
    data = build_data()
    write_outputs(data)
    summary = data["summary"]
    print(f"Generated {summary['total_variables']} variable records into {OUTPUT_DIR}")
    if summary["syntax_errors"]:
        print("Syntax errors:")
        for error in summary["syntax_errors"]:
            print(f"- {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
