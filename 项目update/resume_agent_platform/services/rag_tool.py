"""
这个模块是 Agent 平台和 `resume_rag` 知识库服务之间的适配层。

主要职责包括：
1. 调用 `resume_rag.core.service.get_rag_service()` 获取底层 RAG 服务单例。
2. 给 Agent 暴露更贴合“工具调用”的方法名，例如 knowledge_search。
3. 把上传、删除、知识库摘要这些管理能力转发给底层 RAG 服务。

这里单独做一层包装，是为了让 Agent 运行时不用直接依赖 `resume_rag` 的内部实现。
以后如果换知识库服务，只需要改这个适配层，Agent 主流程可以少动。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 会把类型标注延迟解析，适合 `dict[str, Any]` 这种 Python 新写法。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

import sys  # 导入 Python 运行时路径工具；`sys.path` 是 Python 查找模块的路径列表，后面会往里面插入项目根目录。详细：`import` 会加载 Python 模块，后面的代码才能使用 `sys` 提供的函数、类或常量。
from pathlib import Path  # 导入路径处理工具；`Path(__file__)` 能把当前文件路径变成路径对象，再用 `.resolve()`、`.parents` 找到项目根目录。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from typing import Any, Sequence  # 导入类型标注工具；`Any` 表示任意类型，`Sequence` 表示有顺序的集合，比如 list、tuple。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。


# 这一段把工作区根目录加入 import 搜索路径，解决从不同启动目录运行时找不到包的问题。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 计算工作区根目录；`__file__` 是当前文件路径，`Path(...).resolve()` 转绝对路径，`.parents[2]` 取向上第 3 层目录。详细：`Path` 是 pathlib 的路径对象；`.resolve()` 转成绝对路径，`.parents[...]` 可以按层级向上找父目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 判断根目录是否还没加入导入路径；`str(...)` 把 Path 转成字符串，`in sys.path` 判断是否已存在。详细：`if` 会根据条件决定是否执行下面缩进代码；`not` 表示取反，原本为 False 的值会被当成 True 进入分支。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 把项目根目录插到导入路径最前面；`list.insert(位置, 值)` 插入列表，位置 0 表示本地源码优先。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。

from resume_rag.core.service import get_rag_service  # 导入底层 RAG 服务工厂；`get_rag_service()` 调用后会拿到知识库服务对象。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。


# 这个类负责把 RAG 包装成 Agent 工具；`RagToolService` 只做转发和命名适配，不重复实现 RAG 细节。
class RagToolService:  # 定义 RAG 工具服务类；`class` 定义一个类，这里把 RAG 服务包装成 Agent 能调用的工具服务。详细：`class` 用来定义类；继承 `BaseModel` 常用于请求体校验，继承 `SQLModel, table=True` 会映射成数据库表。
    """把底层 RAG 服务包装成 Agent 可以调用的工具服务。"""

    def __init__(self) -> None:  # 初始化 RAG 工具服务对象；`__init__` 是构造方法，执行 `RagToolService()` 时会自动运行。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        初始化 RAG 工具适配服务。

        后端创建全局 rag_tool_service 时，
        会执行这个构造方法拿到底层知识库服务。

        这个方法主要做几件事：
        1. 调用 get_rag_service() 获取 resume_rag 的服务单例。
        2. 把底层服务保存到 self.rag。
        3. 让后续知识检索、上传、删除都复用同一个服务对象。
        4. 把 Agent 平台和 RAG 内部实现隔离开。
        """

        self.rag = get_rag_service()  # 获取并保存底层 RAG 服务；`get_rag_service()` 返回服务对象，`self.rag = ...` 把它保存到当前对象方便复用。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

    def knowledge_search(self, query: str, session_id: str) -> dict[str, Any]:  # 定义知识库搜索工具；`query` 是问题文本，`session_id` 是会话 ID，返回值是字典。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        调用底层 RAG 服务回答知识库问题。

        AgentRuntime 需要检索知识库时，
        会把用户问题和当前会话 ID 传给这个方法。

        这个方法主要做几件事：
        1. 接收用户问题 query。
        2. 接收当前聊天会话 session_id。
        3. 给 session_id 加上 agent- 前缀，和普通 RAG 会话区分。
        4. 调用底层 self.rag.answer() 返回答案和来源。
        """

        return self.rag.answer(query=query, session_id=f"agent-{session_id}")  # 调用底层 RAG 问答；`self.rag.answer(...)` 执行问答，`query=...` 是关键字参数，f-string 给 session_id 加 `agent-` 前缀。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def ingest_uploads(self, files: Sequence[Any]) -> dict[str, Any]:  # 定义上传入库工具；`files` 是文件序列，`Sequence[Any]` 表示里面可以是任意类型的上传文件对象。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        把管理员上传的文件导入知识库。

        后端上传接口 /api/knowledge/upload 校验权限后，
        会把 FastAPI UploadFile 列表传给这个方法。

        这个方法主要做几件事：
        1. 接收一个文件序列 files。
        2. 不在适配层重新解析文件内容。
        3. 直接转交给底层 RAG 服务执行保存、切分和向量化。
        4. 返回底层服务给出的入库结果。
        """

        return self.rag.ingest(files)  # 把文件交给底层 RAG 入库；`self.rag.ingest(files)` 会保存文件、切分文本、写向量库。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def delete_file(self, file_id: str) -> dict[str, Any]:  # 定义知识库删除工具；`file_id` 是要删除的文件标识，返回字典说明删除结果。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        按文件 ID 删除知识库中的文件。

        管理员在前端点击删除某个知识库文件时，
        后端删除接口会调用这个方法。

        这个方法主要做几件事：
        1. 接收前端路径参数里的 file_id。
        2. 调用底层 RAG 服务删除文件记录。
        3. 同步删除该文件关联的向量数据。
        4. 返回删除结果，供前端提示和刷新列表。
        """

        return self.rag.delete_file(file_id)  # 调用底层删除逻辑；`self.rag.delete_file(file_id)` 会删除清单和向量库里的相关内容。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def knowledge_summary(self) -> dict[str, Any]:  # 不需要参数；返回知识库摘要字典。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        获取当前知识库的摘要信息。

        管理员打开知识库管理页面时，
        后端摘要接口会调用这个方法。

        这个方法主要做几件事：
        1. 调用底层 RAG 服务读取知识库统计。
        2. 获取已入库文件列表。
        3. 获取每个文件的 chunk 数量等管理信息。
        4. 返回前端可以直接展示的字典。
        """

        return self.rag.get_summary()  # 读取底层知识库统计信息；`self.rag.get_summary()` 会返回文件列表和 chunk 数量等摘要。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
