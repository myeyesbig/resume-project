"""
这个模块负责实现一个最基础的 RAG 总结服务。

如果你刚接触 RAG，可以先把它理解成下面这条流程：

1. 用户先提出一个问题
2. 程序去向量库里检索和这个问题最相关的资料片段
3. 把这些检索结果整理成“上下文”
4. 再把“用户问题 + 上下文”一起交给大模型
5. 最后让大模型基于这些资料生成回答或总结

这个文件的核心类是 `RagSummarizeService`。
它把“检索”和“调用模型总结”这两步组合到一起了。

为什么要这样封装？
因为在实际项目里，RAG 往往不是只调用一次。
后面别的模块如果也要做“带知识检索的问答/总结”，
就可以直接复用这个类，而不用每次都手动拼流程。
"""

from langchain_core.output_parsers import StrOutputParser
from langchain_core.documents import Document
from model.factory import chat_model
from rag.vector_store import VectorStoreService
from utils.prompt_loader import load_rag_prompts
from langchain_core.prompts import PromptTemplate

def print_prompt(prompt):
    print('='*20)
    print(prompt.to_string())
    print('=' * 20)
    return prompt

class RagSummarizeService(object):
    """
    这个类负责执行 RAG 总结流程。

    它内部会准备好几样关键东西：
    1. 向量库服务对象
    2. retriever（检索器）
    3. prompt 文本
    4. prompt 模板对象
    5. 对话模型
    6. 最终调用链 chain

    为什么初始化时就一次性准备好这些对象？
    因为它们在后续每次执行 RAG 总结时都会被重复用到。
    提前准备好，可以让主流程代码更简洁。
    """

    def __init__(self):
        # 创建向量库服务对象。
        #
        # 为什么这里不是直接写检索逻辑，
        # 而是先创建 `VectorStoreService()`？
        # 因为向量库相关逻辑已经被封装到另一个类里了，
        # 这里直接复用它，职责会更清晰。
        self.vector_store = VectorStoreService()

        # 从向量库服务对象中拿到 retriever。
        #
        # retriever 的作用可以简单理解成：
        # “给它一个问题，它帮你去知识库里找最相关的资料片段”。
        self.retriever = self.vector_store.get_retriever()

        # 读取 RAG 使用的 prompt 原始文本。
        #
        # 为什么 prompt 要单独从文件里读取？
        # 因为把 prompt 单独放在文件中，比写死在代码里更方便维护。
        self.prompt_text = load_rag_prompts()

        # 把 prompt 文本转换成 PromptTemplate 对象。
        #
        # 为什么要转成模板对象？
        # 因为后面要往 prompt 里填入变量，比如：
        # - input：用户问题
        # - context：检索到的上下文
        self.prompt_template = PromptTemplate.from_template(self.prompt_text)

        # 取出项目里统一创建好的聊天模型。
        self.model = chat_model

        # 初始化完整调用链。
        #
        # 为什么这里单独调用 `_init_chain()`？
        # 这样可以把“链怎么组装”的逻辑单独放到一个方法里，
        # 构造函数看起来会更清楚。
        self.chain = self._init_chain()

    def _init_chain(self):
        """
        初始化 LangChain 调用链。

        这条链的结构是：
        prompt_template -> model -> StrOutputParser

        各部分作用如下：
        1. prompt_template：负责把变量填进 prompt 模板中
        2. model：负责真正调用大模型生成结果
        3. StrOutputParser：把模型输出解析成普通字符串

        为什么最后要接一个 `StrOutputParser()`？
        因为很多时候我们最终只想拿到“纯文本结果”，
        这样后续使用会更方便。
        """
        chain = self.prompt_template | print_prompt | self.model | StrOutputParser()
        return chain

    def retriever_docs(self, query: str) -> list[Document]:
        """
        根据用户问题去向量库中检索相关文档。

        Args:
            query (str): 用户输入的问题

        Returns:
            list[Document]: 检索到的文档对象列表
        """
        # `invoke(query)` 的意思是：
        # 把用户问题交给 retriever，让它返回最相关的文档片段。
        return self.retriever.invoke(query)

    def rag_summarize(self, query: str) -> str:
        """
        执行一次完整的 RAG 总结流程。

        流程如下：
        1. 根据用户问题检索相关文档
        2. 把这些文档整理成一个上下文字符串
        3. 把“问题 + 上下文”一起交给大模型
        4. 返回模型生成的文本结果

        Args:
            query (str): 用户输入的问题

        Returns:
            str: 模型最终生成的回答或总结
        """

        # 第一步：先去向量库里检索相关资料。
        context_docs = self.retriever_docs(query)

        # 这里准备一个空字符串，用来逐步拼接上下文。
        #
        # 为什么要拼成一个大字符串？
        # 因为大模型最终接收的 prompt 通常是文本形式，
        # 所以我们要先把检索结果整理成模型能直接读的文字。
        context = ''

        # 计数器，用来给每一段检索结果编号。
        #
        # 为什么要编号？
        # 因为这样上下文会更清晰，
        # 模型在阅读时更容易区分“这是第几条参考资料”。
        counter = 0

        # 遍历每一条检索出来的文档。
        for doc in context_docs:
            counter += 1

            # 把每条文档的正文内容和元数据都拼接到上下文里。
            #
            # `doc.page_content` 一般表示文档正文内容。
            # `doc.metadata` 一般表示附加信息，比如来源、页码、文件路径等。
            #
            # 为什么这里连 metadata 也一起放进去？
            # 因为元数据有时也能帮助模型理解上下文来源。
            context += f'[参考资料{counter}:内容{doc.page_content} | 元数据{doc.metadata}\n'

        # 最后把整理好的内容交给 chain。
        #
        # 这里传入的是一个字典，因为 prompt 模板里通常有多个变量槽位。
        # 这两个键的含义是：
        # - input：用户原始问题
        # - context：检索得到的上下文资料
        #
        # chain 会完成这几步：
        # 1. 把字典里的值填入 prompt 模板
        # 2. 调用模型生成结果
        # 3. 把结果解析成字符串
        return self.chain.invoke(
            {
                'input': query,
                'context': context
            }
        )


if __name__ == '__main__':
    # 下面这部分代码只会在“直接运行本文件”时执行，
    # 常用于做简单测试。

    # 创建一个 RAG 总结服务对象。
    rag = RagSummarizeService()

    # 给它一个问题，执行一次 RAG 总结。
    res = rag.rag_summarize('哪个扫地机器人最好')

    # 打印模型返回的结果。
    print(res)
