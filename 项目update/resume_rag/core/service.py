"""
这个模块是 `resume_rag` 的核心服务层，负责把“知识导入”和“基于知识回答问题”
这两条主流程串起来。

主要职责包括：
1. 初始化本地存储目录、日志、向量库和模型。
2. 接收 TXT / PDF 文件，切分成 chunk 后写入 Chroma。
3. 用 Dense 检索 + BM25 稀疏检索做混合召回。
4. 在命中较弱时做 query expansion，并在召回后做 rerank。
5. 结合最近对话历史生成回答，并在超时或弱匹配时返回保守兜底结果。

因为这个文件承载了大部分核心逻辑，所以本次注释会同时解释：
- 代码在做什么。
- 为什么要这样做。
- 某些不太直观的 Python 写法应该怎么读。
"""

from __future__ import annotations

# `from __future__ import annotations` 会让类型标注延迟求值。
# 这样在当前文件里书写 `list[ChunkCandidate]`、`BM25Index | None`
# 之类的现代类型时，不需要在运行到这一行时立刻解析这些类型对象。

import hashlib  # 提供 MD5 等摘要算法，这里用来给文件内容生成稳定的 file_id。
import json  # 负责 JSON 的读写和解析，清单文件、聊天记录和模型返回都会用到。
import logging  # 提供标准日志能力，方便记录导入、删除、问答等运行信息。
import math  # 提供对数等数学函数，BM25 打分公式里会用到。
import os  # 读取环境变量配置，例如模型名、阈值、超时时间等。
import re  # 正则表达式工具，用来做文本清洗、字段提取和安全文件名处理。
import threading  # 提供线程能力，这里用守护线程给模型调用加超时控制。
from collections import Counter, defaultdict  # Counter 负责计数，defaultdict 负责带默认值的字典。
from dataclasses import asdict, dataclass, field  # dataclass 简化数据类定义，asdict/field 用于序列化和默认值工厂。
from datetime import datetime  # 提供当前时间对象，这里用于生成 UTC 时间戳。
from functools import lru_cache  # 提供函数结果缓存，这里把服务对象做成进程内单例。
from pathlib import Path  # 用面向对象的方式处理文件路径，比字符串拼接更稳妥。
from time import perf_counter  # 返回高精度计时器，适合统计耗时。
from typing import Any, Callable, Iterable, Sequence  # 提供类型标注工具，帮助理解参数和返回值形状。

from langchain_chroma import Chroma  # Chroma 本地向量库封装，负责向量存储和相似度检索。
from langchain_community.chat_models.tongyi import ChatTongyi  # 通义聊天模型客户端，用于扩写、重排和最终回答。
from langchain_community.document_loaders import PyPDFLoader, TextLoader  # 按文件类型加载 PDF/TXT 文本内容。
from langchain_community.embeddings import DashScopeEmbeddings  # 通义 embedding 模型客户端，用于把文本转向量。
from langchain_core.documents import Document  # LangChain 的文档对象，通常包含 page_content 和 metadata。
from langchain_text_splitters import RecursiveCharacterTextSplitter  # 递归文本切分器，负责把长文档拆成多个 chunk。

# `Path(__file__).resolve().parents[1]` 的含义是：
# 1. `__file__` 代表当前文件路径。
# 2. `resolve()` 把它转换成绝对路径。
# 3. `parents[1]` 回到上上级目录，也就是 `resume_rag` 根目录。
# 4. `Path / "child"` 是 pathlib 的路径拼接语法，比手动拼字符串更稳妥。
ROOT_DIR = Path(__file__).resolve().parents[1]  # 项目根目录，后面的存储路径都从这里往下拼。
STORAGE_DIR = ROOT_DIR / "storage"  # 所有运行期落盘数据的总目录。
UPLOADS_DIR = STORAGE_DIR / "uploads"  # 用户上传原文件的保存目录。
SAMPLE_DOCS_DIR = STORAGE_DIR / "sample_docs"  # 示例文档目录，通常给前端展示可选样例。
CHROMA_DIR = STORAGE_DIR / "chroma"  # Chroma 向量库的本地持久化目录。
HISTORY_DIR = STORAGE_DIR / "chat_history"  # 对话历史 JSON 文件目录。
MANIFEST_PATH = STORAGE_DIR / "knowledge_manifest.json"  # 文件清单 manifest 的固定路径。
LOG_PATH = STORAGE_DIR / "resume_rag.log"  # 服务运行日志的输出文件路径。

# 在模块导入时就把运行期目录准备好，后面写文件时就不需要每次重复建目录。
for folder in (STORAGE_DIR, UPLOADS_DIR, SAMPLE_DOCS_DIR, CHROMA_DIR, HISTORY_DIR):  # 逐个确保运行期目录已经存在。
    folder.mkdir(parents=True, exist_ok=True)  # `exist_ok=True` 表示目录已存在也不报错。

logger = logging.getLogger("resume_rag")  # 取一个模块级 logger，后续统一往同一个日志通道写信息。
if not logger.handlers:
    # 只在 logger 还没有 handler 时追加文件输出，避免重复导入模块时日志写多次。
    logger.setLevel(logging.INFO)  # 把日志级别设为 INFO，记录关键运行信息。
    handler = logging.FileHandler(LOG_PATH, encoding="utf-8")  # 创建一个写到本地日志文件的 handler。
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))  # 定义日志输出格式，包含时间、级别和内容。
    logger.addHandler(handler)  # 把文件 handler 挂到 logger 上，让日志真正写出去。

# 这是一个类型别名。
# `Callable[[str, str], None]` 读作：
# “一个可调用对象，接收两个字符串参数，返回 None”。
ProgressCallback = Callable[[str, str], None]  # 给进度回调起个更短的类型别名，后面写签名更清晰。


def utc_now() -> str:
    """返回 UTC 时间的 ISO 字符串，并显式补上 `Z` 时区后缀。"""

    # `replace(microsecond=0)` 让输出更短、更稳定，便于日志和 JSON 比对。
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def safe_json_load(raw_text: str, fallback: dict[str, Any]) -> dict[str, Any]:  # 尝试从文本里安全解析 JSON，失败就返回兜底字典。
    """
    尽量把模型返回的文本解析成 JSON；如果失败，就返回调用方给定的兜底值。

    参数里的 `dict[str, Any]` 读作：
    “键是字符串，值可以是任意类型的字典”。
    """

    try:
        # 最理想的情况是模型只返回纯 JSON，这里直接解析即可。
        return json.loads(raw_text)
    except json.JSONDecodeError:
        # 很多模型会在 JSON 外面再包一层解释文字。
        # 这里先用正则把最外层的大括号内容抓出来，再试一次。
        match = re.search(r"\{.*\}", raw_text, re.S)
        if not match:
            return fallback
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            # 两次解析都失败时，直接回退到调用方提供的默认结构。
            return fallback


def compact_text(text: str, limit: int | None = None) -> str:  # 统一压缩空白并按需要截断文本，方便日志、展示和 prompt 控长。
    """
    压缩空白字符，并在需要时把文本截断到固定长度。

    `limit: int | None` 读作“要么是 int，要么是 None”。
    这里用 `|` 表示联合类型，是 Python 3.10 之后更直观的写法。
    """

    # `\s+` 会匹配连续空白字符，统一替换成一个空格，便于展示和日志记录。
    normalized = re.sub(r"\s+", " ", text).strip()
    if limit is not None and len(normalized) > limit:
        # 这里预留 3 个字符给省略号，所以切到 `limit - 3`。
        return normalized[: limit - 3] + "..."
    return normalized


def tokenize_text(text: str) -> list[str]:  # 把原始文本切成 BM25 更容易利用的 token 列表。
    """
    把文本切成适合 BM25 使用的 token 列表。

    `list[str]` 读作“字符串列表”。
    对英文部分按单词切分；对中文部分同时保留单字和双字 bigram，
    这样能兼顾短查询和词组匹配。
    """

    latin_tokens = re.findall(r"[a-z0-9_]+", text.lower())
    chinese_chars = re.findall(r"[\u4e00-\u9fff]", text)
    # 下面是一个列表推导式，等价于“遍历每个索引，并把相邻两个中文字符拼起来”。
    # `max(len(chinese_chars) - 1, 0)` 是为了避免空列表时出现负数 range。
    bigrams = [
        chinese_chars[index] + chinese_chars[index + 1]
        for index in range(max(len(chinese_chars) - 1, 0))
    ]
    return latin_tokens + chinese_chars + bigrams


# `@dataclass` 会自动帮我们生成 `__init__`、`__repr__` 等样板方法。
# 这类类更适合表达“纯数据结构”，而不是复杂行为对象。
@dataclass
class FileSummary:
    """描述单个文件在导入流程中的处理结果。"""

    file_id: str  # 文件内容的 MD5，作为同内容去重和定位记录的主键。
    filename: str  # 用户看到的原始文件名。
    status: str  # 当前文件在导入流程中的结果状态，例如 inserted / skipped。
    chunks: int = 0  # 这份文件最终被切成了多少个 chunk。
    stored_path: str = ""  # 文件在本地存储目录中的相对路径。
    reason: str = ""  # 跳过或失败时的原因说明。
    # `field(default_factory=utc_now)` 表示：
    # 每次创建 `FileSummary` 实例时，再调用一次 `utc_now()` 生成默认值。
    # 如果直接写 `created_at: str = utc_now()`，类定义时只会执行一次。
    created_at: str = field(default_factory=utc_now)


@dataclass
class RetrievedSource:
    """描述一次回答最终引用到的证据片段。"""

    chunk_id: str  # 被引用证据片段的唯一 ID。
    source: str  # 这个证据片段来自哪个源文件。
    file_md5: str  # 源文件内容的 MD5，便于和文件清单关联。
    # `page: int | None` 表示页码可能存在，也可能没有页码信息。
    page: int | None
    section: str  # 片段的章节或页段标识，前端展示时可直接使用。
    snippet: str  # 对证据文本做了截断压缩后的简短摘要。
    fused_score: float  # 多路召回融合后的总分，用来表示综合排序位置。
    dense_score: float | None = None  # 向量检索得到的相似度分数，可能不存在。
    sparse_score: float | None = None  # BM25 稀疏检索分数，可能不存在。


@dataclass
class AnswerResult:
    """封装问答接口的最终返回结果。"""

    answer: str  # 返回给用户的最终回答文本。
    sources: list[RetrievedSource]  # 支撑这个回答的证据片段列表。
    debug_trace: dict[str, Any]  # 调试信息，记录检索、扩写、重排、回答等中间状态。


@dataclass
class ChunkCandidate:
    """统一描述一个候选 chunk，方便在 dense / sparse / rerank 阶段复用。"""

    chunk_id: str  # chunk 的唯一标识，通常由 file_id 和顺序号组成。
    content: str  # 这个 chunk 的正文内容。
    metadata: dict[str, Any]  # 和 chunk 绑定的元数据，例如 source、page、section。
    dense_score: float | None = None  # 向量召回阶段打出的分数。
    sparse_score: float | None = None  # BM25 召回阶段打出的分数。
    fused_score: float = 0.0  # 多路召回融合后的最终分数，默认从 0 开始累计。


class FileHistoryStore:
    """把每个会话的聊天记录持久化到本地 JSON 文件。"""

    def __init__(self, folder: Path) -> None:  # 初始化聊天记录存储对象，并记住对应目录。
        """记录存储目录，并确保目录存在。"""

        self.folder = folder  # 保存聊天记录目录，后续每个 session 的 JSON 文件都从这里派生。
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:  # 根据 session_id 计算出本地 JSON 文件路径。
        """把会话 ID 转成安全文件名，并映射到对应的 JSON 路径。"""

        # 用正则把不适合作为文件名的字符替换成 `_`。
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", session_id)
        return self.folder / f"{safe_id}.json"  # 最终文件名形如 `abc_123.json`，避免非法路径字符。

    def get_messages(self, session_id: str) -> list[dict[str, str]]:  # 读取单个会话的全部消息列表。
        """读取一个会话的全部消息；文件不存在时返回空列表。"""

        path = self._path(session_id)  # 先把会话 ID 映射成具体文件路径。
        if not path.exists():
            return []
        return json.loads(path.read_text(encoding="utf-8"))  # 直接把 JSON 文本解析成 Python 列表返回。

    def append(self, session_id: str, role: str, content: str) -> None:  # 给指定会话追加一条新的聊天消息。
        """在指定会话后面追加一条消息，并重新写回整个 JSON 文件。"""

        messages = self.get_messages(session_id)  # 先把已有消息读出来，再在内存里追加新消息。
        messages.append({"role": role, "content": content, "created_at": utc_now()})  # 追加一条标准消息结构，顺带记录创建时间。
        self._path(session_id).write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")  # 重新把完整消息列表写回磁盘。


class ManifestStore:
    """维护知识库文件清单，对应 `knowledge_manifest.json`。"""

    def __init__(self, path: Path) -> None:  # 初始化 manifest 存储对象，并在首次运行时创建空文件。
        """初始化 manifest 路径；如果文件不存在就创建空结构。"""

        self.path = path  # 保存 manifest 文件路径，后续所有读写都指向它。
        if not self.path.exists():
            self.path.write_text(json.dumps({"files": []}, ensure_ascii=False, indent=2), encoding="utf-8")

    def load(self) -> dict[str, Any]:  # 从磁盘读取 manifest 整体结构。
        """读取整个 manifest。"""

        return json.loads(self.path.read_text(encoding="utf-8"))  # 把 JSON 文件内容解析成字典返回。

    def save(self, payload: dict[str, Any]) -> None:  # 用新的字典内容覆盖保存 manifest。
        """把内存中的 manifest 结构完整写回磁盘。"""

        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")  # 以漂亮缩进格式写回，便于人工查看。

    def list_files(self) -> list[dict[str, Any]]:  # 读取 manifest 中登记的文件数组。
        """返回 manifest 中登记的全部文件记录。"""

        return self.load()["files"]  # 约定 manifest 顶层包含 `files` 键，这里直接取出。

    def get_file(self, file_id: str) -> dict[str, Any] | None:  # 按 file_id 查找单个文件记录，找不到返回 None。
        """按 `file_id` 查单条文件记录。"""

        for item in self.list_files():  # 逐条遍历文件记录，直到找到同 file_id 的那一条。
            if item["file_id"] == file_id:
                return item  # 命中后立即返回整条记录，不再继续遍历。
        return None  # 全部遍历完仍未命中时，显式返回 None 表示不存在。

    def has_file(self, file_id: str) -> bool:  # 判断某个 file_id 是否已经存在于 manifest 中。
        """判断某个文件是否已经被导入过。"""

        return self.get_file(file_id) is not None  # 只要能查到记录，就说明这个文件已入库。

    def upsert_file(self, record: dict[str, Any]) -> None:  # 插入新记录，或用同 file_id 的新记录覆盖旧记录。
        """插入或更新一条文件记录，并按文件名排序，方便界面展示。"""

        payload = self.load()  # 先读出当前完整 manifest，方便在内存里修改。
        # 这里的列表推导式会保留所有“不是当前 file_id”的旧记录。
        payload["files"] = [item for item in payload["files"] if item["file_id"] != record["file_id"]]
        payload["files"].append(record)  # 再把新的文件记录加入列表。
        payload["files"].sort(key=lambda item: item["filename"])  # 按文件名排序，方便界面展示时更稳定。
        self.save(payload)  # 把修改后的整体结构重新落盘。

    def remove_file(self, file_id: str) -> dict[str, Any] | None:  # 删除 manifest 里指定文件的记录，并返回旧记录内容。
        """删除 manifest 中的文件记录，并把被删掉的旧记录返回给调用方。"""

        payload = self.load()  # 先读取当前 manifest，方便在内存中删记录。
        existing = self.get_file(file_id)  # 先保留旧记录，后面成功删除时可以返回给调用方。
        if existing is None:
            return None  # 如果原本就不存在，直接返回 None 表示没删到任何内容。
        payload["files"] = [item for item in payload["files"] if item["file_id"] != file_id]
        self.save(payload)  # 把删除后的结果写回磁盘。
        return existing  # 返回被删除的旧记录，供上层做后续删除向量和本地文件。


class BM25Index:
    """一个轻量级 BM25 稀疏索引，用来补足向量检索对关键词的敏感度。"""

    def __init__(self, documents: list[ChunkCandidate]) -> None:  # 用已有 chunk 列表预构建 BM25 需要的统计信息。
        """预先统计每个文档的词频、文档长度和全局文档频率。"""

        self.documents = documents  # 保存原始文档列表，搜索结果最终还要回到这些对象上。
        # 列表推导式：把每个 chunk 的 token 统计成 `Counter`。
        self.term_frequencies = [Counter(tokenize_text(doc.content)) for doc in documents]
        self.document_lengths = [sum(counter.values()) for counter in self.term_frequencies]  # 统计每个文档一共有多少个 token。
        self.average_length = sum(self.document_lengths) / len(self.document_lengths) if self.document_lengths else 0.0  # 求平均文档长度，BM25 归一化会用到。
        # `Counter[str]` 可以理解为“键是字符串、值是计数器整数”的映射。
        self.document_frequencies: Counter[str] = Counter()  # 统计每个 token 出现于多少篇文档，而不是出现了多少次。
        for counter in self.term_frequencies:  # 逐篇文档处理它的词频统计。
            for token in counter.keys():  # `counter.keys()` 只取这篇文档里出现过的 token 种类。
                self.document_frequencies[token] += 1  # 每个 token 在这篇文档出现过，就把文档频次加一。

    def search(self, query: str, limit: int) -> list[ChunkCandidate]:  # 用 BM25 给所有文档打分，并返回前 limit 个候选。
        """按 BM25 公式对全部文档打分，并返回前 `limit` 个候选片段。"""

        if not self.documents:
            return []
        # `list[tuple[int, float]]` 读作“由 (文档下标, 分数) 组成的列表”。
        scores: list[tuple[int, float]] = []  # 这里保存 `(文档下标, BM25分数)`，后面统一排序。
        total_documents = len(self.documents)  # 文档总数会参与 IDF 计算。
        # `enumerate(...)` 会同时给我们“当前下标”和“当前元素”。
        for index, counter in enumerate(self.term_frequencies):
            score = 0.0  # 每篇文档先从 0 分开始累计。
            doc_length = self.document_lengths[index] or 1  # 文档长度为 0 时回退到 1，避免后面除零。
            for token in tokenize_text(query):
                frequency = counter.get(token, 0)  # 当前 token 在这篇文档里出现的次数，没出现就按 0 算。
                if not frequency:
                    continue
                doc_frequency = self.document_frequencies[token]  # 当前 token 出现于多少篇文档。
                # 这里是 BM25 的核心公式：词越稀有、当前文档里出现越多，分数越高。
                idf = math.log(1 + (total_documents - doc_frequency + 0.5) / (doc_frequency + 0.5))
                numerator = frequency * 2.5  # BM25 分子部分，词频越高贡献越大。
                denominator = frequency + 1.5 * (1 - 0.75 + 0.75 * doc_length / max(self.average_length, 1.0))  # BM25 分母会结合词频和文档长度做平衡。
                score += idf * (numerator / denominator)  # 把当前 token 对这篇文档的贡献累加到总分里。
            if score > 0:
                scores.append((index, score))  # 只保留有正贡献的文档，减少后面排序开销。
        scores.sort(key=lambda item: item[1], reverse=True)  # 按分数从高到低排序，越相关的越靠前。
        # 这里再次使用列表推导式，把 `(index, score)` 还原成新的 `ChunkCandidate`。
        # `scores[:limit]` 是切片语法，表示“只取前 limit 个元素”。
        return [
            ChunkCandidate(
                chunk_id=self.documents[index].chunk_id,
                content=self.documents[index].content,
                metadata=dict(self.documents[index].metadata),
                sparse_score=score,
            )
            for index, score in scores[:limit]
        ]


class ResumeRagService:
    """
    核心 RAG 服务对象。

    这个类把“文件入库”和“基于知识回答问题”两件事统一封装起来：
    1. ingest：把外部文件切成 chunk 并写入向量库。
    2. answer：把用户问题经过检索、增强、重排后交给模型作答。
    """

    # 这里只允许导入 TXT 和 PDF，避免 loader 侧出现不可控格式。
    allowed_suffixes = {".txt", ".pdf"}  # 允许入库的文件扩展名集合。
    # 这些关键词用于粗略判断：用户是在问“事实”，还是在做“评价”。
    # 评价型问题会触发更保守的回答策略。
    evaluative_keywords = ("怎么样", "如何评价", "评价一下", "怎么看", "值不值", "优点", "优势", "缺点", "短板", "适合", "靠谱吗", "好不好", "竞争力", "评价")  # 命中这些词时，问题更可能被判为评价型。

    def __init__(self) -> None:  # 初始化整个 RAG 服务运行所需的模型、向量库、切分器和本地状态。
        """初始化模型、向量库、切分器，以及本地状态缓存。"""

        # 所有可调参数都优先从环境变量读取。
        # `os.getenv(key, default)` 如果没取到值，会回退到默认字符串，
        # 所以这里再用 `int(...)` / `float(...)` 把它们转成真正的数值类型。
        self.embedding_model_name = os.getenv("RAG_EMBEDDING_MODEL", "text-embedding-v4")  # embedding 模型名，默认使用 text-embedding-v4。
        self.chat_model_name = os.getenv("RAG_CHAT_MODEL", "qwen3-max")  # 对话模型名，默认使用 qwen3-max。
        self.dense_top_k = int(os.getenv("RAG_DENSE_TOP_K", "8"))  # 向量召回最多取多少条结果。
        self.sparse_top_k = int(os.getenv("RAG_SPARSE_TOP_K", "8"))  # BM25 稀疏召回最多取多少条结果。
        self.rerank_top_n = int(os.getenv("RAG_RERANK_TOP_N", "4"))  # rerank 后最终保留多少条候选。
        self.chunk_size = int(os.getenv("RAG_CHUNK_SIZE", "500"))  # 文档切分时每个 chunk 的目标长度。
        self.chunk_overlap = int(os.getenv("RAG_CHUNK_OVERLAP", "80"))  # 相邻 chunk 重叠字符数，减少边界信息丢失。
        self.dense_threshold = float(os.getenv("RAG_DENSE_THRESHOLD", "0.2"))  # 低于这个 dense 分数时，可能触发 query expansion。
        self.min_answer_dense_score = float(os.getenv("RAG_MIN_ANSWER_DENSE_SCORE", "0.28"))  # 评价型问题最低可接受的 dense 证据强度。
        self.expansion_timeout_seconds = float(os.getenv("RAG_EXPANSION_TIMEOUT_SECONDS", "6"))  # 查询扩写阶段的超时时间。
        self.rerank_timeout_seconds = float(os.getenv("RAG_RERANK_TIMEOUT_SECONDS", "6"))  # rerank 阶段的超时时间。
        self.answer_timeout_seconds = float(os.getenv("RAG_ANSWER_TIMEOUT_SECONDS", "10"))  # 最终回答阶段的超时时间。
        self.llm_max_retries = int(os.getenv("RAG_LLM_MAX_RETRIES", "1"))  # 大模型调用最多自动重试多少次。

        # Embedding 模型负责把文本转成向量，供 Chroma 做 dense 检索。
        self.embed_model = DashScopeEmbeddings(model=self.embedding_model_name)  # 实例化 embedding 客户端，后续建向量和检索都要用。
        # 对话模型负责 query expansion、rerank 和最终回答生成。
        self.chat_model = ChatTongyi(model=self.chat_model_name, max_retries=self.llm_max_retries)  # 实例化聊天模型客户端。
        # Chroma 是本地向量库。
        # `persist_directory=str(CHROMA_DIR)` 指定数据落盘目录。
        self.vector_store = Chroma(collection_name="resume_rag", embedding_function=self.embed_model, persist_directory=str(CHROMA_DIR))  # 打开或创建本地 Chroma collection。
        # 文本切分器负责把长文档拆成适合检索的 chunk。
        # `separators` 是优先切分顺序：先按大段，再按换行、中文句号、空格，最后才按字符硬切。
        self.splitter = RecursiveCharacterTextSplitter(chunk_size=self.chunk_size, chunk_overlap=self.chunk_overlap, separators=["\n\n", "\n", "\u3002", "\uff01", "\uff1f", ". ", " ", ""], length_function=len)  # 创建递归切分器，优先按段落和句子边界拆文本。
        self.history_store = FileHistoryStore(HISTORY_DIR)  # 聊天记录存储器，负责本地 JSON 持久化。
        self.manifest_store = ManifestStore(MANIFEST_PATH)  # 文件清单存储器，负责登记哪些文件已入库。
        # `BM25Index | None` 读作“要么是 BM25Index，要么是 None”。
        # 这里先不急着建索引，等第一次 sparse 检索时再延迟初始化。
        self._sparse_index: BM25Index | None = None  # BM25 索引缓存，开始时为空，首次检索再懒加载。
        # 记录上次建稀疏索引时，向量库里一共有多少个 chunk。
        # 只要 chunk 数变化，就说明缓存需要失效重建。
        self._sparse_index_count = -1  # 用一个不可能的初始值表示“还没建过索引”。

    def _stage(self, name: str, *, status: str = "skipped", duration_ms: int = 0, fallback_used: bool = False, error_type: str = "", detail: str = "") -> dict[str, Any]:  # 统一生成一个阶段 trace 字典。
        """构造统一的调试 trace 结构，方便前端或日志查看每个阶段发生了什么。"""

        # `*` 后面的参数都变成“仅限关键字传参”，这样调用时会更清楚：
        # `self._stage("answer", status="ok")` 可读性比按位置传参更高。
        return {"name": name, "status": status, "duration_ms": duration_ms, "fallback_used": fallback_used, "error_type": error_type, "detail": detail}

    def _emit(self, progress_callback: ProgressCallback | None, stage_name: str, message: str) -> None:  # 如果外部传了回调，就把阶段进度安全地发出去。
        """安全地调用外部进度回调，不让回调异常打断主流程。"""

        if progress_callback is None:
            return
        try:
            progress_callback(stage_name, message)
        except Exception:
            # 回调通常来自 UI 层；这里即使失败，也不能影响真正的检索/回答逻辑。
            logger.exception("progress callback failed for stage=%s", stage_name)

    def _invoke(self, stage_name: str, prompt: str, timeout_seconds: float, message: str, progress_callback: ProgressCallback | None) -> tuple[str | None, dict[str, Any]]:  # 封装一次带超时控制的大模型调用。
        """
        用统一的“超时 + 捕错 + trace 记录”方式调用大模型。

        返回值是一个二元组：
        1. 模型生成的文本；如果失败或超时则为 `None`
        2. 当前阶段的调试 trace
        """

        self._emit(progress_callback, stage_name, message)  # 先通知外部：当前阶段已经开始。
        trace = self._stage(stage_name, status="running")  # 先创建一个“运行中”的阶段 trace。
        trace["prompt_chars"] = len(prompt)  # 把 prompt 长度记下来，便于排查超长 prompt 问题。
        start_time = perf_counter()  # 记录调用开始时刻，后面算总耗时。
        # 用字典作为线程间共享状态：
        # worker 线程负责把响应或异常写进去，主线程再统一读取。
        state: dict[str, Any] = {}  # 线程共享状态容器，子线程把响应或异常写进来。

        def worker() -> None:  # 子线程执行函数，专门负责真正调用模型。
            """真正执行模型调用的线程函数。"""

            try:
                state["response"] = self.chat_model.invoke(prompt)  # 调用模型，并把结果放进共享状态。
            except Exception as exc:
                state["error"] = exc  # 如果模型调用抛异常，就把异常对象带回主线程处理。

        # `threading.Thread(..., daemon=True)` 表示创建一个守护线程。
        # 如果主程序结束，守护线程不会阻止进程退出。
        worker_thread = threading.Thread(target=worker, daemon=True)  # 创建守护线程，目标函数就是上面的 worker。
        worker_thread.start()  # 启动线程，让模型调用异步跑起来。
        try:
            # `join(timeout=...)` 会等待线程执行结束，但最多只等指定秒数。
            worker_thread.join(timeout=timeout_seconds)
            if worker_thread.is_alive():
                # 超时后不强杀线程，而是把当前阶段标记成 timeout，交给上层走兜底。
                trace["status"] = "timeout"
                trace["error_type"] = "TimeoutError"
                trace["detail"] = "stage_timeout"
                logger.warning("stage timeout stage=%s timeout=%.1fs", stage_name, timeout_seconds)
                return None, trace
            if "error" in state:
                # worker 线程里捕到的异常，在主线程里重新抛出，统一走下面的 except。
                raise state["error"]
            response = state.get("response")  # 从共享状态里取回模型响应对象。
            # `getattr(response, "content", response)` 的意思是：
            # 如果响应对象有 `content` 属性，就取它；否则把响应本身转成字符串。
            content = str(getattr(response, "content", response)).strip()
            trace["status"] = "ok"  # 走到这里表示线程按时完成且没有抛异常。
            if not content:
                trace["fallback_used"] = True
                trace["detail"] = "empty_response"
                return None, trace  # 空响应也视为需要兜底，返回 None 让上层决定如何处理。
            return content, trace  # 正常情况下返回模型文本内容和阶段 trace。
        except Exception as exc:
            # `except` 负责记录异常类型和简短错误信息，避免把长异常直接暴露给上层。
            trace["status"] = "error"
            trace["error_type"] = type(exc).__name__
            trace["detail"] = compact_text(str(exc), 180)
            logger.exception("stage error stage=%s", stage_name)
            return None, trace  # 异常时不再抛给上层，统一转成 None + trace。
        finally:
            # `finally` 不管成功、失败还是超时都会执行，适合放统一收尾逻辑。
            trace["duration_ms"] = int((perf_counter() - start_time) * 1000)

    def _prepare_files(self, files: Sequence[Any]) -> list[dict[str, Any]]:  # 兼容多种上传对象形态，整理出统一的文件描述列表。
        """
        统一整理不同来源的上传对象，输出标准化文件描述。

        `Sequence[Any]` 可以理解为“任意元素组成的可迭代有序集合”，
        这里之所以写得宽松，是为了兼容多种上传对象形态。
        """

        prepared: list[dict[str, Any]] = []  # 收集标准化后的文件信息，最后整体返回。
        for incoming in files:  # 逐个处理上传进来的对象。
            raw_bytes: bytes | None = None  # 先把原始字节初始化为空，后面按对象类型提取。
            filename = ""  # 文件名也先置空，提取成功后再覆盖。
            if isinstance(incoming, (str, Path)): 
                # 既兼容直接传入文件路径字符串，也兼容 `Path` 对象。
                path = Path(incoming)  # 把字符串路径或 Path 对象统一转换成 Path。
                raw_bytes = path.read_bytes()  # 直接把磁盘文件读成 bytes。
                filename = path.name  # 取路径最后一段作为文件名。
            elif hasattr(incoming, "getvalue"):
                # 兼容像 Streamlit `UploadedFile` 这类提供 `getvalue()` 的对象。
                raw_bytes = incoming.getvalue()  # `getvalue()` 常见于内存上传对象，返回完整字节内容。
                filename = getattr(incoming, "name", "uploaded.txt")  # `getattr(obj, "name", 默认值)` 表示优先取对象的 name 属性，没有就用默认值。
            elif hasattr(incoming, "file") and hasattr(incoming, "filename"):
                # 兼容某些 Web 框架的上传对象，底层文件句柄挂在 `.file` 上。
                raw_bytes = incoming.file.read()  # 从底层文件句柄读出上传内容。
                filename = incoming.filename  # 直接取这类框架对象自带的文件名字段。
            elif hasattr(incoming, "read") and hasattr(incoming, "name"):
                # 最后兜底兼容一般 file-like 对象。
                raw_bytes = incoming.read()  # 对通用 file-like 对象直接调用 read() 读取内容。
                filename = Path(getattr(incoming, "name", "uploaded.txt")).name  # 即使 name 是路径，也只保留最终文件名部分。
            if not raw_bytes:
                continue  # 没有读到任何字节时直接跳过这个输入对象。
            suffix = Path(filename).suffix.lower()  # 取扩展名并转小写，方便和允许列表做统一比较。
            if suffix not in self.allowed_suffixes:
                continue  # 扩展名不在允许范围内时直接跳过，不进入后续入库流程。
            # 用文件内容的 MD5 作为 file_id，天然具备“同内容去重”的能力。
            file_id = hashlib.md5(raw_bytes).hexdigest()  # `hexdigest()` 会把 MD5 二进制结果转成常见的十六进制字符串。
            stored_path = UPLOADS_DIR / f"{file_id}{suffix}"  # 存储文件名用 file_id + 原扩展名，方便去重和定位。
            if not stored_path.exists():
                stored_path.write_bytes(raw_bytes)  # 如果本地还没有这份内容，就把原始文件保存到 uploads 目录。
            prepared.append({"filename": filename, "suffix": suffix, "raw_bytes": raw_bytes, "file_id": file_id, "stored_path": stored_path})  # 收集标准化结果，供后续统一处理。
        return prepared  # 返回全部准备好的文件描述。

    def _load_documents(self, prepared_file: dict[str, Any]) -> list[Document]:  # 根据文件类型选择 loader，并产出统一的 Document 列表。
        """根据文件后缀选择合适的 loader，并把公共元数据补回每页文档。"""

        # 这里用了三元表达式：
        # `A if condition else B` 读作“如果条件成立就用 A，否则用 B”。
        loader = TextLoader(str(prepared_file["stored_path"]), encoding="utf-8") if prepared_file["suffix"] == ".txt" else PyPDFLoader(str(prepared_file["stored_path"]))
        documents = loader.load()  # 真正执行加载，把文件内容转成一个或多个 Document。
        for document in documents:  # 遍历每个加载出来的文档对象，补齐统一元数据。
            document.metadata["source"] = prepared_file["filename"]  # 记录原始文件名，后续展示来源时会用到。
            document.metadata["file_md5"] = prepared_file["file_id"]  # 记录文件 MD5，后续删除或追踪时更方便。
        return documents  # 返回已经补过公共元数据的文档列表。

    def _collection_count(self) -> int:  # 获取当前向量库里一共有多少个 chunk。
        """尽量拿到向量库里的 chunk 数；如果底层私有接口不可用，就走兼容兜底。"""

        try:
            # 这里优先走 Chroma 底层 collection，速度通常更快。
            return self.vector_store._collection.count()
        except Exception:
            # 如果不同版本实现没有暴露 `_collection`，就退回到公开接口 `get()`。
            payload = self.vector_store.get(include=[])  # 走公开接口拿最轻量的返回结构。
            return len(payload.get("ids", []))  # 通过 id 数量估算总 chunk 数。

    def _ensure_sparse_index(self) -> None:  # 确保 BM25 索引存在且与当前向量库内容同步。
        """按需构建或刷新 BM25 稀疏索引。"""

        current_count = self._collection_count()  # 先读取当前向量库里的 chunk 总数。
        if self._sparse_index is not None and self._sparse_index_count == current_count:
            return  # 索引已经是最新的了，不需要重建。
        payload = self.vector_store.get(include=["documents", "metadatas"])# `include=[...]` 参数告诉 Chroma 只返回我们需要的字段，避免不必要的数据传输和内存占用。
        # `zip(a, b, c)` 会把多个序列按位置一一打包。
        # 下面的列表推导式就是把 ids / documents / metadatas 对齐成 `ChunkCandidate`。
        documents = [
            ChunkCandidate(chunk_id=chunk_id, content=content, metadata=metadata or {})
            for chunk_id, content, metadata in zip(payload.get("ids", []), payload.get("documents", []), payload.get("metadatas", []))
        ]
        self._sparse_index = BM25Index(documents)  # 用当前全部 chunk 重建一份新的 BM25 索引。
        self._sparse_index_count = current_count  # 记录这次建索引时的 chunk 总数，供下次判断是否失效。

    def _format_history(self, session_id: str) -> str:  # 读取最近聊天历史，并格式化成 prompt 可直接拼接的字符串。
        """把最近几轮会话历史压缩成 prompt 可直接拼接的文本。"""

        # `[-6:]` 是切片语法，表示“最多只取最后 6 条消息”。
        history = self.history_store.get_messages(session_id)[-6:]  # 最多只保留最近 6 条，避免 prompt 过长。
        if not history:
            return "暂无历史消息。"  # 没有历史时返回固定占位文本，避免 prompt 里出现空块。
        # 这里的生成式会逐条生成格式化文本，再由 `"\n".join(...)` 拼成多行字符串。
        return "\n".join(f"{item['role']}: {compact_text(item['content'], 180)}" for item in history)  # 把多条消息拼成多行 `role: content` 文本。

    def _dense_search(self, query: str, limit: int) -> list[ChunkCandidate]:  # 用向量相似度检索召回候选片段。
        """执行向量相似度检索，并把距离值转换成更直观的分数。"""

        results = self.vector_store.similarity_search_with_score(query, k=limit)  # `k=limit` 表示最多取前 limit 个相似结果。
        candidates: list[ChunkCandidate] = []  # 收集转换后的统一候选对象。
        for document, distance in results:  # 每个结果包含 Document 和它对应的距离值。
            metadata = document.metadata or {}  # 元数据理论上应该有，但这里还是做空字典兜底。
            chunk_id = metadata.get("chunk_id")  # 取 chunk 唯一 ID，后面融合排序要依赖它。
            if not chunk_id:
                continue  # 如果连 chunk_id 都没有，就没法稳定追踪这个结果，直接跳过。
            # Chroma 返回的是“距离”，通常越小越相近。
            # 这里把它映射成 `(0, 1]` 区间附近的分数，便于后续和其他信号一起看。
            score = 1.0 / (1.0 + max(float(distance), 0.0))
            candidates.append(ChunkCandidate(chunk_id=chunk_id, content=document.page_content, metadata=metadata, dense_score=score))  # 统一转成 ChunkCandidate，方便后续和 sparse 结果一起处理。
        return candidates  # 返回 dense 检索得到的候选列表。

    def _sparse_search(self, query: str, limit: int) -> list[ChunkCandidate]:  # 用 BM25 稀疏检索召回候选片段。
        """执行 BM25 稀疏检索；如果索引还没建，就先按需构建。"""

        self._ensure_sparse_index()  # 先保证 BM25 索引已经准备好。
        if self._sparse_index is None:
            return []  # 极端情况下索引仍不存在，就返回空列表兜底。
        return self._sparse_index.search(query=query, limit=limit)  # 调用 BM25Index.search 返回排序后的候选。

    def _query_mode(self, query: str) -> str:  # 粗略判断用户问题更像“事实型”还是“评价型”。
        """把用户问题粗分成 `evaluative`（评价型）或 `factual`（事实型）。"""

        normalized = query.lower().strip()  # 先转小写并去首尾空白，方便做关键词包含判断。
        # `any(...)` 会在生成式里只要发现一个 True 就立刻返回 True。
        return "evaluative" if any(keyword in normalized or keyword in query for keyword in self.evaluative_keywords) else "factual"

    def _use_expansion(self, query_mode: str, knowledge_chunk_count: int, dense_results: list[ChunkCandidate], first_dense_score: float | None) -> bool:  # 判断这次请求是否有必要做 query expansion。
        """判断这次查询是否值得做 query expansion。"""

        # 评价型问题默认不做扩写，因为评价更容易在扩写后偏离原意。
        if query_mode != "factual" or knowledge_chunk_count < 8:
            return False  # 没有任何融合候选时，不属于“弱匹配”，而是更早的“无上下文”情况。
        if not dense_results:
            # 连一次 dense 命中都没有时，扩写通常值得一试。
            return True
        # 有命中但第一名分数偏低时，也尝试通过扩写补召回。
        return first_dense_score is not None and first_dense_score < self.dense_threshold

    def _reject_weak_match(self, query_mode: str, first_dense_score: float | None, sparse_results: list[ChunkCandidate], fused_candidates: list[ChunkCandidate]) -> bool:  # 判断当前证据是否太弱，需要拒绝继续生成回答。
        """判断证据是否太弱，弱到不应该继续生成自然语言回答。"""

        if not fused_candidates:  # 融合后仍然没有候选，说明这次检索基本没拿到可用证据。
            return False
        if query_mode == "evaluative":
            # 对评价型问题设置更严格阈值，避免在证据不足时做主观判断。
            return first_dense_score is None or first_dense_score < self.min_answer_dense_score  # 评价型问题只要 dense 证据不够强，就直接拒答更稳妥。
        top_sparse_score = sparse_results[0].sparse_score if sparse_results else 0.0  # 稀疏检索第一名的分数也纳入判断，避免只看 dense。
        return first_dense_score is not None and first_dense_score < 0.16 and top_sparse_score < 0.35 and len(fused_candidates) <= self.rerank_top_n  # 多个条件同时满足时，认为证据弱到不值得继续生成。

    def _expand(self, query: str, progress_callback: ProgressCallback | None) -> tuple[dict[str, str], dict[str, Any]]:  # 调用模型为原问题生成两个扩写版本。
        """让模型为原问题生成两个扩写版本：一个更抽象，一个假设性答案。"""

        prompt = (  # 这里手写 JSON 模板，是为了强约束模型输出结构，减少解析失败。
            "请为下面的知识库检索问题生成两个改写，并只返回 JSON。\n"
            "{\n"
            '  "step_back": "更抽象的上位问题",\n'
            '  "hyde": "一句可能的假设性答案"\n'
            "}\n"
            "问题："
            f"{query}"
        )
        content, trace = self._invoke("expansion", prompt, self.expansion_timeout_seconds, "正在进行查询增强...", progress_callback)  # 用统一调用封装执行扩写阶段。
        if content is None:
            # 扩写失败时，直接把原始 query 当作两个兜底版本，保证后续流程还能继续。
            trace["fallback_used"] = True
            trace["detail"] = trace["detail"] or "fallback_to_original_query" # 如果有trace信息就用trace信息，如果没有就。。。。
            return {"step_back": query, "hyde": query}, trace
        parsed = safe_json_load(content, {"step_back": query, "hyde": query})  # 把模型输出尽量解析成字典，失败时直接回退到原 query。
        # `str(parsed.get(...) or query).strip() or query` 这串写法是在连做三层兜底：
        # 1. 先从 JSON 里取值；
        # 2. 没值就回退到原问题；
        # 3. 转字符串并去空白；
        # 4. 如果去完空白又是空串，再回退到原问题。
        step_back = str(parsed.get("step_back") or query).strip() or query  # 取更抽象的问题版本，并做字符串化、去空白、兜底。
        hyde = str(parsed.get("hyde") or query).strip() or query  # 取假设性答案版本，并做同样的清洗兜底。
        if step_back == query or hyde == query:
            trace["fallback_used"] = trace["fallback_used"] or not content.strip()  # 只要模型内容为空或已触发过回退，就把 fallback_used 记为 True。
        return {"step_back": step_back, "hyde": hyde}, trace  # 返回两个扩写版本和本阶段 trace。

    def _fuse_rankings(self, rankings: Iterable[list[ChunkCandidate]]) -> list[ChunkCandidate]:  # 把多路检索结果用 RRF 融合成一个总排序。
        """用 RRF（Reciprocal Rank Fusion）把多路排序结果融合成一个总榜单。"""

        fused_scores: defaultdict[str, float] = defaultdict(float)  # `defaultdict(float)` 表示不存在的键默认从 0.0 开始累计。
        merged: dict[str, ChunkCandidate] = {}  # 用 chunk_id 去重，并保留每个 chunk 的合并后对象。
        for ranking in rankings:  # rankings 是多路排序结果组成的可迭代对象，这里逐路处理。
            # `enumerate(ranking, start=1)` 表示从 1 开始编号，而不是默认的 0。
            for rank, candidate in enumerate(ranking, start=1):
                # RRF 的思想很简单：候选在某一路排序里越靠前，得到的加分越多。
                fused_scores[candidate.chunk_id] += 1.0 / (60 + rank)
                existing = merged.get(candidate.chunk_id)  # 看这个 chunk 之前是否已经在别的排序里出现过。
                if existing is None:
                    merged[candidate.chunk_id] = ChunkCandidate(chunk_id=candidate.chunk_id, content=candidate.content, metadata=dict(candidate.metadata), dense_score=candidate.dense_score, sparse_score=candidate.sparse_score)  # 第一次见到这个 chunk 时，先复制出一份独立候选对象。
                else:
                    #这里面取max是因为同一个 chunk 可能在原 query、step_back、HyDE 等多路 dense/sparse 检索中重复出现，并且每次分数不同；合并时保留最高 dense_score 和最高 sparse_score，表示这个 chunk 曾经达到过的最强匹配程度。
                    if candidate.dense_score is not None:
                        existing.dense_score = max(existing.dense_score or candidate.dense_score, candidate.dense_score)
                    if candidate.sparse_score is not None:
                        existing.sparse_score = max(existing.sparse_score or candidate.sparse_score, candidate.sparse_score)
        for chunk_id, score in fused_scores.items():  # 把累计好的融合分数回填到对应候选对象上。
            merged[chunk_id].fused_score = score  # 后续最终排序时直接按这个 fused_score 排。
        # `sorted(..., key=..., reverse=True)` 表示按 fused_score 从高到低排序。
        return sorted(merged.values(), key=lambda item: item.fused_score, reverse=True)

    def _rerank(self, query: str, candidates: list[ChunkCandidate], query_mode: str, progress_callback: ProgressCallback | None) -> tuple[list[ChunkCandidate], dict[str, Any]]:  # 在召回结果之上再做一次更精细的重排。
        """在召回结果基础上做二次重排，进一步挑出最值得送给模型的片段。"""

        if not candidates:
            return [], self._stage("rerank", detail="no_candidates")  # 没有候选时，直接返回空结果和对应 trace。
        if query_mode == "evaluative":
            # 评价型问题不额外走 LLM rerank，避免再引入一层主观判断。
            trace = self._stage("rerank", detail="evaluative_query")  # 评价型问题不走 LLM rerank，只记录原因。
            trace["ordered_chunk_ids"] = [candidate.chunk_id for candidate in candidates[: self.rerank_top_n]]  # 把最终保留的 chunk_id 列出来，方便调试查看。
            return candidates[: self.rerank_top_n], trace  # 直接截取前 N 个候选返回。
        if len(candidates) <= self.rerank_top_n:
            # 候选已经很少时，没必要为 rerank 再花一次模型调用。
            trace = self._stage("rerank", detail="small_candidate_set")  # 候选太少时，直接复用当前排序。
            trace["ordered_chunk_ids"] = [candidate.chunk_id for candidate in candidates[: self.rerank_top_n]]  # 直接记录当前前 N 个候选作为默认顺序。
            return candidates[: self.rerank_top_n], trace
        # 这里只取前 12 个候选给模型看，控制 prompt 长度和延迟。
        prompt_lines = [  # 先把候选压成适合给模型阅读的一行一条格式。
            f"- chunk_id={candidate.chunk_id} | source={candidate.metadata.get('source')} | page={candidate.metadata.get('page')} | text={compact_text(candidate.content, 220)}"
            for candidate in candidates[:12]
        ]
        prompt = (  # 构造 rerank 指令，强制模型只返回 JSON 和排序后的 chunk_id。
            "请对下面的知识库候选片段做相关性重排，并只返回 JSON。\n"
            "{\n"
            '  "ordered_chunk_ids": ["chunk-1", "chunk-2"],\n'
            '  "reason": "简短说明"\n'
            "}\n"
            f"用户问题：{query}\n候选片段：\n{chr(10).join(prompt_lines)}"
        )
        """
        最终这个prompt可能类似：
        请对下面的知识库候选片段做相关性重排，并只返回 JSON。
        {
        "ordered_chunk_ids": ["chunk-1", "chunk-2"],
        "reason": "简短说明"
        }
        用户问题：这个候选人适合算法岗吗？
        候选片段：
        - chunk_id=A | source=resume.pdf | page=1 | text=熟悉机器学习...
        - chunk_id=B | source=resume.pdf | page=2 | text=参与推荐系统...
        """
        content, trace = self._invoke("rerank", prompt, self.rerank_timeout_seconds, "正在重排检索结果...", progress_callback)  # 执行 rerank 阶段的大模型调用。
        parsed = safe_json_load(content or "", {"ordered_chunk_ids": [], "reason": "fallback"})  # 无论模型输出是否规范，都尽量解析出一个字典结构。
        # 字典推导式：把 chunk_id 映射回候选对象，后面按模型给出的顺序直接取值。
        candidate_map = {candidate.chunk_id: candidate for candidate in candidates}  # 建一个 `chunk_id -> 候选对象` 的映射，方便按模型返回顺序取回对象。
        # 带 `if ...` 的列表推导式表示：只保留清洗后不为空的 chunk_id。
        ordered_ids = [str(chunk_id).strip() for chunk_id in parsed.get("ordered_chunk_ids", []) if str(chunk_id).strip()]  # 清洗模型返回的 chunk_id 列表，去掉空白和空串。
        reranked = [candidate_map[chunk_id] for chunk_id in ordered_ids if chunk_id in candidate_map]  # 按模型指定顺序把真正的候选对象取出来。
        if content is None or not reranked:
            # 只要模型超时、报错或返回的 chunk_id 无法落回原候选，就退回初始排序。
            trace["fallback_used"] = True
            reranked = candidates[: self.rerank_top_n]  # 回退时直接用原始候选的前 N 个。
        trace["ordered_chunk_ids"] = [candidate.chunk_id for candidate in reranked[: self.rerank_top_n]]  # 把最终采用的 chunk 顺序写进 trace。
        trace["reason"] = parsed.get("reason", "")  # 如果模型给了重排理由，也顺手带出来。
        return reranked[: self.rerank_top_n], trace  # 返回最终保留的前 N 个候选和本阶段 trace。

    def _no_context_answer(self, query_mode: str) -> str:  # 完全没有证据时，生成统一的保守提示语。
        """在完全没有可用证据时，返回统一的保守提示语。"""

        if query_mode == "evaluative":
            return "当前知识库里还没有足够相关的资料，我暂时不能稳妥评价。建议上传更贴近问题的 PDF 或 TXT，或者把问题问得更具体。"  # 评价型问题在无证据时强调“不能稳妥评价”。
        return "当前知识库里还没有足够相关的资料。建议上传更贴近问题的 PDF 或 TXT，或者换一个更具体的问法。"  # 事实型问题在无证据时给出通用补资料提示。

    def _weak_match_answer(self, query_mode: str) -> str:  # 有命中但证据弱时，生成拒答式保守提示语。
        """在命中存在但证据偏弱时，明确拒绝给出过强结论。"""

        if query_mode == "evaluative":
            return "目前检索到的证据相关性偏弱，我暂时不能稳妥评价。你可以补充更相关的材料，或者改成更具体的事实型问题。"  # 评价型弱匹配时用更保守的拒答文案。
        return "目前检索到的证据相关性偏弱，我不想基于不可靠的片段直接作答。建议补充更相关的资料，或者换一个更具体的问题。"  # 事实型弱匹配时强调当前证据不可靠。

    def _fact_line(self, candidate: ChunkCandidate) -> str:  # 把一个候选 chunk 压成适合展示的一行事实描述。
        """把候选 chunk 压缩成一行适合直接展示给用户的事实摘要。"""

        source = str(candidate.metadata.get("source", "unknown"))  # 尽量取来源文件名，没有就回退为 unknown。
        page = candidate.metadata.get("page")  # 取页码信息，后面可能拼成“第 N 页”标签。
        # 这是三元表达式：如果 `page` 真的是整数，就生成“第 N 页”标签，否则留空。
        page_label = f" 第{page + 1}页" if isinstance(page, int) else ""  # 如果页码是从 0 开始存的，这里展示时会转成人类更习惯的从 1 开始。
        return f"{source}{page_label}：{compact_text(candidate.content, 140)}"  # 拼成“来源 + 页码 + 摘要”的单行事实描述。

    def _fallback_answer(self, query_mode: str, candidates: list[ChunkCandidate]) -> str:  # 模型超时或失败时，用现有证据拼出最小可用答案。
        """模型回答阶段失败时，基于当前证据拼一个最小可用的保底答案。"""

        # 生成式 + `join`：把前几条证据拼成多行 markdown 列表（-）。
        facts = "\n".join(f"- {self._fact_line(candidate)}" for candidate in candidates[: min(3, len(candidates))])  # 最多拿前 3 条证据，拼成 markdown 列表。
        if query_mode == "evaluative":
            return f"模型响应较慢，我先返回能确认的事实：\n{facts}\n\n基于当前证据，我只能给出保守判断：这些材料能支持基础描述，但暂时不建议延伸成更强的主观评价。"  # 评价型保底答案会先列事实，再保守下结论。
        return f"模型响应较慢，我先根据当前证据给出保底结果：\n{facts}\n\n如果你希望我继续细化回答，可以稍后重试，或者把问题问得更具体。"  # 事实型保底答案更偏直接给出当前可确认内容。

    def _generate(self, query: str, session_id: str, candidates: list[ChunkCandidate], query_mode: str, progress_callback: ProgressCallback | None) -> tuple[str, dict[str, Any]]:  # 组织 prompt 并生成最终回答。
        """把筛选后的证据片段和最近对话历史拼成 prompt，生成最终回答。"""

        if not candidates:
            return self._no_context_answer(query_mode), self._stage("answer", detail="no_candidates")  # 没有候选时，直接给无上下文回答。
        # 评价型和事实型问题共用一个 prompt 框架，但指令语气不一样。
        instructions = "先列出能确认的事实，再给出一句简短、保守的判断；如果证据不足，请明确说暂时不能稳妥评价。" if query_mode == "evaluative" else "直接回答用户问题，再补充关键依据；如果资料不足，请明确说明。"  # 按问题类型切换模型回答风格。
        # 这里的列表推导式会把每个候选证据压成一行，供模型顺序阅读。
        context_lines = [f"[证据{index}] source={candidate.metadata.get('source')} page={candidate.metadata.get('page')} text={compact_text(candidate.content, 320)}" for index, candidate in enumerate(candidates, start=1)]  # 把每条证据压成单行，便于模型顺序阅读。
        """
        最终这个 context_lines 可能类似：
        [
            "[证据1] source=resume.pdf page=0 text=候选人熟悉 Python、机器学习和深度学习...",
            "[证据2] source=resume.pdf page=1 text=参与推荐系统项目，负责特征工程和模型训练...",
            "[证据3] source=resume.pdf page=2 text=曾参加数学建模竞赛..."
        ]
        """
        prompt = f"你是一个专业的知识库问答助手。请严格依据参考资料作答，不要编造资料之外的信息。\n{instructions}\n\n最近对话：\n{self._format_history(session_id)}\n\n用户问题：{query}\n\n参考资料：\n{chr(10).join(context_lines)}"  # `chr(10)` 就是换行符 `\n`，这里把多条证据拼成多行文本。
        """
        你是一个专业的知识库问答助手。请严格依据参考资料作答，不要编造资料之外的信息。
        直接回答用户问题，再补充关键依据；如果资料不足，请明确说明。

        最近对话：
        user: 这份简历怎么样？
        assistant: 我需要结合资料判断。

        用户问题：这个候选人适合算法岗吗？

        参考资料：
        [证据1] source=resume.pdf page=0 text=候选人熟悉 Python、机器学习和深度学习...
        [证据2] source=resume.pdf page=1 text=参与推荐系统项目，负责特征工程和模型训练..."""
        content, trace = self._invoke("answer", prompt, self.answer_timeout_seconds, "正在生成回答...", progress_callback)  # 调用模型生成最终回答文本。
        if content is not None:
            return content, trace  # 模型正常返回时，直接把内容和 trace 交回上层。
        trace["fallback_used"] = True  # 模型没成功返回时，标记本阶段使用了兜底。
        self._emit(progress_callback, "answer", "模型响应较慢，正在返回保底结果...")  # 告诉前端当前在走保底分支。
        return self._fallback_answer(query_mode, candidates), trace  # 返回基于证据拼接的保底答案。

    def ingest(self, files: Sequence[Any]) -> dict[str, Any]:  # 导入一批文件，切分后写入向量库并更新 manifest。
        """导入一批文件到知识库，并返回每个文件的处理摘要。"""

        summaries: list[FileSummary] = []  # 收集每个文件的处理结果摘要，最后一起返回给前端。
        inserted_count = 0  # 统计本轮真正新入库了多少份文件。
        skipped_count = 0  # 统计本轮因为重复等原因跳过了多少份文件。
        for prepared_file in self._prepare_files(files):  # 先把输入文件标准化，再逐个执行导入。
            if self.manifest_store.has_file(prepared_file["file_id"]):
                # 如果同一份内容已经导入过，就按 MD5 直接跳过，避免重复入库。
                skipped_count += 1  # 重复文件计入跳过数。
                summaries.append(FileSummary(file_id=prepared_file["file_id"], filename=prepared_file["filename"], status="skipped", stored_path=str(prepared_file["stored_path"].relative_to(ROOT_DIR)), reason="same_file_md5"))  # 记录一条“因同内容重复而跳过”的摘要。
                continue
            documents = self._load_documents(prepared_file)# 如果文件没导入过，就加载文档内容 会根据文件类型进行处理（txt, pdf等）返回一个Document列表，这些Document里通常有 page_content 和 metadata 两个重要字段，metadata 里会有 page/page_number 等信息，后面切分和入库都要用到。
            # 切分器会把整份文档拆成更适合召回的短片段。
            split_documents = self.splitter.split_documents(documents)  # 把原始文档进一步拆成适合检索的多个短片段。
            enriched_documents: list[Document] = [] # 创建一个空列表，用来保存“补充 metadata 后”的文档片段。
            chunk_ids: list[str] = []  # 记录每个 chunk 的 id，写入 Chroma 时要和文档一一对应。
            created_at = utc_now()  # 本轮文件导入共用一个创建时间戳。
            # `enumerate(..., start=1)` 让 chunk 编号从 1 开始，更符合人类阅读习惯。
            for index, document in enumerate(split_documents, start=1):
                page = document.metadata.get("page")  # 不同解析器可能用 page / page_number，先取常见字段
                if page is None:
                    page = document.metadata.get("page_number")  # 如果没有 `page`，再兼容性回退到 `page_number`。
                # 这里把每个 chunk 的关键元数据统一补齐，后面检索和展示都会依赖它。
                metadata = {"source": prepared_file["filename"], "file_md5": prepared_file["file_id"], "page": page, "section": f"page-{page}" if page is not None else "section-1", "chunk_id": f"{prepared_file['file_id']}-{index:04d}", "created_at": created_at}
                chunk_ids.append(metadata["chunk_id"])  # 把新生成的 chunk_id 保存起来，后面写入向量库时要作为 ids 传入。
                enriched_documents.append(Document(page_content=document.page_content, metadata=metadata))  # 构造带统一 metadata 的新 Document。
            if enriched_documents:
                self.vector_store.add_documents(enriched_documents, ids=chunk_ids) #写入chroma向量库
            # manifest 里存的是“文件级摘要”，而不是每个 chunk 的明细。
            record = {"file_id": prepared_file["file_id"], "filename": prepared_file["filename"], "stored_path": str(prepared_file["stored_path"].relative_to(ROOT_DIR)), "chunks": len(enriched_documents), "created_at": created_at, "suffix": prepared_file["suffix"]}  # 准备一条文件级清单记录，写入 manifest。
            self.manifest_store.upsert_file(record)  # 把文件级摘要登记到 manifest，方便后续展示和删除。
            inserted_count += 1  # 成功导入的新文件数量加一。
            summaries.append(FileSummary(file_id=prepared_file["file_id"], filename=prepared_file["filename"], status="inserted", chunks=len(enriched_documents), stored_path=record["stored_path"], created_at=created_at))  # 记录一条导入成功摘要。
            logger.info("ingested file=%s file_id=%s chunks=%s", prepared_file["filename"], prepared_file["file_id"], len(enriched_documents))  # 写一条导入成功日志，便于排查和统计。
        # 文件集合变化后，BM25 索引缓存已经过期，置空等待下次懒加载重建。 
        self._sparse_index = None # 把旧的 BM25 索引清空，标记为“需要重新建立”。现在先不建；等真正用到 BM25 检索时再建
        # `asdict(summary)` 会把 dataclass 实例递归转换成普通字典，便于 JSON 返回。
        return {"inserted_count": inserted_count, "skipped_count": skipped_count, "file_summaries": [asdict(summary) for summary in summaries]}  # 返回本轮导入统计和每个文件的处理摘要。

    def delete_file(self, file_id: str) -> dict[str, Any]:  # 删除指定文件在 manifest、向量库和本地磁盘上的痕迹。
        """删除某个文件对应的 manifest、向量库记录和本地原文件。"""

        removed = self.manifest_store.remove_file(file_id)  # 先从 manifest 删除，并拿到被删掉的旧记录。
        """
        如果删除成功，removed 会是这个文件原来的记录，比如
        {
            "file_id": "abc123",
            "filename": "resume.pdf",
            "stored_path": "storage/uploads/abc123.pdf",
            "chunks": 8
        }
        """
        if removed is None: #如果没找到
            return {"deleted": False, "file_id": file_id, "reason": "not_found"}
        self.vector_store.delete(where={"file_md5": file_id}) # where是筛选条件，只删除 metadata 里面 file_md5 等于 file_id 的那些记录
        stored_path = ROOT_DIR / removed["stored_path"] # 构造原文件的完整路径 
        if stored_path.exists():
            stored_path.unlink() # 删除原文件
        self._sparse_index = None # 文件集合变化后，BM25 索引缓存已经过期，置空等待下次懒加载重建。
        logger.info("deleted file=%s", file_id)  # 记录删除日志，方便后续追踪。
        return {"deleted": True, "file_id": file_id}  # 返回删除成功结果。

    def get_summary(self) -> dict[str, Any]:  # 汇总当前知识库状态，供 UI 首页或状态面板展示。
        """返回知识库的总体摘要，供 UI 展示当前状态。"""

        files = self.manifest_store.list_files()  # 先取出 manifest 中登记的全部文件记录。
        return {"file_count": len(files), "chunk_count": self._collection_count(), "files": files, "sample_docs": sorted(path.name for path in SAMPLE_DOCS_DIR.glob("*") if path.is_file())}  # 汇总文件数、chunk 数、文件列表和示例文档名。

    def answer(self, query: str, session_id: str, progress_callback: ProgressCallback | None = None) -> dict[str, Any]:  # 执行完整的问答主流程，并返回回答、来源和调试信息。
        """
        执行完整问答流程。

        主流程顺序如下：
        1. 清洗 query，并判断问题类型。
        2. dense + sparse 检索。
        3. 必要时做 query expansion。
        4. 融合召回结果并判断是否弱匹配。
        5. 必要时做 rerank，再生成最终回答。
        6. 记录 sources、debug_trace 和聊天历史。
        """

        cleaned_query = compact_text(query) # 把用户输入的 query 进行压缩清洗，去掉多余空白，控制长度，避免后续处理时出现问题。
        if not cleaned_query:
            # 对空问题直接返回固定响应，同时构造一份最小调试信息，避免前端分支过多。
            return asdict(AnswerResult(
                answer="请输入一个更具体的问题。",
                sources=[],
                debug_trace={
                    "query": query,
                    "query_mode": "factual",
                    "request_status": "invalid_query",
                    "fallback_reason": "empty_query",
                    "used_query_expansion": False,
                    "weak_match_rejected": False,
                    "stages": [
                        self._stage("retrieve", detail="empty_query"),
                        self._stage("expansion", detail="empty_query"),
                        self._stage("rerank", detail="empty_query"),
                        self._stage("answer", detail="empty_query")
                    ]
                }
            ))
        
        query_mode = self._query_mode(cleaned_query)  # 先判断当前问题更偏事实型还是评价型。
        knowledge_chunk_count = self._collection_count() # 获取当前知识库里 chunk 的总数，作为后续判断是否做扩写的依据。
        self._emit(progress_callback, "retrieve", "正在检索知识片段...") # 通过 progress_callback 向前端发送当前阶段和提示信息，前端可以据此显示加载状态。
        retrieve_start = perf_counter() # 记录检索开始的时间戳，后续计算检索耗时用。
        dense_results = self._dense_search(cleaned_query, self.dense_top_k)  # 先跑向量检索。
        sparse_results = self._sparse_search(cleaned_query, self.sparse_top_k)  # 再跑 BM25 关键词检索。
        retrieve_trace = self._stage("retrieve", status="ok", duration_ms=int((perf_counter() - retrieve_start) * 1000), detail="retrieval_complete")  # 检索结束后生成一条 retrieve 阶段 trace。
        retrieve_trace["dense_hits"] = len(dense_results)  # 记录 dense 命中了多少条。
        retrieve_trace["sparse_hits"] = len(sparse_results)  # 记录 sparse 命中了多少条。

        # 如果 dense 没命中，`first_dense_score` 会是 `None`。
        first_dense_score = dense_results[0].dense_score if dense_results else None
        used_query_expansion = False  # 先默认这次没做扩写，后面如果触发再改成 True。
        enhanced_queries = {"step_back": "", "hyde": ""}  # 提前准备扩写结果占位结构，便于最终统一放进 debug_trace。
        # 先把原始 query 的 dense / sparse 结果放进去；后面如需扩写，再继续 append。
        ranking_lists: list[list[ChunkCandidate]] = [dense_results, sparse_results] # 原始的没进行扩写的 query 就有两路检索结果，先放在这个列表里；如果后续做了扩写，就继续往这个列表里追加新的检索结果，最后一起融合排序。
        if self._use_expansion(query_mode, knowledge_chunk_count, dense_results, first_dense_score):
            '''
            评价型问题：不扩写
            知识库太小：不扩写
            原始 Dense 检索效果很好：不扩写
            原始 Dense 检索效果差：扩写
            '''
            used_query_expansion = True  # 进入这个分支就说明本次确实触发了 query expansion。
            enhanced_queries, expansion_trace = self._expand(cleaned_query, progress_callback)  # 调用扩写逻辑，拿到两个增强 query 和对应 trace。
            # `extend([...])` 会把多个排序列表整体追加进去，而不是把列表本身当成单个元素。
            ranking_lists.extend([self._dense_search(enhanced_queries["step_back"], self.dense_top_k), self._sparse_search(enhanced_queries["step_back"], self.sparse_top_k), self._dense_search(enhanced_queries["hyde"], self.dense_top_k), self._sparse_search(enhanced_queries["hyde"], self.sparse_top_k)])
            """如果做了扩写，这里会多出四路检索结果，分别是 step_back 和 hyde 两个增强 query 的 dense 和 sparse 检索结果。最终 ranking_lists 里会有 6 路结果：原 query 的 dense/sparse + step_back 的 dense/sparse + hyde 的 dense/sparse。"""
        else:
            # 即使没做扩写，也补一条 trace，让调用方知道“为什么没做”。
            detail = "evaluative_query" if query_mode == "evaluative" else ("small_knowledge_base" if knowledge_chunk_count < 8 else "strong_dense_hit") # 根据不同情况区分不扩写的原因：评价型问题、知识库太小、原始 dense 命中强，都不扩写。
            expansion_trace = self._stage("expansion", detail=detail) # 生成一条 expansion 阶段的 trace，detail 字段里写明不扩写的具体原因，方便后续分析和前端展示。

        fused_candidates = self._fuse_rankings(ranking_lists)  # 把原 query 和扩写 query 的多路结果融合成一个总榜单。
        weak_match_rejected = self._reject_weak_match(query_mode, first_dense_score, sparse_results, fused_candidates)  # 判断证据是否弱到需要提前拒答。
        rerank_trace = self._stage("rerank", detail="not_run")  # 先放一个默认的 rerank trace，占位表示还没跑。
        answer_trace = self._stage("answer", detail="not_run")  # 同样先放一个默认的 answer trace。
        reranked_candidates: list[ChunkCandidate] = []  # 后面真正 rerank 出来的候选先初始化为空列表。
        answer_text = ""  # 最终回答文本先初始化为空串。
        request_status = "success"  # 默认把请求视为成功，后面根据分支再细化状态。
        fallback_reason = ""  # 兜底原因先留空，只有发生 fallback 时再填。

        if not fused_candidates:
            # 一条证据都没有时，不再继续 rerank / generate，直接返回“无上下文”提示。
            request_status, fallback_reason = "no_context", "no_candidates"  # 整体状态记为无上下文，原因是没有候选证据。
            rerank_trace = self._stage("rerank", detail="no_candidates")  # rerank 阶段也标记为“没有候选可排”。
            answer_trace = self._stage("answer", detail="no_candidates")  # answer 阶段标记为“没有候选可答”。
            answer_text = self._no_context_answer(query_mode)  # 直接生成一条无上下文提示语。 query_mode 不同会有不同的提示，评价型会强调“不能稳妥评价”，事实型则是更通用的“没有相关资料”。
            self._emit(progress_callback, "answer", "未找到足够相关的证据，已返回提示。")  # 把当前状态通知给前端。
        elif weak_match_rejected:  # 有候选，但证据太弱，按照策略提前拒绝继续作答。
            # 命中虽有结果，但质量不足以支撑回答时，提前中止，避免“硬答”。
            request_status, fallback_reason = "weak_match_rejected", "weak_match"  # 状态记为弱匹配拒答，原因写成 weak_match。
            rerank_trace = self._stage("rerank", detail="weak_match_rejected")  # rerank 阶段标记为因弱匹配而未继续。
            answer_trace = self._stage("answer", detail="weak_match_rejected")  # answer 阶段也记录为弱匹配拒答。
            answer_text = self._weak_match_answer(query_mode)  # 生成保守拒答文案。
            self._emit(progress_callback, "answer", "证据相关性偏弱，已返回保守结果。")  # 把弱匹配结果通知给前端。
        else:  # 证据数量和强度都还可以，继续走 rerank 和生成回答。
            """如果能走到这里，说明 fused_candidates 里至少有一些证据，而且不属于弱匹配拒答的情况，这时才真正进入 rerank 和 answer 阶段。
               如果rerank后没有结果了，说明回退也没用，只能走无上下文兜底；如果 rerank 成功拿到候选了，再进入最终生成阶段。
            """
            reranked_candidates, rerank_trace = self._rerank(cleaned_query, fused_candidates, query_mode, progress_callback)  # 证据足够时，先做一次 rerank。
            if not reranked_candidates:  # rerank 后竟然没有结果，说明回退也没产出可用候选。 正常来说，只要 fused_candidates 里面有内容，_rerank() 应该至少返回几个候选。但代码还是做了防御性判断。
                # rerank 理论上应该返回结果；如果空了，说明回退也失败，只能走无上下文兜底。
                request_status, fallback_reason = "no_context", "rerank_empty"  # 把这次请求记为无上下文，具体原因是 rerank 结果为空。
                answer_trace = self._stage("answer", detail="rerank_empty")  # answer 阶段记录为空 rerank 的兜底情况。
                answer_text = self._no_context_answer(query_mode)  # 回退到无上下文回答。
            else:  # rerank 成功拿到候选后，再进入最终生成阶段。
                """
                _generate()会把最近对话历史，用户当前问题，以及 rerank 后的候选证据一起拼成 prompt，调用模型生成最终回答文本。这个阶段最关键的就是让模型学会“严格根据提供的证据作答”，避免它“看到一些相关内容就开始发挥想象”。
                _generate() 内部也会做防御性设计，如果模型没正常返回，就用当前证据拼一个保底答案，并在 trace 里标记使用了兜底。
                """
                answer_text, answer_trace = self._generate(cleaned_query, session_id, reranked_candidates, query_mode, progress_callback)  # 再基于 rerank 结果生成最终回答。
                
                # 这里的 `any(...)` 会检查三个阶段里，只要有任何一个超时、报错或用了回退，
                # 就把整次请求标成 `partial_fallback`，方便前端提示“这是带兜底的结果”。
                if any(trace["status"] in {"timeout", "error"} or trace["fallback_used"] for trace in (expansion_trace, rerank_trace, answer_trace)): # trace["status"] 是否属于 {"timeout", "error"} 这个集合？如果 expansion、rerank 或 answer 这三个阶段里，任何一个阶段的状态是 timeout 或 error，或者任何一个阶段使用了 fallback，那么就进入这个分支。
                    request_status = "partial_fallback"  # 某个阶段不是完整成功时，把整次请求标为“部分兜底”。
                    """
                    判断的优先级：是否超时 > 是否报错 > 是否使用了 fallback。也就是说，回答阶段的超时和错误是最重要的指标，如果回答阶段没问题，再看 rerank，最后才看扩写。
                    """
                    if answer_trace["status"] == "timeout":  # 优先判断回答阶段是否超时。
                        fallback_reason = "answer_timeout"  # 记录更具体的兜底原因，便于前端展示和排查。
                    elif answer_trace["status"] == "error":  # 其次判断回答阶段是否报错。
                        fallback_reason = "answer_error"  # 标记为回答阶段错误。
                    elif rerank_trace["status"] == "timeout":  # 再看 rerank 阶段是否超时。
                        fallback_reason = "rerank_timeout"  # 标记为 rerank 超时。
                    elif rerank_trace["status"] == "error":  # 再看 rerank 阶段是否报错。
                        fallback_reason = "rerank_error"  # 标记为 rerank 错误。
                    elif expansion_trace["status"] == "timeout":  # 再看扩写阶段是否超时。
                        fallback_reason = "expansion_timeout"  # 标记为扩写超时。
                    elif expansion_trace["status"] == "error":  # 再看扩写阶段是否报错。
                        fallback_reason = "expansion_error"  # 标记为扩写错误。
                    elif answer_trace["fallback_used"]:  # 没超时没报错，但回答阶段使用了保底内容。
                        fallback_reason = "answer_fallback"  # 标记为回答阶段走了 fallback。
                    elif rerank_trace["fallback_used"]:  # rerank 阶段如果用了保底排序，也单独记录。
                        fallback_reason = "rerank_fallback"  # 标记为 rerank fallback。
                    else:  # 剩下的情况基本就是扩写阶段使用了保底 query。
                        fallback_reason = "expansion_fallback"  # 标记为扩写 fallback。
        """
        前面已经完成检索 → 扩写 → 融合 → 弱匹配判断 → rerank → 生成回答 的完整流程了。
        这里开始准备最终返回给接口层的内容了。
        最终返回的结构里，sources 字段会优先展示 rerank 后的结果，
        如果没有 rerank 结果但又不属于弱匹配拒答的情况，就退回展示融合榜单的前 N 个；
        如果连融合榜单都没有可用结果了，就直接返回空列表。
        回答文本则是根据不同分支生成的，可能是模型生成的回答，也可能是无上下文提示，或者是弱匹配拒答提示。
        """
        # 这个表达式有两层逻辑：
        # 1. 优先用真正 rerank 之后的候选；
        # 2. 如果没有 rerank 结果，但属于“弱匹配拒答”，就退回融合榜单的前 N 个当来源展示。
        source_candidates = reranked_candidates or (fused_candidates[: self.rerank_top_n] if weak_match_rejected else [])  # 最终来源优先用 rerank 结果，没有时再按规则回退。
        # 这里的列表推导式会把内部 `ChunkCandidate` 转成更适合 API 返回的 `RetrievedSource`。
        sources = [
            RetrievedSource(
                chunk_id=candidate.chunk_id,
                source=str(candidate.metadata.get("source", "")),
                file_md5=str(candidate.metadata.get("file_md5", "")),
                page=candidate.metadata.get("page"),
                section=str(candidate.metadata.get("section", "")),
                snippet=compact_text(candidate.content, 240), # 摘要片段内容
                fused_score=round(candidate.fused_score, 6),
                dense_score=candidate.dense_score,
                sparse_score=candidate.sparse_score
            )
            for candidate in source_candidates
        ]  # 把内部候选对象转换成 API 更适合返回的证据结构。
        # `debug_trace` 会把本次请求的关键中间状态都暴露出来，便于调试、展示和教学。
        debug_trace = {"query": cleaned_query, "query_mode": query_mode, "request_status": request_status, "fallback_reason": fallback_reason, "knowledge_chunk_count": knowledge_chunk_count, "dense_hits": len(dense_results), "sparse_hits": len(sparse_results), "first_dense_score": first_dense_score, "used_query_expansion": used_query_expansion, "enhancement_triggered": used_query_expansion, "weak_match_rejected": weak_match_rejected, "enhanced_queries": enhanced_queries, "fused_candidate_ids": [candidate.chunk_id for candidate in fused_candidates[:12]], "rerank": rerank_trace, "stages": [retrieve_trace, expansion_trace, rerank_trace, answer_trace]}  # 汇总这次请求的关键信息，方便调试、教学和前端展示。
        # 最后把这一轮问答写进历史，供后续 prompt 参考最近上下文。
        self.history_store.append(session_id, "user", cleaned_query)  # 先把用户这次提问写进历史。
        self.history_store.append(session_id, "assistant", answer_text)  # 再把本轮系统回答写进历史，供下次带上下文回答。
        logger.info("answer session_id=%s mode=%s status=%s enhancement=%s weak_match=%s first_dense_score=%s", session_id, query_mode, request_status, used_query_expansion, weak_match_rejected, first_dense_score)  # 记录本次问答的关键状态日志。
        return asdict(AnswerResult(  # 先构造 dataclass，再用 asdict 转成普通字典返回给接口层。
            answer=answer_text,  # 最终回答文本。
            sources=sources,  # 支撑回答的证据来源列表。
            debug_trace=debug_trace  # 整轮处理过程的调试信息。
        ))
        """
        最终返回的结构大概是这样的：
        {
            "answer": "候选人有机器学习相关项目经验，主要包括推荐系统项目和模型训练经历。",
            "sources": [
                {
                    "chunk_id": "abc123-0003",
                    "source": "resume.pdf",
                    "file_md5": "abc123",
                    "page": 1,
                    "section": "page-1",
                    "snippet": "候选人参与推荐系统项目，负责特征工程和模型训练...",
                    "fused_score": 0.032522,
                    "dense_score": 0.31,
                    "sparse_score": 1.42
                }
            ],
            "debug_trace": {
                "query": "候选人有哪些机器学习项目？",
                "query_mode": "factual",
                "request_status": "success",
                "fallback_reason": "",
                "knowledge_chunk_count": 35,
                "dense_hits": 8,
                "sparse_hits": 4,
                "first_dense_score": 0.31,
                "used_query_expansion": False,
                "weak_match_rejected": False,
                "fused_candidate_ids": ["abc123-0003", "abc123-0007"],
                "stages": [...]
            }
        }
        """        

@lru_cache(maxsize=1)  # 把这个无参工厂函数缓存成单例工厂，整个进程只创建一个服务对象。
def get_rag_service() -> ResumeRagService:  # 统一提供一个可复用的 ResumeRagService 实例入口。

    """
    返回一个进程内单例服务对象。

    `@lru_cache(maxsize=1)` 在这里不是为了“缓存多个结果”，
    而是为了让这个无参函数只创建一次 `ResumeRagService`。
    后续再次调用时，会直接复用同一个实例。
    如果没有这个装饰器，每次调用 `get_rag_service()` 都会创建一个新的 `ResumeRagService`，导致资源浪费和状态不一致。
    belike
    service1 = get_rag_service()
    service2 = get_rag_service()
    service3 = get_rag_service()
    这会导致很多东西重复初始化，比如
    Embedding 模型
    Chat 模型
    Chroma 向量库连接
    文本切分器
    ManifestStore
    FileHistoryStore
    BM25 缓存
    这些初始化可能比较慢，也没必要重复创建
    """

    return ResumeRagService()  # 第一次调用时创建服务实例，后续因为 lru_cache 会直接复用同一个对象。
