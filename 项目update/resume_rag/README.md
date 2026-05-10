# resume_rag

面向简历展示和面试演示的知识库问答项目。

## 亮点

- `PDF + TXT` 统一导入
- `Dense + BM25 + RRF` 混合检索
- 事实型问题支持查询增强
- 评价型问题默认谨慎回答
- 模型超时后自动返回保底结果，不会一直转圈
- 右侧展示检索命中和调试轨迹，便于演示

## 启动

```powershell
pip install -r resume_rag/requirements.txt
copy resume_rag/.env.example resume_rag/.env
streamlit run resume_rag/app/streamlit_app.py
```

## 关键环境变量

- `RAG_CHAT_MODEL`
- `RAG_EMBEDDING_MODEL`
- `RAG_DENSE_TOP_K`
- `RAG_SPARSE_TOP_K`
- `RAG_RERANK_TOP_N`
- `RAG_DENSE_THRESHOLD`
- `RAG_MIN_ANSWER_DENSE_SCORE`
- `RAG_EXPANSION_TIMEOUT_SECONDS`
- `RAG_RERANK_TIMEOUT_SECONDS`
- `RAG_ANSWER_TIMEOUT_SECONDS`
- `RAG_LLM_MAX_RETRIES`
- `DASHSCOPE_API_KEY`

## 当前行为

- 评价型问题会优先列出证据，再给保守判断
- 与知识库明显弱相关的问题会拒绝硬答
- 查询增强、重排、回答三个阶段都带超时兜底
- `debug_trace` 会返回阶段耗时、回退原因和最终状态

## 学习资料

- `learning/README.md`：学习导航
- `learning/01_项目脑图与总览.md`：先建立整体脑图
- `learning/02_核心链路走读.md`：重点吃透 `ingest()` 和 `answer()`
- `learning/03_练习题与改动任务.md`：从会看过渡到会改
- `learning/04_面试表达与问答.md`：把源码理解压成面试表达
