"""
这个模块专门负责“创建和配置日志对象”。

你可以把日志理解成程序运行时留下的“记录”：
程序做了什么、哪里报错了、哪一步执行到了哪里，
都可以通过日志看到。

这个文件主要做三件事：
1. 确定日志文件保存到哪里
2. 定义日志输出格式
3. 提供 `get_logger()` 函数，统一创建 logger

这样项目里其他模块就不用各自重复写日志配置了，
直接复用这里的 logger 就行。
"""

import logging
import os
from datetime import datetime

from utils.path_tool import get_abs_path

# 这里指定日志目录的位置。
# `get_abs_path('logs')` 的意思是：
# 去项目根目录下找（或创建）一个 `logs` 文件夹。
LOG_ROOT = get_abs_path('logs')

# `os.makedirs(...)` 用来创建目录。
# `exist_ok=True` 的意思是：
# 如果目录已经存在，也不要报错。
os.makedirs(LOG_ROOT, exist_ok=True)

# 这里统一定义日志格式。
# 后面无论日志打印到控制台，还是写入文件，
# 都会尽量使用这套格式。
DEFAULT_LOGGING_FORMAT = logging.Formatter(
    # 各字段说明：
    # %(asctime)s   -> 日志时间
    # %(name)s      -> logger 的名字
    # %(levelname)s -> 日志级别，比如 INFO / ERROR / DEBUG
    # %(filename)s  -> 产生日志的文件名
    # %(lineno)d    -> 产生日志的代码行号
    # %(message)s   -> 日志正文
    '%(asctime)s - %(name)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s'
)


def get_logger(
        name: str = 'agent',
        console_level: int = logging.INFO,
        file_level: int = logging.DEBUG,
        log_file=None
) -> logging.Logger:
    """
    创建并返回一个 logger 对象。

    这个函数会给 logger 配置两种输出方式：
    1. 输出到控制台
    2. 输出到日志文件

    Args:
        name (str): logger 名称
        console_level (int): 控制台显示日志的最低级别
        file_level (int): 文件保存日志的最低级别
        log_file: 日志文件路径；如果不传，则自动生成

    Returns:
        logging.Logger: 配置完成的 logger 对象
    """
    # `logging.getLogger(name)` 的意思是：
    # 按名字拿一个 logger。
    #
    # 如果这个名字对应的 logger 已经存在，
    # 这里会直接返回那个已有对象；
    # 如果还不存在，就会创建一个新的。
    logger = logging.getLogger(name)

    # 先把 logger 自身级别设为 DEBUG。
    # 这样 logger 本体尽量不过滤信息，
    # 后续由具体的 handler 决定哪些日志真的要输出。
    logger.setLevel(logging.DEBUG)

    # 这一步是为了避免重复添加 handler。
    #
    # 因为同一个 logger 如果被多次配置，
    # 一条日志可能会被打印很多遍。
    # 所以如果它已经有 handler，就直接返回。
    if logger.handlers:
        return logger

    # 创建控制台 handler。
    # 它负责把日志输出到终端。
    console_handler = logging.StreamHandler()

    # 设置控制台输出的最低日志级别。
    console_handler.setLevel(console_level)

    # 设置控制台输出格式。
    console_handler.setFormatter(DEFAULT_LOGGING_FORMAT)

    # 把控制台 handler 挂到 logger 上。
    logger.addHandler(console_handler)

    # 如果外部没有传入日志文件路径，
    # 这里就自动生成一个默认文件名。
    if not log_file:
        # 文件名格式类似：
        # agent_20260408153000.log
        #
        # 这样带时间戳的命名可以尽量避免覆盖旧日志。
        log_file = os.path.join(LOG_ROOT, f'{name}_{datetime.now().strftime("%Y%m%d%H%M%S")}.log')

    # 创建文件 handler。
    # 它负责把日志写入到文件里。
    file_handler = logging.FileHandler(log_file, encoding='utf-8')

    # 设置文件日志的最低级别。
    file_handler.setLevel(file_level)

    # 设置文件日志格式。
    file_handler.setFormatter(DEFAULT_LOGGING_FORMAT)

    # 把文件 handler 挂到 logger 上。
    logger.addHandler(file_handler)

    return logger


# 在模块加载时就创建一个默认 logger。
# 这样其他文件只要写：
# from utils.logger_handler import logger
# 就可以直接使用。
logger = get_logger(name='agent')


if __name__ == '__main__':
    # 下面是几个不同日志级别的简单演示。
    logger.info('信息日志')
    logger.error('错误日志')
    logger.warning('警告日志')
    logger.debug('调试日志')
