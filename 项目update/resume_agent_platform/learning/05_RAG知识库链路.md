# Day 5：RAG 知识库链路

## 今天要吃透的主线

`resume_agent_platform` 没有自己重写一套 RAG。它通过 `services/rag_tool.py` 接入旁边的 `resume_rag` 项目。

这是一种很常见的工程设计：

> 平台层只关心“我要知识库回答”，知识库层负责“怎么检索、怎么生成、怎么兜底”。

## 平台如何连接 RAG

文件：

```text
项目update/resume_agent_platform/services/rag_tool.py
```

核心代码思路：

```python
from resume_rag.core.service import get_rag_service

class RagToolService:
    def __init__(self):
        self.rag = get_rag_service()
```

`get_rag_service()` 使用单例模式。也就是说，整个进程里尽量复用同一个 RAG 服务对象，不重复初始化模型、向量库和索引。

## RagToolService 暴露了什么

| 方法 | 给谁用 | 作用 |
| --- | --- | --- |
| `knowledge_search()` | AgentRuntime | 根据用户问题检索知识库并回答 |
| `ingest_uploads()` | 管理员上传接口 | 把 TXT/PDF 导入知识库 |
| `delete_file()` | 管理员删除接口 | 删除指定知识库文件 |
| `knowledge_summary()` | 管理员页面 | 查看知识库文件摘要 |

## 管理员知识库流程

```mermaid
sequenceDiagram
    participant Admin as 管理员
    participant F as Streamlit Knowledge Admin
    participant B as FastAPI 后端
    participant Bridge as RagToolService
    participant R as resume_rag
    participant V as Chroma 向量库
    participant M as knowledge_manifest.json

    Admin->>F: 选择 TXT/PDF 文件
    F->>B: POST /api/knowledge/upload
    B->>B: require_admin()
    B->>Bridge: ingest_uploads(files)
    Bridge->>R: rag.ingest(files)
    R->>R: 加载文件、切分 chunk
    R->>V: 写入向量
    R->>M: 更新文件清单
    R-->>Bridge: 返回导入结果
    Bridge-->>B: 返回结果
    B-->>F: 显示导入成功
```

## RAG 检索链路图

```mermaid
flowchart TB
    Q["用户问题"] --> Clean["清洗问题"]
    Clean --> Mode["_query_mode()<br/>事实型/评价型"]
    Clean --> Dense["_dense_search()<br/>向量检索"]
    Clean --> Sparse["_sparse_search()<br/>BM25 关键词检索"]
    Dense --> ExpandCheck{"是否需要查询增强？"}
    Sparse --> Fuse["_fuse_rankings()<br/>RRF 融合排序"]
    ExpandCheck -->|需要| Expand["_expand()<br/>step_back + hyde"]
    Expand --> MoreSearch["扩写 query 再检索"]
    MoreSearch --> Fuse
    ExpandCheck -->|不需要| Fuse
    Fuse --> Weak{"证据是否太弱？"}
    Weak -->|太弱| Conservative["保守拒答"]
    Weak -->|可用| Rerank["_rerank()<br/>重排"]
    Rerank --> Generate["_generate()<br/>基于证据生成回答"]
    Conservative --> Result["answer + sources + debug_trace"]
    Generate --> Result
```

## RAG 是什么

RAG 是 Retrieval-Augmented Generation，中文常叫“检索增强生成”。

普通大模型回答：

```text
用户问题 -> 大模型 -> 回答
```

RAG 回答：

```text
用户问题 -> 检索资料 -> 找到证据 -> 大模型基于证据回答
```

这样做的好处：

- 回答更贴近你的资料。
- 可以展示来源。
- 遇到没证据的问题可以拒答。
- 面试时更容易讲清“怎么减少胡说八道”。

## Dense 和 BM25 为什么都要有

`resume_rag` 使用混合检索：

- Dense 检索：看语义相似度。比如“滤网多久换”和“HEPA 滤网维护周期”语义接近。
- BM25 检索：看关键词命中。比如型号、专有名词、具体术语更容易命中。

只用 Dense 可能漏掉精确关键词。只用 BM25 又不懂语义。混合起来更稳。

## RRF 融合是什么

RRF 是 Reciprocal Rank Fusion。你不用背公式，只要理解：

> 它把多路检索结果按排名融合，多个榜单都靠前的文档会更靠前。

这个项目里，Dense 结果、BM25 结果、扩写 query 的结果都会进入融合。

## 查询增强是什么

查询增强就是把用户原问题改写成更容易检索的版本。

项目里有两种增强：

- `step_back`：退一步，问更抽象、更上位的问题。
- `hyde`：假设生成一个可能答案，再用这个假想答案去检索。

但不是每次都做增强。项目会判断：

- 评价型问题默认不扩写，避免过度发挥。
- 知识库太小时不扩写。
- 原始 Dense 命中已经强时不扩写。
- 原始命中较弱时才扩写。

## 弱相关拒答

弱相关拒答是这个项目很值得讲的亮点。

如果检索到的证据太弱，系统不会硬编答案，而是返回保守提示。

面试可以这样说：

> 我没有让模型拿到一点点相关内容就强行回答，而是在检索阶段增加了弱相关判断。证据不足时直接走保守拒答，避免看似流畅但没有依据的回答。

## debug_trace 是什么

`resume_rag` 的 `answer()` 返回：

```json
{
  "answer": "...",
  "sources": [...],
  "debug_trace": {...}
}
```

其中：

- `answer`：最终回答。
- `sources`：引用到的证据片段。
- `debug_trace`：检索、扩写、重排、生成的阶段信息。

`debug_trace` 对学习和面试都很有价值，因为它能说明系统不是黑盒。

## 平台聊天里什么时候会调 RAG

AgentRuntime 的 `_knowledge_search()` 会调用：

```python
self.rag_tool_service.knowledge_search(query=query, session_id=conversation_id)
```

常见触发场景：

- 默认问题：先查知识库。
- 报告类问题：查完业务报表后补充知识库依据。
- 天气类问题：查完天气后补充设备维护知识。

## 今天的小任务

回答这 5 个问题：

1. `resume_agent_platform` 为什么不直接 import 一堆 RAG 内部函数，而是通过 `rag_tool.py` 包一层？
2. 上传知识库文件时，管理员接口为什么要先 `require_admin()`？
3. Dense 和 BM25 分别擅长什么？
4. 弱相关拒答解决什么问题？
5. `answer`、`sources`、`debug_trace` 分别给谁看？

