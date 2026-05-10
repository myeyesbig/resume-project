# `resume_rag` 学习导航

这套材料是给“能跑项目，但还没完全吃透源码”的状态设计的。

先看大图：

- [resume_rag_offline_flow.png](./resume_rag_offline_flow.png)：离线建库流程图
- [resume_rag_online_flow.png](./resume_rag_online_flow.png)：在线问答流程图
- [resume_rag_structure.svg](./resume_rag_structure.svg)：离线 + 在线合并版结构图

建议按下面顺序学习：

1. [01_项目脑图与总览.md](./01_%E9%A1%B9%E7%9B%AE%E8%84%91%E5%9B%BE%E4%B8%8E%E6%80%BB%E8%A7%88.md)
2. [02_核心链路走读.md](./02_%E6%A0%B8%E5%BF%83%E9%93%BE%E8%B7%AF%E8%B5%B0%E8%AF%BB.md)
3. [03_练习题与改动任务.md](./03_%E7%BB%83%E4%B9%A0%E9%A2%98%E4%B8%8E%E6%94%B9%E5%8A%A8%E4%BB%BB%E5%8A%A1.md)
4. [04_面试表达与问答.md](./04_%E9%9D%A2%E8%AF%95%E8%A1%A8%E8%BE%BE%E4%B8%8E%E9%97%AE%E7%AD%94.md)

推荐节奏：

- 第 1 轮：只看总览，先建立脑图。
- 第 2 轮：只看 `ingest()` 和 `answer()`，把主链路讲顺。
- 第 3 轮：挑 1-2 个小练习自己改。
- 第 4 轮：把面试表达背成自己的话。

学习目标不是背代码，而是达到这 3 个结果：

- 看得懂：知道页面、服务、存储三层分别做什么。
- 改得动：能改阈值、提示词、展示逻辑这类小功能。
- 讲得清：能用 30 秒和 2 分钟两种版本介绍项目。

学习时建议始终围绕这 4 个入口：

- `resume_rag/app/streamlit_app.py`
- `resume_rag/core/service.py`
- `resume_rag/storage/knowledge_manifest.json`
- `resume_rag/storage/chat_history/`
