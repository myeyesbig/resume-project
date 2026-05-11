from __future__ import annotations

import csv
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from langchain_community.chat_models.tongyi import ChatTongyi

from resume_agent_platform.services.cache import CacheService
from resume_agent_platform.services.rag_tool import RagToolService

ROOT_DIR = Path(__file__).resolve().parents[1]
BUSINESS_DATA_PATH = ROOT_DIR / "storage" / "data" / "external" / "records.csv"
LOG_PATH = ROOT_DIR / "storage" / "logs" / "agent_platform.log"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("resume_agent_platform")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    logger.addHandler(file_handler)


def utc_now() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def safe_json_load(raw_text: str, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw_text, re.S)
        if not match:
            return fallback
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return fallback


def chunk_to_text(chunk: Any) -> str:
    content = getattr(chunk, "content", chunk)
    if isinstance(content, list):
        return "".join(str(item) for item in content)
    return str(content or "")


class AgentRuntime:
    def __init__(self, cache_service: CacheService, rag_tool_service: RagToolService) -> None:
        self.cache_service = cache_service
        self.rag_tool_service = rag_tool_service
        self.chat_model = ChatTongyi(model=os.getenv("AGENT_CHAT_MODEL", "qwen3-max"))

    def _user_context_lookup(self, user: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        return {
            "user_id": user["id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "role": user["role"],
            "default_city": user["default_city"],
            "conversation_id": conversation_id,
        }

    def _weather_lookup(self, city: str | None) -> dict[str, Any]:
        actual_city = city or "上海"
        weather_map = {
            "上海": {"天气": "多云", "温度": "22℃", "湿度": "70%", "建议": "注意拖地后及时回充和通风"},
            "北京": {"天气": "晴", "温度": "19℃", "湿度": "42%", "建议": "干燥环境下适合增加滚刷清洁频率"},
            "深圳": {"天气": "阵雨", "温度": "26℃", "湿度": "83%", "建议": "高湿环境下注意水箱和滤网维护"},
        }
        return {"city": actual_city, **weather_map.get(actual_city, weather_map["上海"])}

    def _business_report_lookup(self, user_id: int, month: str | None) -> dict[str, Any]:
        query_month = month or datetime.now().strftime("%Y-%m")
        if not BUSINESS_DATA_PATH.exists():
            return {"found": False, "reason": "business_csv_missing", "month": query_month}
        with BUSINESS_DATA_PATH.open("r", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                if row.get("用户ID") == str(user_id) and row.get("时间") == query_month:
                    return {"found": True, "month": query_month, "record": row}
        return {"found": False, "month": query_month, "reason": "record_not_found"}

    def _knowledge_search(self, query: str, conversation_id: str) -> dict[str, Any]:
        return self.rag_tool_service.knowledge_search(query=query, session_id=conversation_id)

    def _tool_observation_to_text(self, tool_name: str, payload: dict[str, Any]) -> str:
        if tool_name == "knowledge_search":
            return json.dumps(
                {
                    "answer": payload.get("answer"),
                    "sources": [
                        {
                            "source": item.get("source"),
                            "page": item.get("page"),
                            "snippet": item.get("snippet"),
                        }
                        for item in payload.get("sources", [])
                    ],
                },
                ensure_ascii=False,
            )
        return json.dumps(payload, ensure_ascii=False)

    def _dispatch_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        user: dict[str, Any],
        conversation_id: str,
    ) -> dict[str, Any]:
        if tool_name == "user_context_lookup":
            return self._user_context_lookup(user=user, conversation_id=conversation_id)
        if tool_name == "weather_lookup":
            requested_city = arguments.get("city") or user.get("default_city")
            return self._weather_lookup(requested_city)
        if tool_name == "business_report_lookup":
            return self._business_report_lookup(
                user_id=user["id"],
                month=arguments.get("month"),
            )
        if tool_name == "knowledge_search":
            return self._knowledge_search(
                query=arguments.get("query", ""),
                conversation_id=conversation_id,
            )
        raise ValueError(f"未知工具: {tool_name}")

    def _fallback_plan(
        self,
        query: str,
        tool_events: list[dict[str, Any]],
        user: dict[str, Any],
    ) -> dict[str, Any]:
        query_lower = query.lower()
        tool_names = {event["tool_name"] for event in tool_events}
        if any(keyword in query for keyword in ("报告", "记录", "分析", "月度", "数据")):
            if "user_context_lookup" not in tool_names:
                return {
                    "type": "tool",
                    "tool_name": "user_context_lookup",
                    "arguments": {},
                    "reason": "先拿到当前用户画像和默认城市。",
                }
            if "business_report_lookup" not in tool_names:
                return {
                    "type": "tool",
                    "tool_name": "business_report_lookup",
                    "arguments": {"month": datetime.now().strftime("%Y-%m")},
                    "reason": "问题是报告类，需要先取用户月度业务数据。",
                }
            return {"type": "tool", "tool_name": "knowledge_search", "arguments": {"query": query}, "reason": "补充知识库依据。"}
        if any(keyword in query for keyword in ("天气", "湿度", "晴天", "雨天", "回南天", "干燥")):
            if "user_context_lookup" not in tool_names:
                return {
                    "type": "tool",
                    "tool_name": "user_context_lookup",
                    "arguments": {},
                    "reason": "天气相关问题需要先确定用户默认城市。",
                }
            if "weather_lookup" not in tool_names:
                return {
                    "type": "tool",
                    "tool_name": "weather_lookup",
                    "arguments": {"city": user.get("default_city")},
                    "reason": "先拿城市天气信息。",
                }
            return {"type": "tool", "tool_name": "knowledge_search", "arguments": {"query": query}, "reason": "补充设备维护知识。"}
        if "knowledge_search" not in tool_names:
            return {
                "type": "tool",
                "tool_name": "knowledge_search",
                "arguments": {"query": query},
                "reason": "默认先检索知识库。",
            }
        return {"type": "final", "answer": "继续整合已有工具结果，生成最终回答。"}

    def _plan_next_step(
        self,
        query: str,
        history_text: str,
        user: dict[str, Any],
        tool_events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        heuristic_plan = self._fallback_plan(query=query, tool_events=tool_events, user=user)
        if heuristic_plan.get("type") == "tool":
            return heuristic_plan

        scratchpad = "\n".join(
            f"工具={event['tool_name']} | 参数={json.dumps(event['arguments'], ensure_ascii=False)} | 观察={event['observation']}"
            for event in tool_events
        ) or "暂无工具观察。"
        planner_prompt = f"""
你是一个 ReAct 风格的客服 Agent。每一轮只能返回一个 JSON，决定下一步：
1. 调用一个工具
2. 直接结束并准备回答

可用工具：
- user_context_lookup(): 获取当前登录用户画像
- weather_lookup(city): 获取城市天气
- business_report_lookup(month): 获取当前用户月度业务数据
- knowledge_search(query): 调用 RAG 知识检索

返回格式：
{{"type":"tool","tool_name":"knowledge_search","arguments":{{"query":"..."}},"reason":"为什么要调这个工具"}}
或
{{"type":"final","answer":"一句话说明可以收尾"}}

当前用户：
{json.dumps(user, ensure_ascii=False)}

历史对话：
{history_text or "暂无历史"}

用户问题：
{query}

已有观察：
{scratchpad}
"""
        response = self.chat_model.invoke(planner_prompt)
        content = chunk_to_text(response)
        parsed = safe_json_load(content, {})
        if parsed.get("type") in {"tool", "final"}:
            return parsed
        return heuristic_plan

    def stream(
        self,
        user: dict[str, Any],
        conversation_id: str,
        query: str,
        history_messages: list[dict[str, Any]],
        state_holder: dict[str, Any],
    ):
        tool_events: list[dict[str, Any]] = []
        state_holder["answer"] = ""
        state_holder["tool_events"] = tool_events
        yield {
            "event": "meta",
            "data": {
                "conversation_id": conversation_id,
                "cache_backend": self.cache_service.backend_name,
            },
        }

        history_text = "\n".join(
            f"{item['role']}: {item['content']}" for item in history_messages[-8:]
        )
        for _ in range(4):
            plan = self._plan_next_step(
                query=query,
                history_text=history_text,
                user=user,
                tool_events=tool_events,
            )
            if plan.get("type") == "final":
                break

            tool_name = str(plan.get("tool_name", "")).strip()
            arguments = plan.get("arguments", {}) or {}
            reason = str(plan.get("reason", "")).strip()
            observation_payload = self._dispatch_tool(
                tool_name=tool_name,
                arguments=arguments,
                user=user,
                conversation_id=conversation_id,
            )
            observation_text = self._tool_observation_to_text(tool_name, observation_payload)
            event = {
                "tool_name": tool_name,
                "arguments": arguments,
                "reason": reason,
                "observation": observation_text[:1000],
                "created_at": utc_now(),
            }
            tool_events.append(event)
            logger.info(
                "conversation=%s user=%s tool=%s args=%s",
                conversation_id,
                user["username"],
                tool_name,
                json.dumps(arguments, ensure_ascii=False),
            )
            yield {"event": "tool", "data": event}

        final_prompt = f"""
你是一个面向扫地机器人场景的多工具智能客服 Agent。
请基于下面的工具观察和历史对话，用中文输出最终答复。

当前用户：
{json.dumps(user, ensure_ascii=False)}

历史对话：
{history_text or "暂无历史"}

用户问题：
{query}

工具观察：
{json.dumps(tool_events, ensure_ascii=False, indent=2)}

要求：
1. 语气专业、自然、可执行。
2. 如果是报告类问题，回答用 Markdown 分段。
3. 如果工具信息不足，要明确说明不足点。
"""
        for chunk in self.chat_model.stream(final_prompt):
            text = chunk_to_text(chunk)
            if not text:
                continue
            state_holder["answer"] += text
            yield {"event": "token", "data": {"content": text}}

        self.cache_service.set_tool_trace(conversation_id, tool_events)
        yield {
            "event": "done",
            "data": {
                "answer": state_holder["answer"],
                "tool_events": tool_events,
            },
        }
