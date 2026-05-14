"""
这个模块是 Agent 平台的运行时核心，负责“想下一步、调工具、汇总回答”的完整流程。

主要职责包括：
1. 准备日志、业务 CSV 路径和通义聊天模型。
2. 提供用户画像、天气、业务报表、知识库检索等工具函数。
3. 用简单规则先做兜底规划，必要时再让模型按 ReAct 风格决定下一步。
4. 以生成器形式持续 yield 事件，让 FastAPI 可以把回答流式推给前端。
5. 把最终回答和工具轨迹写入 state_holder，方便接口层在流结束后持久化消息。

这里的注释会同时解释：
- ReAct 工具调用流程如何落到代码里。
- `yield` 流式输出和 SSE 之间的关系。
- Prompt、工具观察、最终回答之间的数据流怎么串起来。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 让类型标注延迟解析，比如 `dict[str, Any]` 不会在导入时立刻被求值。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

import csv  # 导入 CSV 读取工具；`csv.DictReader(...)` 可以按 CSV 表头把每一行转成字典，适合读取业务报表。详细：`import` 会加载 Python 模块，后面的代码才能使用 `csv` 提供的函数、类或常量。
import json  # 导入 JSON 转换工具；`json.dumps()` 把对象转 JSON 字符串，`json.loads()` 把 JSON 字符串转回字典/列表。详细：`import` 会加载 Python 模块，后面的代码才能使用 `json` 提供的函数、类或常量。
import logging  # 导入日志工具；`logging.getLogger()` 创建日志器，`.info()` 可以把运行过程写进日志文件。详细：`import` 会加载 Python 模块，后面的代码才能使用 `logging` 提供的函数、类或常量。
import os  # 导入环境变量工具；`os.getenv()` 从环境变量读取配置，例如模型名称。详细：`import` 会加载 Python 模块，后面的代码才能使用 `os` 提供的函数、类或常量。
import re  # 导入正则表达式工具；`re.search()` 用正则表达式查找文本，后面用它从模型回复里抓 JSON。详细：`import` 会加载 Python 模块，后面的代码才能使用 `re` 提供的函数、类或常量。
from datetime import datetime  # 导入日期时间类；`datetime.now()` 获取当前本地时间，`datetime.utcnow()` 获取当前 UTC 时间。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from pathlib import Path  # 导入路径处理类；`Path(__file__)` 能处理当前文件路径，`.parents` 可以往上找父目录。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from typing import Any  # 导入任意类型标注；`Any` 表示任意类型，模型返回值和工具结果形状不固定时常用它。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。

from langchain_community.chat_models.tongyi import ChatTongyi  # 导入通义聊天模型客户端；`ChatTongyi(...)` 可以创建模型对象，后面用 `.invoke()` 或 `.stream()` 调模型。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。

from resume_agent_platform.services.cache import CacheService  # 平台缓存服务，用于记录工具轨迹等临时数据。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from resume_agent_platform.services.rag_tool import RagToolService  # RAG 工具适配服务，用于知识库搜索、上传和删除。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。


# 这一段集中定义运行时依赖的文件路径，并确保日志目录存在。
ROOT_DIR = Path(__file__).resolve().parents[1]  # 计算平台项目根目录；`__file__` 是当前文件路径，`Path(...).resolve()` 转绝对路径，`.parents[1]` 取项目根目录。详细：`Path` 是 pathlib 的路径对象；`.resolve()` 转成绝对路径，`.parents[...]` 可以按层级向上找父目录。
BUSINESS_DATA_PATH = ROOT_DIR / "storage" / "data" / "external" / "records.csv"  # pathlib 的 `/` 表示拼路径；这里拼出业务 CSV 文件位置。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
LOG_PATH = ROOT_DIR / "storage" / "logs" / "agent_platform.log"  # 继续用 `/` 拼出日志文件路径。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)  # 确保日志目录存在；`.parent` 取文件所在目录，`.mkdir(...)` 创建目录，`parents=True` 递归创建，`exist_ok=True` 已存在不报错。详细：`.mkdir(...)` 用来创建目录；`parents=True` 会连父目录一起创建，`exist_ok=True` 表示目录已存在也不报错。


# 这一段配置模块级 logger，避免每次实例化 AgentRuntime 都重复添加日志 handler。
logger = logging.getLogger("resume_agent_platform")  # 获取平台统一日志器；`logging.getLogger(名字)` 获取同名 logger，方便全项目统一写日志。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
if not logger.handlers:  # 避免重复添加日志输出器；`logger.handlers` 是已绑定的输出处理器列表，`not` 表示列表为空。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    logger.setLevel(logging.INFO)  # 设置日志最低记录级别；`.setLevel(logging.INFO)` 表示 INFO 及以上级别才会写入日志。详细：`logger` 用来写运行日志；这些日志不会直接返回给前端，但方便开发者排查 Agent 工具调用过程。
    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")  # 创建写入文件的日志处理器；`FileHandler(路径, encoding=...)` 会把日志写到指定文件，UTF-8 支持中文。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    file_handler.setFormatter(  # 设置日志每一行的格式；`.setFormatter(...)` 给日志处理器设置每行日志长什么样。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")  # 创建日志格式模板；`Formatter(...)` 里的 `%(字段)s` 会被时间、级别、名称、消息替换。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    )  # 日志格式设置结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
    logger.addHandler(file_handler)  # 挂载文件日志处理器；`.addHandler(...)` 把文件处理器挂到 logger 上，之后 `logger.info(...)` 才能写到文件。详细：`logger` 用来写运行日志；这些日志不会直接返回给前端，但方便开发者排查 Agent 工具调用过程。


def utc_now() -> str:  # 生成统一格式的 UTC 时间字符串。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    生成统一格式的 UTC 时间字符串。

    Agent 记录工具调用事件时，
    会调用这个函数给每条事件写入 created_at。

    这个函数主要做几件事：
    1. 获取当前 UTC 时间。
    2. 去掉微秒，让日志和事件时间更简洁。
    3. 转成 ISO 字符串。
    4. 在末尾加 Z，表示这是 UTC 时间。
    """

    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"  # 生成 UTC 时间字符串；`datetime.utcnow()` 取当前 UTC 时间，`.replace(microsecond=0)` 清掉微秒，`.isoformat()` 转字符串，`+ "Z"` 表示 UTC。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def safe_json_load(raw_text: str, fallback: dict[str, Any]) -> dict[str, Any]:  # 尝试从模型文本里安全解析 JSON。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    安全解析模型返回的 JSON 文本。

    Agent 让模型规划下一步时，希望模型只返回 JSON，
    但真实模型有时会夹带解释文字，所以需要这个兜底解析函数。

    这个函数主要做几件事：
    1. 先尝试把 raw_text 当作完整 JSON 解析。
    2. 如果失败，就用正则从文本里提取第一个大括号片段。
    3. 再尝试解析提取出的 JSON 片段。
    4. 两次都失败时返回 fallback，保证主流程不中断。
    """

    try:  # 模型理想情况下会直接返回 JSON 字符串。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
        return json.loads(raw_text)  # 直接解析模型返回文本；`json.loads(字符串)` 解析 JSON，如果字符串合法就返回 Python 字典或列表。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    except json.JSONDecodeError:  # 如果模型返回解释文字或格式不标准，直接解析会失败。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
        match = re.search(r"\{.*\}", raw_text, re.S)  # 从文本里寻找 JSON 形状片段；`re.search(模式, 文本, 标志)` 查第一个匹配，`\{.*\}` 抓大括号内容，`re.S` 让 `.` 匹配换行。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if not match:  # 如果文本里没有 JSON 形状的数据，就无法解析。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
            return fallback  # 返回调用方传入的兜底字典，保证主流程不中断。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        try:  # 找到了疑似 JSON 片段后，再尝试解析一次。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
            return json.loads(match.group(0))  # 解析正则抓到的 JSON 片段；`match.group(0)` 取完整匹配文本，再用 `json.loads(...)` 尝试解析。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        except json.JSONDecodeError:  # 第二次解析仍然失败，说明模型输出不是合法 JSON。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
            return fallback  # 返回兜底值，后续会走规则规划而不是模型规划。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


def chunk_to_text(chunk: Any) -> str:  # 把模型返回的各种 chunk 统一转成字符串。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    把模型返回的 chunk 统一转换成字符串。

    调用 LangChain 模型的 invoke() 或 stream() 时，
    返回值可能是带 content 字段的对象，也可能是普通文本。

    这个函数主要做几件事：
    1. 优先读取 chunk.content 字段。
    2. 如果没有 content 字段，就直接使用 chunk 本身。
    3. 如果 content 是列表，就把每一项转成字符串后拼接。
    4. 最终总是返回普通字符串，方便后续拼接和解析。
    """

    content = getattr(chunk, "content", chunk)  # 读取模型 chunk 的正文；`getattr(对象, 属性名, 默认值)` 没有 `content` 属性时返回第三个参数 `chunk`。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    if isinstance(content, list):  # 判断正文是否是列表；`isinstance(值, 类型)` 判断值是不是某种类型。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
        return "".join(str(item) for item in content)  # 把列表正文拼成一个字符串；`"".join(...)` 拼接多个字符串，`str(item)` 把每个列表元素转成字符串。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
    return str(content or "")  # 返回普通字符串正文；`content or ""` 表示 content 为空就用空字符串，`str(...)` 保证返回值一定是字符串。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


# 这个类是平台 Agent 的核心调度器；外部只需要调用 `stream` 方法即可得到事件流。
class AgentRuntime:
    """负责 Agent 的工具规划、工具执行和最终回答生成。"""

    def __init__(self, cache_service: CacheService, rag_tool_service: RagToolService) -> None:  # 注入缓存和 RAG 工具服务。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        初始化 Agent 运行时。

        后端应用创建全局 agent_runtime 时，
        会把缓存服务和 RAG 工具服务注入到这个构造方法。

        这个方法主要做几件事：
        1. 保存 cache_service，后续用于缓存工具轨迹。
        2. 保存 rag_tool_service，后续用于知识库检索。
        3. 从环境变量读取聊天模型名称。
        4. 创建 ChatTongyi 模型客户端，供规划和最终回答使用。
        """

        self.cache_service = cache_service  # 保存缓存服务，后续用于写入工具轨迹。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        self.rag_tool_service = rag_tool_service  # 保存 RAG 工具服务，知识库搜索会通过它完成。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        self.chat_model = ChatTongyi(model=os.getenv("AGENT_CHAT_MODEL", "qwen3-max"))  # 初始化聊天模型客户端；`os.getenv(...)` 取模型名，`ChatTongyi(model=...)` 创建模型对象，后面可调用 `.invoke()` 和 `.stream()`。详细：`ChatTongyi(...)` 会创建通义千问聊天模型客户端；后续可以用 `.invoke()` 一次性调用，或 `.stream()` 流式生成。

    def _user_context_lookup(self, user: dict[str, Any], conversation_id: str) -> dict[str, Any]:  # 返回当前用户和会话上下文。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        工具函数：获取当前登录用户画像。

        当 Agent 需要知道当前用户是谁、角色是什么、默认城市是什么时，
        工具规划流程会调用这个内部方法。

        这个方法主要做几件事：
        1. 接收接口层传入的用户快照 user。
        2. 接收当前 conversation_id。
        3. 从用户快照中提取 ID、用户名、展示名、角色和默认城市。
        4. 返回结构化字典，作为后续工具或模型回答的上下文。
        """

        return {  # 返回标准字典，作为工具观察交给后续 prompt 使用。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
            "user_id": user["id"],  # 用户数据库 ID。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "username": user["username"],  # 登录用户名。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "display_name": user["display_name"],  # 用户展示名。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "role": user["role"],  # 用户角色，例如 user/admin。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "default_city": user["default_city"],  # 用户默认城市，天气工具会用到。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "conversation_id": conversation_id,  # 当前会话 ID，便于追踪工具调用属于哪次对话。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        }  # 用户上下文字典结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。

    def _weather_lookup(self, city: str | None) -> dict[str, Any]:  # 按城市返回模拟天气信息。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        工具函数：查询指定城市的天气信息。

        当用户问题涉及天气、湿度、晴雨或环境维护建议时，
        Agent 会调用这个方法获取天气上下文。

        这个方法主要做几件事：
        1. 接收城市名称 city。
        2. 如果 city 为空，就默认使用上海。
        3. 从静态 weather_map 里查找模拟天气数据。
        4. 返回城市、天气、温度、湿度和维护建议。
        """

        actual_city = city or "上海"  # 如果调用方没有传城市，就默认查询上海。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        weather_map = {  # 静态天气映射表，真实项目里可以替换成外部天气接口。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            "上海": {"天气": "多云", "温度": "22℃", "湿度": "70%", "建议": "注意拖地后及时回充和通风"},  # 上海天气样例。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "北京": {"天气": "晴", "温度": "19℃", "湿度": "42%", "建议": "干燥环境下适合增加滚刷清洁频率"},  # 北京天气样例。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "深圳": {"天气": "阵雨", "温度": "26℃", "湿度": "83%", "建议": "高湿环境下注意水箱和滤网维护"},  # 深圳天气样例。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
        }  # 天气映射表结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
        return {"city": actual_city, **weather_map.get(actual_city, weather_map["上海"])}  # 返回城市和天气信息；`dict.get(key, 默认值)` 查城市天气，`**字典` 会把天气字典展开合并，未知城市用上海作为默认值。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。

    def _business_report_lookup(self, user_id: int, month: str | None) -> dict[str, Any]:  # 按用户和月份读取业务报表。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        工具函数：读取某个用户某个月的业务报表数据。

        当用户问题涉及报告、记录、分析、月度或数据时，
        Agent 会调用这个方法查询本地 CSV 里的业务记录。

        这个方法主要做几件事：
        1. 接收当前登录用户 ID 和可选月份。
        2. 月份为空时默认使用当前年月。
        3. 检查业务 CSV 文件是否存在。
        4. 按用户 ID 和月份扫描 CSV，返回命中记录或未找到原因。
        """

        query_month = month or datetime.now().strftime("%Y-%m")  # 确定要查询的月份；`month or ...` 表示 month 为空就用后面，`datetime.now()` 取当前时间，`.strftime("%Y-%m")` 格式化成年-月。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if not BUSINESS_DATA_PATH.exists():  # 判断业务 CSV 是否存在；`.exists()` 判断路径是否存在，`not` 表示文件不存在时进入。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
            return {"found": False, "reason": "business_csv_missing", "month": query_month}  # 返回结构化失败原因，方便模型解释。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        with BUSINESS_DATA_PATH.open("r", encoding="utf-8") as handle:  # 打开业务 CSV 文件准备读取；`.open("r", encoding=...)` 以只读模式打开文件，`with` 会自动关闭文件。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
            reader = csv.DictReader(handle)  # 创建按表头读取的 CSV 迭代器；`csv.DictReader(文件对象)` 会把每一行变成 `{表头: 单元格值}` 字典。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            for row in reader:  # 逐行扫描业务记录。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
                if row.get("用户ID") == str(user_id) and row.get("时间") == query_month:  # 判断这一行是否匹配用户和月份；`row.get("列名")` 取单元格，`str(user_id)` 把数字 ID 转字符串，`and` 要两个条件都成立。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                    return {"found": True, "month": query_month, "record": row}  # 找到记录后立即返回业务数据。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        return {"found": False, "month": query_month, "reason": "record_not_found"}  # 扫完整个 CSV 仍未命中时返回未找到。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。

    def _knowledge_search(self, query: str, conversation_id: str) -> dict[str, Any]:  # 调用 RAG 知识库检索。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        工具函数：调用 RAG 知识库检索用户问题。

        当 Agent 需要产品知识、文档依据或补充说明时，
        会调用这个方法把问题交给 RagToolService。

        这个方法主要做几件事：
        1. 接收用户问题 query。
        2. 接收当前 conversation_id 作为 RAG 会话上下文。
        3. 调用 rag_tool_service.knowledge_search()。
        4. 返回知识库答案和来源信息。
        """

        return self.rag_tool_service.knowledge_search(query=query, session_id=conversation_id)  # 转发给 RAG 工具服务执行搜索；`对象.方法(参数名=值)` 是关键字参数调用。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def _tool_observation_to_text(self, tool_name: str, payload: dict[str, Any]) -> str:  # 把工具返回值压缩成模型容易读的文本。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        把工具返回结果转换成模型容易阅读的文本。

        每次工具调用完成后，
        Agent 会调用这个方法把结构化观察压缩进后续 prompt。

        这个方法主要做几件事：
        1. 接收工具名和工具返回的 payload。
        2. 如果是知识库检索结果，只保留回答和来源摘要。
        3. 如果是其他工具结果，就完整转成 JSON。
        4. 返回保留中文的 JSON 字符串，供模型继续规划或生成最终回答。
        """

        if tool_name == "knowledge_search":  # 知识库结果可能很长，所以单独提取 answer 和 sources 摘要。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return json.dumps(  # 把精简后的知识库结果转成 JSON 字符串；`json.dumps(对象, ensure_ascii=False)` 会保留中文，方便给模型阅读。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
                {  # 只保留模型回答和来源摘要，减少 prompt 长度。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                    "answer": payload.get("answer"),  # 保存 RAG 回答文本；`payload.get("answer")` 从字典取 answer，没有这个 key 时返回 None，不会报错。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "sources": [  # 来源列表只保留前端和最终回答常用字段。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                        {  # 单条来源摘要。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                            "source": item.get("source"),  # 保存来源文件名；`item.get("source")` 取来源字段，用 get 是为了字段缺失时返回 None。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                            "page": item.get("page"),  # 保存来源页码；`item.get("page")` 取页码，PDF 可能有页码，TXT 可能没有。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                            "snippet": item.get("snippet"),  # 保存命中文本摘要；`item.get("snippet")` 取 snippet 字段。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                        }  # 单条来源摘要结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
                        for item in payload.get("sources", [])  # 列表推导式的 `for item in ...` 会遍历来源列表；`get("sources", [])` 缺失时返回空列表。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
                    ],  # 来源列表结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
                },  # 精简观察对象结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
                ensure_ascii=False,  # 保留中文原文，避免变成 Unicode 转义。详细：这是函数调用里的关键字参数；`ensure_ascii=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # JSON 序列化结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        return json.dumps(payload, ensure_ascii=False)  # 把非知识库工具结果完整转成 JSON 字符串；`json.dumps(...)` 做序列化，`ensure_ascii=False` 保留中文。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    # 工具分发器把模型计划中的 tool_name 映射到真正的 Python 方法。
    def _dispatch_tool(
        self,  # 当前 AgentRuntime 实例。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        tool_name: str,  # 要调用的工具名，例如 weather_lookup。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        arguments: dict[str, Any],  # 工具参数，由规则或模型规划生成。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        user: dict[str, Any],  # 当前用户快照。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        conversation_id: str,  # 当前会话 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    ) -> dict[str, Any]:  # 返回工具执行后的结构化观察。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
        """
        根据工具名称分发到真正的 Python 工具函数。

        Agent 规划阶段决定下一步要调用哪个工具后，
        stream() 会调用这个方法执行具体工具。

        这个方法主要做几件事：
        1. 接收 tool_name、arguments、当前用户和会话 ID。
        2. 根据 tool_name 选择用户画像、天气、业务报表或知识库工具。
        3. 为工具补齐必要上下文，例如当前用户 ID 或默认城市。
        4. 如果工具名不存在，抛出 ValueError 暴露规划错误。
        """

        if tool_name == "user_context_lookup":  # 用户画像工具不需要额外参数。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return self._user_context_lookup(user=user, conversation_id=conversation_id)  # 返回当前用户上下文。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        if tool_name == "weather_lookup":  # 天气工具可以接受 city 参数。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            requested_city = arguments.get("city") or user.get("default_city")  # 优先使用工具参数里的城市，没有就用用户默认城市。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            return self._weather_lookup(requested_city)  # 调用天气查询工具。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        if tool_name == "business_report_lookup":  # 业务报表工具需要用户 ID 和月份。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return self._business_report_lookup(  # 调用 CSV 报表查询。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
                user_id=user["id"],  # 用户 ID 来自当前登录用户，避免前端伪造。详细：这是函数调用里的关键字参数；`user_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                month=arguments.get("month"),  # 月份来自工具参数，没有时工具内部会用当前月份。详细：这是函数调用里的关键字参数；`month=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # 报表查询调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        if tool_name == "knowledge_search":  # 知识库工具需要查询文本和会话上下文。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return self._knowledge_search(  # 调用 RAG 知识库搜索。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
                query=arguments.get("query", ""),  # 查询文本来自参数；缺失时传空字符串避免 KeyError。详细：这是函数调用里的关键字参数；`query=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                conversation_id=conversation_id,  # 当前会话 ID 用于关联 RAG 会话历史。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # 知识库搜索调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        raise ValueError(f"未知工具: {tool_name}")  # 未注册工具直接报错，避免模型调用不存在的能力。详细：`raise` 会主动抛出异常，中断当前正常流程；调用方可以捕获它并转换成更合适的错误响应。

    # 兜底规划用确定性规则判断下一步，保证即使模型规划失败也能继续工作。
    def _fallback_plan(
        self,  # 当前 AgentRuntime 实例。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        query: str,  # 用户本轮问题。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        tool_events: list[dict[str, Any]],  # 已经执行过的工具事件列表。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        user: dict[str, Any],  # 当前用户快照。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    ) -> dict[str, Any]:  # 返回下一步计划，结构通常是 tool 或 final。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
        """
        用确定性规则生成一个兜底工具计划。

        在模型规划前或模型输出不可靠时，
        Agent 会依靠这个方法保证基础工具流程仍然可控。

        这个方法主要做几件事：
        1. 根据用户问题关键词判断是报告类、天气类还是普通知识问题。
        2. 根据 tool_events 判断哪些工具已经调用过，避免重复调用。
        3. 返回下一步要调用的工具名、参数和原因。
        4. 如果已经有足够观察，就返回 final 计划准备生成最终回答。
        """

        query_lower = query.lower()  # 保留小写版本，方便未来扩展英文关键词判断。详细：`.lower()` 会把英文字符串转成小写，方便统一比较 user/admin 这类角色值。
        tool_names = {event["tool_name"] for event in tool_events}  # 集合推导式：提取已经调用过的工具名，方便去重判断。详细：花括号里的 `for ... in ...` 是集合或字典推导式，会遍历数据并生成新的集合/字典结构。
        if any(keyword in query for keyword in ("报告", "记录", "分析", "月度", "数据")):  # 只要问题包含任一报告类关键词，就走业务报表流程。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            if "user_context_lookup" not in tool_names:  # 还没获取用户画像时，先取当前用户信息。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                return {  # 返回一个工具调用计划。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
                    "type": "tool",  # type=tool 表示下一步要调用工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "tool_name": "user_context_lookup",  # 工具名是用户上下文查询。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "arguments": {},  # 这个工具不需要额外参数。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "reason": "先拿到当前用户画像和默认城市。",  # 给前端展示或调试用的调用原因。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                }  # 工具调用计划结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
            if "business_report_lookup" not in tool_names:  # 已有用户画像但还没查业务数据时，继续查报表。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                return {  # 返回业务报表工具计划。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
                    "type": "tool",  # 表示调用工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "tool_name": "business_report_lookup",  # 工具名是业务报表查询。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "arguments": {"month": datetime.now().strftime("%Y-%m")},  # 默认查询当前月份。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "reason": "问题是报告类，需要先取用户月度业务数据。",  # 说明为什么调用这个工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                }  # 工具调用计划结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
            return {"type": "tool", "tool_name": "knowledge_search", "arguments": {"query": query}, "reason": "补充知识库依据。"}  # 报表查完后补充知识库依据。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        if any(keyword in query for keyword in ("天气", "湿度", "晴天", "雨天", "回南天", "干燥")):  # 天气或环境类问题走天气流程。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            if "user_context_lookup" not in tool_names:  # 先拿用户默认城市。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                return {  # 返回用户上下文工具计划。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
                    "type": "tool",  # 表示下一步调用工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "tool_name": "user_context_lookup",  # 工具名是用户上下文查询。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "arguments": {},  # 不需要额外参数。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "reason": "天气相关问题需要先确定用户默认城市。",  # 调用理由。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                }  # 工具调用计划结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
            if "weather_lookup" not in tool_names:  # 有用户上下文后再查天气。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                return {  # 返回天气工具计划。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
                    "type": "tool",  # 表示调用工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "tool_name": "weather_lookup",  # 工具名是天气查询。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "arguments": {"city": user.get("default_city")},  # 默认查用户设置的城市。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                    "reason": "先拿城市天气信息。",  # 调用理由。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                }  # 工具调用计划结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
            return {"type": "tool", "tool_name": "knowledge_search", "arguments": {"query": query}, "reason": "补充设备维护知识。"}  # 天气查完后再查知识库，给出维护建议。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
        if "knowledge_search" not in tool_names:  # 默认流程至少查一次知识库。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
            return {  # 返回知识库检索计划。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。
                "type": "tool",  # 表示下一步调用工具。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "tool_name": "knowledge_search",  # 工具名是知识库搜索。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "arguments": {"query": query},  # 把用户原问题作为检索 query。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "reason": "默认先检索知识库。",  # 调用理由。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            }  # 工具调用计划结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
        return {"type": "final", "answer": "继续整合已有工具结果，生成最终回答。"}  # 已经有足够工具观察时，进入最终回答阶段。详细：`return` 会结束当前函数并把后面的字典交给调用方；FastAPI 会把接口返回的字典自动序列化成 JSON 响应。

    # 下一步规划先走规则兜底；如果规则认为可以收尾，再让模型判断是否还有必要调用工具。
    def _plan_next_step(
        self,  # 当前 AgentRuntime 实例。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        query: str,  # 用户本轮问题。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        history_text: str,  # 最近若干轮历史对话，已拼成文本。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        user: dict[str, Any],  # 当前用户快照。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        tool_events: list[dict[str, Any]],  # 已执行工具事件。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    ) -> dict[str, Any]:  # 返回下一步计划。详细：这是多行函数定义的收尾行；`)` 结束参数列表，`-> 类型` 表示返回值类型提示，最后的冒号表示函数体从下一行缩进开始。
        """
        决定 Agent 下一步是调用工具还是生成最终回答。

        stream() 的工具循环每一轮都会调用这个方法，
        让 Agent 在已有历史和工具观察基础上选择下一步。

        这个方法主要做几件事：
        1. 先调用 _fallback_plan() 得到规则兜底计划。
        2. 如果规则明确要调用工具，就直接返回工具计划。
        3. 如果规则认为可以收尾，再构造 ReAct 风格 prompt 询问模型。
        4. 解析模型 JSON 输出，合法就采用，不合法就回退到兜底计划。
        """

        heuristic_plan = self._fallback_plan(query=query, tool_events=tool_events, user=user)  # 先用确定性规则生成稳妥计划。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if heuristic_plan.get("type") == "tool":  # 如果规则明确要调工具，就直接执行，不再浪费一次模型调用。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return heuristic_plan  # 返回规则计划，保证工具流程可控。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

        scratchpad = "\n".join(  # scratchpad 是 ReAct 里的“中间思考记录”，这里保存已有工具观察。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            f"工具={event['tool_name']} | 参数={json.dumps(event['arguments'], ensure_ascii=False)} | 观察={event['observation']}"  # 每条工具事件压成一行，方便模型阅读。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
            for event in tool_events  # 遍历已经执行过的工具事件。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
        ) or "暂无工具观察。"  # 如果还没有任何工具观察，就给出明确占位文本。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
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
"""  # 规划 prompt 要求模型只输出 JSON，便于后续解析。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        response = self.chat_model.invoke(planner_prompt)  # 同步调用模型，让它判断下一步。详细：`.invoke(...)` 是同步模型调用；会等模型完整返回后再继续执行下一行。
        content = chunk_to_text(response)  # 把 LangChain 返回对象统一转成字符串。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        parsed = safe_json_load(content, {})  # 尝试解析模型输出 JSON；失败时返回空字典。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        if parsed.get("type") in {"tool", "final"}:  # 只有 type 合法时才信任模型输出。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
            return parsed  # 返回模型规划结果。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        return heuristic_plan  # 如果模型输出不合法，就回退到规则给出的 final 计划。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    # stream 是主流程：先发 meta，再循环调工具，最后把模型回答以 token 形式逐段产出。
    def stream(
        self,  # 当前 AgentRuntime 实例。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        user: dict[str, Any],  # 当前登录用户快照。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        conversation_id: str,  # 当前会话 ID。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        query: str,  # 用户本轮输入。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        history_messages: list[dict[str, Any]],  # 当前会话历史消息。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
        state_holder: dict[str, Any],  # 外层传入的可变字典，用于流结束后读取最终答案和工具轨迹。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    ):  # 这是一个生成器函数，会不断 yield 事件字典。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        """
        以事件流形式执行一次完整的 Agent 回答。

        后端 chat_stream() 接口会调用这个生成器，
        并把每个事件转换成 SSE 文本实时推送给前端。

        这个方法主要做几件事：
        1. 初始化本轮回答文本和工具轨迹，并先发送 meta 事件。
        2. 最多循环规划和调用 4 次工具，逐次 yield tool 事件。
        3. 汇总用户、历史消息和工具观察，调用模型流式生成最终回答。
        4. 持续 yield token 事件，最后缓存工具轨迹并发送 done 事件。
        """

        tool_events: list[dict[str, Any]] = []  # 本轮工具调用轨迹，从空列表开始累计。详细：冒号后面是类型标注，说明这个变量预期是什么类型；等号右边是初始值，方便后续代码继续使用。
        state_holder["answer"] = ""  # 初始化最终回答缓存，接口层 finally 里会读取它写入数据库。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        state_holder["tool_events"] = tool_events  # 把工具事件列表放入 state_holder，外层可以拿到完整轨迹。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        yield {  # 第一个事件发送元信息，前端可展示缓存后端等调试信息。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。
            "event": "meta",  # SSE 事件名 meta。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "data": {  # meta 事件的数据体。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "conversation_id": conversation_id,  # 当前会话 ID。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "cache_backend": self.cache_service.backend_name,  # 当前缓存后端，redis 或 fakeredis。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            },  # meta 数据体结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
        }  # meta 事件结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。

        history_text = "\n".join(  # 把最近历史消息拼成文本，给 planner 和 final prompt 作为上下文。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            f"{item['role']}: {item['content']}" for item in history_messages[-8:]  # 只取最后 8 条，避免 prompt 过长。详细：这里同时用了 f-string 和推导式；`{...}` 会替换成变量值，后面的 `for ... in ...` 会遍历列表生成多段文本。
        )  # 历史文本拼接结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
        for _ in range(4):  # 最多规划和调用 4 轮工具，避免模型陷入无限工具循环。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
            plan = self._plan_next_step(  # 生成下一步计划。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
                query=query,  # 传入用户问题。详细：这是函数调用里的关键字参数；`query=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                history_text=history_text,  # 传入历史对话文本。详细：这是函数调用里的关键字参数；`history_text=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                user=user,  # 传入用户上下文。详细：这是函数调用里的关键字参数；`user=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                tool_events=tool_events,  # 传入已执行工具轨迹。详细：这是函数调用里的关键字参数；`tool_events=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # 规划调用结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            if plan.get("type") == "final":  # 如果计划类型是 final，就不再调用工具。详细：`if` 是条件判断语句；条件成立时执行下面缩进的代码，不成立就跳过或进入后面的 `else/elif`。
                break  # 跳出工具循环，进入最终回答阶段。详细：`break` 会立刻跳出当前循环，不再继续后面的循环轮次。

            tool_name = str(plan.get("tool_name", "")).strip()  # 读取工具名并去掉首尾空格，避免模型输出多余空白。详细：`.strip()` 会去掉字符串首尾空格；这里用它清理用户输入、模型输出或 SSE 字段，避免多余空白影响后续判断。
            arguments = plan.get("arguments", {}) or {}  # 读取工具参数；如果是 None 或空值就兜底为空字典。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            reason = str(plan.get("reason", "")).strip()  # 读取工具调用理由，前端展示时更可解释。详细：`.strip()` 会去掉字符串首尾空格；这里用它清理用户输入、模型输出或 SSE 字段，避免多余空白影响后续判断。
            observation_payload = self._dispatch_tool(  # 真正执行工具。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
                tool_name=tool_name,  # 工具名。详细：这是函数调用里的关键字参数；`tool_name=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                arguments=arguments,  # 工具参数。详细：这是函数调用里的关键字参数；`arguments=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                user=user,  # 当前用户。详细：这是函数调用里的关键字参数；`user=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
                conversation_id=conversation_id,  # 当前会话。详细：这是函数调用里的关键字参数；`conversation_id=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
            )  # 工具执行结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            observation_text = self._tool_observation_to_text(tool_name, observation_payload)  # 把工具结果压成适合 prompt 的字符串。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            event = {  # 构造一条标准工具事件。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
                "tool_name": tool_name,  # 工具名。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "arguments": arguments,  # 工具参数。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "reason": reason,  # 工具调用原因。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "observation": observation_text[:1000],  # 工具观察截断到 1000 字，避免前端和 prompt 过长。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "created_at": utc_now(),  # 工具调用时间。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            }  # 工具事件构造结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
            tool_events.append(event)  # 把工具事件追加到本轮轨迹。详细：`.append(...)` 会把一个新元素追加到列表末尾，常用于逐步收集消息、事件或 data 行。
            logger.info(  # 写入工具调用日志，便于排查 Agent 为什么这么回答。详细：`logger` 用来写运行日志；这些日志不会直接返回给前端，但方便开发者排查 Agent 工具调用过程。
                "conversation=%s user=%s tool=%s args=%s",  # 使用 logging 的占位符格式，避免提前拼接字符串。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
                conversation_id,  # 第一个 %s：会话 ID。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                user["username"],  # 第二个 %s：用户名。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                tool_name,  # 第三个 %s：工具名。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
                json.dumps(arguments, ensure_ascii=False),  # 第四个 %s：工具参数 JSON。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。
            )  # 日志写入结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。
            yield {"event": "tool", "data": event}  # 把工具事件推给前端，前端可以实时展示工具轨迹。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。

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
"""  # 最终回答 prompt：把用户、历史和工具观察汇总给模型生成自然语言答复。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
        for chunk in self.chat_model.stream(final_prompt):  # 使用模型流式接口，一边生成一边返回给前端。详细：`for` 会遍历后面的列表、生成器或其他可迭代对象；每一轮都会把当前元素赋值给前面的变量，并执行缩进代码。
            text = chunk_to_text(chunk)  # 把每个流式 chunk 转成普通文本。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            if not text:  # 如果当前 chunk 没有实际文本，就跳过。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
                continue  # 继续等待下一段模型输出。详细：`continue` 会跳过本轮循环剩下的代码，直接进入下一轮循环判断。
            state_holder["answer"] += text  # 累积完整回答，方便流结束后持久化到数据库。详细：`+=` 表示在原变量基础上追加或累加；这里常用于把流式生成的一小段文本拼到完整回答里。
            yield {"event": "token", "data": {"content": text}}  # 产出一个 token 事件，前端会把它拼到助手回答里。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。

        self.cache_service.set_tool_trace(conversation_id, tool_events)  # 把本轮工具轨迹写入缓存，方便后续调试查看。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
        yield {  # 发送 done 事件，表示本轮 Agent 回答结束。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。
            "event": "done",  # SSE 事件名 done。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            "data": {  # done 事件数据体。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "answer": state_holder["answer"],  # 完整助手回答。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
                "tool_events": tool_events,  # 完整工具调用轨迹。详细：这是字典里的一组键值对；冒号左边是 key，冒号右边是 value，FastAPI 返回响应或 SSE 事件时会把这些键值转成 JSON 字段。
            },  # done 数据体结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
        }  # done 事件结束。详细：这是前面多行字典、列表或函数调用的结束符号；它不新增业务逻辑，只是把结构完整闭合起来。
