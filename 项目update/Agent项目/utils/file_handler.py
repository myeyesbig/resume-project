"""
这个模块专门处理“文件相关的小工具”。

目前它主要做几件事：
1. 计算文件的 md5
2. 列出目录下符合指定后缀的文件
3. 使用不同 loader 读取 PDF 或文本文件

你可以把它理解成：
这个文件把一些“和文件打交道”的零散操作集中放在一起了。
"""

import os, hashlib
from utils.logger_handler import logger
from langchain_core.documents import Document
from langchain_community.document_loaders import PyPDFLoader, TextLoader


def get_file_md5_hex(filepath: str):  # 获取文件的 md5 十六进制字符串
    # 这个函数的目标是：
    # 输入一个文件路径，返回这个文件内容对应的 md5 值。
    #
    # md5 常用于：
    # 1. 判断文件内容有没有变化
    # 2. 做简单的去重
    # 3. 做缓存标识

    # 第一步：先检查路径是否存在。
    if not os.path.exists(filepath):
        logger.error(f"[md5] 文件不存在: {filepath}")
        return

    # 第二步：再检查这个路径是不是一个普通文件。
    # 因为一个路径即使存在，也可能是目录。
    if not os.path.isfile(filepath):
        logger.error(f"[md5] 目标不是文件: {filepath}")
        return

    # 创建一个 md5 对象。
    # 后面会把文件内容一块一块喂给它。
    md5_obj = hashlib.md5()

    # 每次读取 4096 字节，也就是 4KB。
    # 这样做可以避免把整个大文件一次性读进内存。
    chunk_size = 4096
    try:
        # 用二进制只读模式打开文件。
        # 计算 md5 时，通常按原始字节读取更合适。
        with open(filepath, 'rb') as f:
            # 这里使用了海象运算符 `:=`。
            # 它表示“读取的同时，把结果赋值给变量 `chunk`”。
            #
            # 当文件被读完时，`f.read(...)` 会返回空内容，
            # `while` 条件就变成 False，循环结束。
            while chunk := f.read(chunk_size):
                # 把这一小块内容更新到 md5 计算对象里。
                md5_obj.update(chunk)

            # 所有内容都处理完之后，
            # `hexdigest()` 会返回 md5 的十六进制字符串结果。
            md5_hex = md5_obj.hexdigest()
            return md5_hex
    except Exception as e:
        # 如果打开文件、读取文件、计算过程出现异常，
        # 这里会记录错误日志并返回 None。
        logger.error(f'计算文件 md5 失败: {filepath}, 错误信息: {str(e)}')
        return None


def listdir_with_allowed_type(path: str, allowed_types: tuple[str]):  # 列出目录下指定后缀类型的文件
    # 这个函数的作用是：
    # 扫描某个目录，并只返回后缀符合要求的文件路径。
    #
    # 比如 `allowed_types` 可以传：
    # ('.txt', '.md', '.pdf')
    files = []

    # 先判断传入路径是不是目录。
    if not os.path.isdir(path):
        logger.error(f'[listdir_with_allowed_type] 目录不存在或不是目录: {path}')
        return allowed_types

    # 遍历目录中的每个项目名称。
    for f in os.listdir(path):
        # `f.endswith(allowed_types)` 的意思是：
        # 只保留文件名后缀在允许范围内的项目。
        if f.endswith(allowed_types):
            # 如果符合条件，就把完整路径加入结果列表。
            files.append(os.path.join(path, f))
    return tuple(files)


def pdf_loader(filepath:str, passwd=None) -> list[Document]:
    # 这个函数想做的事情是：
    # 使用 `PyPDFLoader` 把一个 PDF 文件读取成文档对象列表。
    #
    # 返回值类型标注为 `list[Document]`，
    # 说明它期望返回多个文档对象组成的列表。
    return PyPDFLoader(filepath, passwd).load()


def txt_loader(filepath:str) -> list[Document]:
    # 这个函数负责使用 `TextLoader`
    # 把普通文本文件读取成文档对象列表。
    return TextLoader(filepath, encoding='utf-8').load()
