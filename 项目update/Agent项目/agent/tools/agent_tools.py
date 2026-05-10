"""
这个模块负责定义一组“给 agent 使用的工具函数”。

你可以把这里的每个函数理解成：
“大模型在需要时可以调用的一项能力”。

比如这里的工具包括：
1. 调用 RAG 做知识总结
2. 获取天气
3. 获取用户位置
4. 获取用户 ID
5. 获取当前月份
6. 获取外部业务数据

为什么要把这些函数单独放在一个 `agent_tools.py` 里？
因为 agent 在运行时，通常需要一批可调用的工具。
把工具集中定义在一起，后面注册、维护和扩展都会更方便。
"""

# 导入 `os.path`，用来处理文件路径相关判断。
# 这里后面主要会用到 `os.path.exists(...)`。
import os.path

# 导入项目里统一使用的 logger。
# 如果工具执行过程中出错或查不到数据，就可以记录日志。
from utils.logger_handler import logger

# 导入 `tool` 装饰器。
# 这个装饰器的作用是：
# 把一个普通 Python 函数包装成“可供 agent 调用的工具”。
from langchain_core.tools import tool

# 导入 RAG 总结服务。
# 后面的 `rag_summarize()` 工具函数会直接调用它。
from rag.rag_service import RagSummarizeService

# 导入 random，用来随机返回一些模拟数据。
import random

# 导入 agent 配置。
# 后面读取外部数据文件时，需要从配置里拿文件路径。
from utils.config_handler import agent_conf

# 导入路径工具函数。
# 因为配置里通常是相对路径，真正打开文件前要先转成绝对路径。
from utils.path_tool import get_abs_path


# 在模块加载时，先创建一个 RAG 服务对象。
# 这样后面每次调用 `rag_summarize()` 工具时，就可以直接复用它。
rag = RagSummarizeService()


# 这里准备一组模拟用户 ID。
# 为什么是列表？
# 因为后面的 `get_user_id()` 会从里面随机取一个返回。
user_ids = ['1001','1002', '1003','1004','1005','1006','1007','1008','1008','1010',]


# 这里准备一组模拟月份数据。
# 后面的 `get_current_month()` 会随机返回其中一个月份。
month_arr = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06",
             "2025-07", "2025-08", "2025-09", "2025-10", "2025-11", "2025-12", ]


# 这个字典用来缓存外部数据。
# 为什么要做缓存？
# 因为如果每次调用 `fetch_external_data()` 都重新读文件，
# 会重复做很多无意义的 IO。
#
# 所以这里的策略是：
# 第一次调用时读入内存，后面直接从内存里取。
external_data = {}


@tool(description='根据用户问题调用 RAG 服务，从知识库中检索相关内容并生成总结结果')
def rag_summarize(query: str) -> str:
    """
    RAG 总结工具。

    这个工具做的事情很简单：
    接收用户问题，然后调用 `RagSummarizeService` 返回总结结果。

    Args:
        query (str): 用户输入的问题

    Returns:
        str: RAG 生成的回答或总结
    """
    return rag.rag_summarize(query)


@tool(description='根据城市名称返回天气信息，这里返回的是模拟天气数据')
def get_weather(city: str) -> str:
    """
    天气查询工具。

    目前这个函数没有真正去调用天气 API，
    而是直接返回一段固定格式的模拟天气字符串。

    为什么会这样写？
    在很多 agent Demo 或早期开发阶段，
    会先用“假数据”把工具调用流程跑通，
    等整个链路稳定后，再替换成真实接口。

    Args:
        city (str): 城市名称

    Returns:
        str: 一段天气描述文本
    """
    return f'{city}今日天气晴，气温26摄氏度，降水概率0%，空气质量指数AQI21，整体适合出行'


@tool(description='随机返回一个模拟用户位置')
def get_user_location() -> str:
    """
    获取用户位置工具。

    这个函数目前返回的是随机模拟位置，
    并不是真的通过定位系统获取。

    为什么这里用随机返回？
    因为这通常是为了演示 agent 如何调用工具，
    而不是在这里接入真实定位服务。

    Returns:
        str: 一个模拟城市名称
    """
    return random.choice(['上海','北京','深圳'])


@tool(description='随机返回一个模拟用户 ID')
def get_user_id() -> str:
    """
    获取用户 ID 工具。

    这里会从预设的用户 ID 列表中随机取一个值返回。

    Returns:
        str: 一个模拟用户 ID
    """
    return random.choice(user_ids)


@tool(description='随机返回一个模拟月份')
def get_current_month() -> str:
    """
    获取当前月份工具。

    注意：
    这个函数名字虽然叫“当前月份”，
    但目前实现并不是读取系统真实日期，
    而是从预设月份列表里随机返回一个值。

    这通常说明它是一个演示/模拟工具。

    Returns:
        str: 一个模拟月份字符串，例如 `2025-01`
    """
    return random.choice(month_arr)


def generate_external_data():
    """
    读取外部业务数据文件，并把它整理成内存中的嵌套字典。

    最终生成的数据结构大致如下：

    {
        "user_id": {
            "month": {
                "特征值": xxx,
                "效率值": xxx,
                "消耗值": xxx,
                "对比值": xxx
            }
        }
    }

    为什么要整理成这种“用户 -> 月份 -> 指标” 的结构？
    因为后面查询时，通常会同时给出：
    1. 用户 ID
    2. 月份

    这样设计后，就可以很自然地写成：
    `external_data[user_id][month]`

    Returns:
        None
    """
    # 只有当缓存为空时，才真正读取文件。
    # 这是一种很简单的懒加载 + 缓存写法。
    if not external_data:
        # 先从配置中拿到外部数据文件路径，再转成绝对路径。
        external_data_path = get_abs_path(agent_conf['external_data_path'])

        # 如果文件不存在，直接抛异常。
        # 为什么这里不静默失败？
        # 因为没有这个文件，后面的数据查询一定无法正常工作，
        # 所以让问题尽早暴露出来会更好。
        if not os.path.exists(external_data_path):
            raise FileNotFoundError(f'外部数据文件不存在: {external_data_path}')

        # 读取外部数据文件。
        with open(external_data_path, 'r', encoding = 'utf-8') as f:
            # `[1:]` 的意思是跳过第一行。
            # 一般这样写是为了跳过表头。
            for line in f.readlines()[1:]:
                # 把一行文本按逗号拆开。
                # 拆完后每一列会放进一个列表里。
                arr:list[str] = line.strip().split(',')

                # 下面这些变量分别对应每一列字段。
                # `replace('"', '')` 是为了把字段中可能带的双引号去掉。
                user_id: str = arr[0].replace('"','')
                feature: str = arr[1].replace('"','')
                efficiency: str = arr[2].replace('"','')
                consumables:str = arr[3].replace('"','')
                comparison: str = arr[4].replace('"','')
                time: str = arr[5].replace('"','')

                # 如果这个用户 ID 还没出现过，
                # 就先给它创建一个空字典。
                if user_id not in external_data:
                    external_data[user_id] = {}

                # 把这个用户在某个月份下的指标数据保存进去。
                external_data[user_id][time] = {
                    "特征值": feature,
                    "效率值": efficiency,
                    "消耗值": consumables,
                    "对比值": comparison,
                }


@tool(description='根据用户 ID 和月份，查询外部业务数据并返回对应结果')
def fetch_external_data(user_id: str, month: str) -> str:
    """
    查询外部数据工具。

    调用流程是：
    1. 先确保外部数据已经加载到内存里
    2. 再根据 `user_id` 和 `month` 去字典里取对应数据

    Args:
        user_id (str): 用户 ID
        month (str): 月份，例如 `2025-01`

    Returns:
        str: 查询结果；如果找不到则返回空字符串
    """
    # 先保证数据已经准备好。
    generate_external_data()

    try:
        # 成功时返回这个用户在指定月份下的数据。
        return external_data[user_id][month]
    except KeyError:
        # 如果用户 ID 不存在，或者这个月份不存在，
        # 就会进入这里。
        logger.warning(f'[fetch_external_data] 未找到对应数据，user_id={user_id}, month={month}')
        return ''

@tool(description='无入参，无返回值，调用后触发中间件自动为报告生成的场景动态注入上下文信息吗,为后续提示词切换提供上下文信息')
def fill_context_for_report():
    return 'fill_context_for_report已调用'

if __name__ == '__main__':
    # 直接运行本文件时，做一个简单测试。
    print(fetch_external_data('1001', '2025-01'))
