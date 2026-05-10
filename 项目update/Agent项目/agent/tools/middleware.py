from collections.abc import Callable

from langchain.agents import AgentState
from langchain.agents.middleware import wrap_tool_call, before_model, dynamic_prompt, ModelRequest
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.types import Command

from utils.logger_handler import logger
from utils.prompt_loader import load_report_prompts, load_system_prompts


@wrap_tool_call
def monitor_tool(
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    """
    监控工具调用过程。

    这个中间件会在工具执行前后打日志，
    同时在某些特定工具被调用时，修改 runtime.context 中的状态。
    """
    tool_name = request.tool_call["name"]
    tool_args = request.tool_call["args"]

    logger.info(f"[tool_monitor] 开始调用工具: {tool_name}")
    logger.info(f"[tool_monitor] 工具参数: {tool_args}")

    try:
        result = handler(request)
        logger.info(f"[tool_monitor] 工具执行成功: {tool_name}")

        # 这里是关键修复点：
        # 真正注册到 agent 的工具名是 `fill_context_for_report`，
        # 不是 `file_context_for_report`。
        #
        # 只有当这个工具被调用后，我们才把 report 标记设为 True，
        # 后面的动态 prompt 才会切换到报告 prompt。
        if tool_name == "fill_context_for_report":
            request.runtime.context["report"] = True
            logger.info("[tool_monitor] 已将 runtime.context['report'] 设为 True")

        return result
    except Exception as e:
        logger.error(f"[tool_monitor] 工具执行失败: {tool_name}, 错误信息: {e}", exc_info=True)
        raise e


@before_model
def log_before_model(
        state: AgentState,
        runtime: Runtime,
):
    """
    在模型真正调用前记录一些调试日志。
    """
    message_count = len(state["messages"])
    logger.info(f"[log_before_model] 本轮模型调用前，消息数量: {message_count}")

    latest_message = state["messages"][-1]
    latest_content = getattr(latest_message, "content", "")
    if isinstance(latest_content, str):
        latest_content = latest_content.strip()

    logger.debug(
        f"[log_before_model] 最新消息类型: {type(latest_message).__name__} | 内容: {latest_content}"
    )

    return None


@dynamic_prompt
def report_prompt_switch(request: ModelRequest):
    """
    根据 runtime.context 中的状态，动态切换 system prompt。

    当 `report=True` 时，使用报告生成专用 prompt；
    否则继续使用默认 system prompt。
    """
    is_report = request.runtime.context.get("report", False)

    if is_report:
        print("report_prompt_switch已经执行")
        logger.info("[report_prompt_switch] 已切换到 report prompt")
        return load_report_prompts()

    logger.info("[report_prompt_switch] 当前仍使用默认 system prompt")
    return load_system_prompts()
