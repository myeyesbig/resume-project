"""
这个模块是 Agent 平台和 `resume_rag` 知识库服务之间的适配层。

主要职责包括：
1. 调用 `resume_rag.core.service.get_rag_service()` 获取底层 RAG 服务单例。
2. 给 Agent 暴露更贴合“工具调用”的方法名，例如 knowledge_search。
3. 把上传、删除、知识库摘要这些管理能力转发给底层 RAG 服务。

这里单独做一层包装，是为了让 Agent 运行时不用直接依赖 `resume_rag` 的内部实现。
以后如果换知识库服务，只需要改这个适配层，Agent 主流程可以少动。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 会把类型标注延迟解析，适合 `dict[str, Any]` 这种 Python 新写法。

import sys  # 导入 Python 运行时路径工具；`sys.path` 是 Python 查找模块的路径列表，后面会往里面插入项目根目录。
from pathlib import Path  # 导入路径处理工具；`Path(__file__)` 能把当前文件路径变成路径对象，再用 `.resolve()`、`.parents` 找到项目根目录。
from typing import Any, Sequence  # 导入类型标注工具；`Any` 表示任意类型，`Sequence` 表示有顺序的集合，比如 list、tuple。


# 这一段把工作区根目录加入 import 搜索路径，解决从不同启动目录运行时找不到包的问题。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 计算工作区根目录；`__file__` 是当前文件路径，`Path(...).resolve()` 转绝对路径，`.parents[2]` 取向上第 3 层目录。
if str(WORKSPACE_ROOT) not in sys.path:  # 判断根目录是否还没加入导入路径；`str(...)` 把 Path 转成字符串，`in sys.path` 判断是否已存在。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 把项目根目录插到导入路径最前面；`list.insert(位置, 值)` 插入列表，位置 0 表示本地源码优先。

from resume_rag.core.service import get_rag_service  # 导入底层 RAG 服务工厂；`get_rag_service()` 调用后会拿到知识库服务对象。


# 这个类负责把 RAG 包装成 Agent 工具；`RagToolService` 只做转发和命名适配，不重复实现 RAG 细节。
class RagToolService:  # 定义 RAG 工具服务类；`class` 定义一个类，这里把 RAG 服务包装成 Agent 能调用的工具服务。
    """把底层 RAG 服务包装成 Agent 可以调用的工具服务。"""

    def __init__(self) -> None:  # 初始化 RAG 工具服务对象；`__init__` 是构造方法，执行 `RagToolService()` 时会自动运行。
        """获取底层 RAG 服务单例。"""

        self.rag = get_rag_service()  # 获取并保存底层 RAG 服务；`get_rag_service()` 返回服务对象，`self.rag = ...` 把它保存到当前对象方便复用。

    def knowledge_search(self, query: str, session_id: str) -> dict[str, Any]:  # 定义知识库搜索工具；`query` 是问题文本，`session_id` 是会话 ID，返回值是字典。
        """给 Agent 暴露知识检索工具。"""

        return self.rag.answer(query=query, session_id=f"agent-{session_id}")  # 调用底层 RAG 问答；`self.rag.answer(...)` 执行问答，`query=...` 是关键字参数，f-string 给 session_id 加 `agent-` 前缀。

    def ingest_uploads(self, files: Sequence[Any]) -> dict[str, Any]:  # 定义上传入库工具；`files` 是文件序列，`Sequence[Any]` 表示里面可以是任意类型的上传文件对象。
        """把前端上传的文件交给底层 RAG 服务入库。"""

        return self.rag.ingest(files)  # 把文件交给底层 RAG 入库；`self.rag.ingest(files)` 会保存文件、切分文本、写向量库。

    def delete_file(self, file_id: str) -> dict[str, Any]:  # 定义知识库删除工具；`file_id` 是要删除的文件标识，返回字典说明删除结果。
        """按文件 ID 删除知识库中的文件及其向量。"""

        return self.rag.delete_file(file_id)  # 调用底层删除逻辑；`self.rag.delete_file(file_id)` 会删除清单和向量库里的相关内容。

    def knowledge_summary(self) -> dict[str, Any]:  # 不需要参数；返回知识库摘要字典。
        """返回知识库当前文件列表和统计信息。"""

        return self.rag.get_summary()  # 读取底层知识库统计信息；`self.rag.get_summary()` 会返回文件列表和 chunk 数量等摘要。
