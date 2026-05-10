from __future__ import annotations

# `from __future__ import annotations` 会让类型标注延迟求值。
# 这样像 `dict`、`Path` 这类类型写在函数签名里时，不需要在运行到定义处立刻求值。

import sys  # 提供 Python 运行时环境相关能力，这里主要用来调整模块搜索路径。
import uuid  # 用来生成唯一会话 ID，避免不同浏览器会话混在一起。
from pathlib import Path  # 提供更稳妥的路径拼接和路径定位方式。

import streamlit as st  # Streamlit 是这个页面应用的 UI 框架，页面元素都从这里创建。

# `Path(__file__).resolve().parents[2]` 的含义是：
# 1. `__file__` 是当前这个脚本文件的路径。
# 2. `resolve()` 会把它变成绝对路径。
# 3. `parents[2]` 表示回到上上上级目录，也就是当前项目工作区根目录。
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]  # 计算项目工作区根目录，后面导入本地包时会用到。
if str(WORKSPACE_ROOT) not in sys.path:  # 只有当工作区根目录还没在模块搜索路径里时，才需要手动插入。
    sys.path.insert(0, str(WORKSPACE_ROOT))  # 插到最前面，确保本地 `resume_rag` 包能被优先导入。

from resume_rag.core.service import SAMPLE_DOCS_DIR, get_rag_service  # 导入样例文档目录和服务单例工厂。

st.set_page_config(page_title="Resume RAG Demo", page_icon="📚", layout="wide")  # 设置页面标题、图标和宽屏布局。

st.markdown(
    """  # 这里直接写入一段原始 HTML/CSS，用来微调 Streamlit 默认样式。
    <style>
    .block-container {max-width: 1180px; padding-top: 1.6rem; padding-bottom: 2rem;}
    .metric-card {padding: 1rem; border: 1px solid rgba(38,92,170,.16); border-radius: 18px; background: #f8fbff;}
    </style>
    """,
    unsafe_allow_html=True,  # 允许渲染原始 HTML，否则上面的 `<style>` 会被当普通文本显示。
)

service = get_rag_service()  # 取到全局可复用的 RAG 服务对象，后面导入和问答都靠它。

# `st.session_state` 是 Streamlit 的会话级状态字典。
# 同一个浏览器会话里多次交互时，这里的值会被保留下来。
if "session_id" not in st.session_state:  # 首次进入页面时还没有会话 ID，就先创建一个。
    st.session_state["session_id"] = f"streamlit-{uuid.uuid4().hex[:8]}"  # `uuid4()` 生成随机 UUID，这里只取前 8 位让展示更短。 为什么要有{} 呢？因为 f-string 里需要把这个表达式包起来才能正确解析。 
if "messages" not in st.session_state:  # 初始化聊天消息列表，后面聊天区会直接读取它。
    st.session_state["messages"] = []  # 用列表按顺序保存 user / assistant 消息。
if "last_result" not in st.session_state:  # 初始化“上一次回答结果”，右侧命中展示区会依赖它。
    st.session_state["last_result"] = None  # 没有提问前先用 `None` 表示还没有结果。
if "last_status_message" not in st.session_state:  # 预留一个状态消息字段，便于后续扩展页面状态展示。比如 正在检索文档。。。。正在调用模型。。。。
    st.session_state["last_status_message"] = ""  # 初始值设为空字符串。


def render_status(result: dict) -> None:  # 根据回答结果里的状态字段，渲染页面顶部的提示信息。
    status = result.get("debug_trace", {}).get("request_status", "unknown")  # 连续 `get()` 是安全取值写法，某层缺失时不会直接报错。
    if status == "success":  # 请求完整成功时，用绿色成功提示。
        st.success("回答已生成。")  # `st.success()` 会渲染一个成功态提示框。
    elif status in {"weak_match_rejected", "no_context"}:  # 资料不足或弱匹配拒答时，用黄色警告提示。
        st.warning("当前资料不足，已返回保守结果。")  # 提醒用户当前回答偏保守。
    elif status == "partial_fallback":  # 部分阶段超时或失败但系统做了兜底时，仍用 warning 提示。
        st.warning("模型响应较慢，已自动切换到保底结果。")  # 明确告诉用户这是 fallback 结果。
    else:
        st.info("请求已完成。")  # 其他未知状态统一给一个中性提示。


st.title("简历版 RAG 演示")  # 页面主标题。
st.caption("支持 PDF / TXT 统一导入，包含 Dense + BM25、RRF 融合、查询增强、超时兜底和检索可解释性。")  # 页面副标题，用一句话概括核心能力。

summary = service.get_summary()  # 先读取一次知识库摘要，给顶部概览卡片使用。
metric_columns = st.columns(3)  # `st.columns(3)` 会创建 3 个并排列容器。 metric是指标的意思，这里我们用来展示知识库的几个核心指标：文件数、chunk 数和当前会话 ID。
metric_columns[0].markdown(
    f"<div class='metric-card'><strong>知识库文件数</strong><br>{summary['file_count']}</div>",  # 用 HTML 卡片展示当前知识库文件数。
    unsafe_allow_html=True,  # 允许 `<div>` 和 `<strong>` 这些 HTML 标签生效。
)
metric_columns[1].markdown(
    f"<div class='metric-card'><strong>Chunk 总数</strong><br>{summary['chunk_count']}</div>",  # 展示当前向量库里的 chunk 总数。
    unsafe_allow_html=True,  # 同样允许 HTML 卡片渲染。
)
metric_columns[2].markdown(
    f"<div class='metric-card'><strong>Session ID</strong><br>{st.session_state['session_id']}</div>",  # 展示当前会话 ID，便于排查多轮对话状态。
    unsafe_allow_html=True,  # 允许 HTML 卡片渲染。
)

# `st.columns([1.15, 1])` 表示左右两列按 1.15 : 1 的宽度比例分配空间。
left_column, right_column = st.columns([1.15, 1], gap="large")  # 左边偏宽放导入区，右边放检索命中和调试展示。

with left_column:  # `with` 语法表示接下来的组件都画到左侧这一列里。
    st.subheader("文档上传区")  # 左列第一块：上传和导入文档。
    uploaded_files = st.file_uploader("上传 PDF 或 TXT 文档", type=["txt", "pdf"], accept_multiple_files=True)  # 允许一次选择多个 TXT/PDF 文件。
    if st.button("导入上传文档", use_container_width=True) and uploaded_files:  # 只有按钮被点击且确实选了文件时才执行导入。
        result = service.ingest(uploaded_files)  # 把上传对象列表直接交给 service 统一处理。
        st.success(f"导入完成：新增 {result['inserted_count']} 个文件，跳过 {result['skipped_count']} 个重复文件。")  # 用提示框展示本次导入统计。
        for item in result["file_summaries"]:  # 逐条展示每个文件的处理摘要。
            st.write(item)  # `st.write()` 是 Streamlit 最通用的展示接口，字典会自动格式化。

    sample_paths = sorted(SAMPLE_DOCS_DIR.glob("*"))  # `glob("*")` 会取样例目录下的所有文件路径，再按名字排序。
    if st.button("导入内置样例文档", use_container_width=True) and sample_paths:  # 点击按钮且样例目录里确实有文件时，才批量导入样例。
        result = service.ingest(sample_paths)  # 这里直接传文件路径列表，service 内部会兼容这种输入形态。
        st.success(f"样例导入完成：新增 {result['inserted_count']} 个文件，跳过 {result['skipped_count']} 个重复文件。")  # 展示样例导入的统计结果。
        for item in result["file_summaries"]:  # 逐条列出样例文件的处理摘要。
            st.write(item)  # 显示单个文件的导入结果。

    st.subheader("当前知识库摘要区")  # 左列第二块：当前知识库状态列表。
    refreshed_summary = service.get_summary()  # 再读一次最新摘要，确保刚导入后的内容能立刻反映出来。
    if not refreshed_summary["files"]:  # 如果文件列表为空，说明当前知识库还没有导入任何文件。
        st.info("当前知识库为空。你可以先上传文档，或者先导入内置样例文档。")  # 给用户一个下一步操作提示。
    else:
        for item in refreshed_summary["files"]:  # 遍历所有已登记文件，逐个展示。
            with st.expander(f"{item['filename']} | {item['chunks']} chunks", expanded=False):  # `st.expander()` 可以折叠一块详细内容，默认先收起。
                st.write(item)  # 展示这个文件完整的摘要字典。

with right_column:  # 右侧列主要用来展示最近一次问答命中的证据和调试轨迹。
    st.subheader("检索命中展示区")  # 右列标题。
    if st.session_state["last_result"] is None:  # 还没有发起过提问时，这里先显示引导提示。
        st.info("提问后，这里会展示本次回答实际命中的证据片段，以及调试信息。")  # 告诉用户右侧区域之后会出现什么。
    else:
        result = st.session_state["last_result"]  # 取出最近一次问答结果。
        debug_trace = result.get("debug_trace", {})  # 安全取出调试轨迹，没有时回退为空字典。
        st.caption(
            f"状态：{debug_trace.get('request_status', 'unknown')} | "  # 第一段展示当前请求总体状态。
            f"模式：{debug_trace.get('query_mode', 'unknown')} | "  # 第二段展示问题模式，例如 factual / evaluative。
            f"兜底原因：{debug_trace.get('fallback_reason', '') or 'none'}"  # 第三段展示 fallback 原因，没有就显示 none。
        )
        if not result["sources"]:  # 没有任何证据来源时，给一个提示。
            st.warning("这次没有命中有效片段。")  # 说明当前回答没有拿到可展示的命中片段。
        for source in result["sources"]:  # 遍历最终返回的证据来源列表。
            with st.expander(
                f"{source['source']} | page={source['page']} | fused={source['fused_score']}",  # 折叠标题里展示来源文件、页码和融合分数。
                expanded=False,  # 默认不展开，避免右侧内容过长。
            ):
                st.write(source["snippet"])  # 展示这个证据片段的简短摘要。
        with st.expander("调试轨迹", expanded=False):  # 单独放一个折叠区展示完整 debug_trace。
            st.json(debug_trace)  # `st.json()` 会把字典格式化成更适合阅读的 JSON 树。

st.subheader("聊天区")  # 页面底部的聊天区域标题。
for message in st.session_state["messages"]:  # 先把当前会话历史消息按顺序重放出来。
    st.chat_message(message["role"]).write(message["content"])  # `st.chat_message(role)` 会渲染聊天气泡，再用 `.write()` 填内容。

prompt = st.chat_input("请输入你的问题，例如：卢博儒的教育背景是怎样的？")  # `st.chat_input()` 会在页面底部渲染一个聊天输入框。
if prompt:  # 只有用户真正提交了问题时，才进入问答流程。
    st.session_state["messages"].append({"role": "user", "content": prompt})  # 先把用户问题写进会话消息列表。
    st.chat_message("user").write(prompt)  # 立刻在页面上回显这条用户消息。
    status_placeholder = st.empty()  # `st.empty()` 会创建一个可反复覆盖更新的占位区域，适合放进度提示。之后可以用 `status_placeholder.info()`、`status_placeholder.error()` 等方法更新这个区域的内容。

    def progress_callback(stage_name: str, message: str) -> None:  # 这个回调会被 service 在不同阶段调用，用来把进度显示到页面上。
        status_placeholder.info(message)  # 每次收到阶段消息时，都用 info 提示框覆盖更新占位区。

    try:
        answer_result = service.answer(  # 调用核心问答服务，传入问题、会话 ID 和进度回调。
            prompt,  # 用户刚输入的原始问题文本。
            st.session_state["session_id"],  # 当前会话 ID，用来关联聊天历史。
            progress_callback=progress_callback,  # 把上面的 UI 回调传进去，service 处理过程中就能实时回传状态。
        )
    except Exception as exc:  # 如果问答过程中抛了未处理异常，就在 UI 层兜住，避免整页直接报错。
        answer_result = {  # 手工构造一个最小可用结果结构，保持页面后续渲染逻辑不需要额外分支。
            "answer": "处理请求时出现异常，我已停止等待。你可以稍后重试，或换一个更具体的问题。",  # 给用户一条明确的异常提示文案。
            "sources": [],  # 出现异常时没有可展示的证据来源。
            "debug_trace": {  # 仍然补一份最小调试信息，便于页面右侧继续展示状态。
                "query": prompt,  # 记录这次出问题的原始问题。
                "query_mode": "unknown",  # 异常时模式未知，先标成 unknown。
                "request_status": "error",  # 总体状态明确标记为 error。
                "fallback_reason": type(exc).__name__,  # `type(exc).__name__` 会取异常类名，例如 ValueError。
                "used_query_expansion": False,  # 异常兜底结构里先保守写 False。
                "weak_match_rejected": False,  # 同样默认没有进入弱匹配拒答分支。
                "stages": [],  # 没有可靠阶段信息时，先给空列表。
            },
        }
        status_placeholder.error("请求异常，已返回错误提示。")  # 用红色错误提示告诉用户本次请求异常结束。
    else:
        render_status(answer_result)  # 没有抛异常时，根据正常结果状态渲染对应提示。

    st.session_state["last_result"] = answer_result  # 保存本次完整结果，右侧命中展示区会读取它。
    st.session_state["messages"].append(
        {"role": "assistant", "content": answer_result["answer"]}  # 把助手回答也追加到聊天历史里。
    )
    st.chat_message("assistant").write(answer_result["answer"])  # 立刻在聊天区显示这条助手回答。
