# resume_agent_platform 变量图谱

本目录由 `tools/build_variable_atlas.py` 从头生成，不依赖旧生成器。
生成器已经支持核心变量的多行示例、字段结构说明和模型/运行阶段变化表。
推荐优先打开 `index.html` 阅读，界面按 Agent 主链路、模型上下文、前后端持久化、诊断与 RAG 分组。
在 `index.html` 的搜索框输入完整核心变量名（如 `tool_events`）会自动跳转到对应变量卡片，同时筛选底部全量索引。

- `index.html`：可搜索、可筛选的主阅读界面，核心变量分组展示
- `variable_atlas.docx`：整洁阅读版，包含示例代码块和阶段变化表
- `variable_atlas.md`：Markdown 归档版，适合检索和版本追踪
- `variables.json`：全量结构化变量索引

重新生成：

```bash
python3 tools/build_variable_atlas.py
```
