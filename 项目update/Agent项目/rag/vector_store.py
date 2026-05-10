"""
这个模块负责“向量库的构建和检索”。

如果你刚接触 RAG，可以先把它理解成这样：

1. 先把知识文件读进来
2. 再把大文本切成很多小段
3. 把这些小段转成向量，存进向量数据库
4. 用户提问时，再去向量库里找最相关的内容

这个文件的核心类是 `VectorStoreService`，
它把“建库”和“取检索器”这两件事封装到一起了。

为什么要这样写？
因为向量库通常不是一次性使用：
后面别的模块也会反复需要“加载知识”和“做检索”，
所以把相关逻辑集中在一个类里会更清晰，也更方便复用。
"""

from langchain_chroma import Chroma
from langchain_core.documents import Document
from utils.config_handler import chroma_conf
from model.factory import embed_model
from langchain_text_splitters import RecursiveCharacterTextSplitter
from utils.path_tool import get_abs_path
from utils.file_handler import pdf_loader, txt_loader, listdir_with_allowed_type, get_file_md5_hex
from utils.logger_handler import logger
import os


class VectorStoreService:
    """
    这个类负责管理向量库相关操作。

    目前它主要提供两类能力：
    1. 初始化向量库和文本切分器
    2. 读取知识文件并写入向量库
    3. 返回一个可直接使用的 retriever（检索器）

    为什么要把这些东西放到一个类里？
    因为这些对象之间是有关联的：
    向量库、切分器、配置项、嵌入模型，都是围绕同一个 RAG 流程服务的。
    放在一个类里可以减少散乱的全局代码。
    """

    def __init__(self):
        # 创建一个 Chroma 向量库实例。
        #
        # 这里传入了 3 个关键配置：
        # 1. collection_name：集合名，可以理解成这批向量数据的“名字”
        # 2. embedding_function：把文本转成向量的嵌入模型
        # 3. persist_directory：向量库落盘保存的位置
        #
        # 为什么初始化时就创建它？
        # 因为后面“写入文档”和“创建检索器”都要依赖这个对象。
        self.vector_store = Chroma(
            collection_name=chroma_conf["collection_name"],
            embedding_function=embed_model,
            persist_directory=chroma_conf["persist_directory"],
        )

        # 创建文本切分器。
        #
        # 为什么需要切分器？
        # 因为知识文件通常比较长，不能整篇直接塞进向量库。
        # 实际做 RAG 时，一般会先把长文档切成多个小块，
        # 再分别做向量化，这样检索效果通常会更稳定。
        self.spliter = RecursiveCharacterTextSplitter(
            chunk_size=chroma_conf["chunk_size"],
            chunk_overlap=chroma_conf["chunk_overlap"],
            separators=chroma_conf["separators"],
            length_function=len,
        )

    def get_retriever(self):
        """
        返回一个 retriever（检索器）。

        retriever 的作用是：
        给它一个问题，它会去向量库里找最相关的文本片段。

        这里的 `k` 表示一次最多取回多少条结果。
        """
        return self.vector_store.as_retriever(search_kwargs={"k": chroma_conf["k"]})

    def load_document(self):
        """
        读取知识文件、切分文本，并写入向量库。

        这个方法是整个文件里最核心的部分。

        它的大致流程是：
        1. 找到知识目录下所有允许类型的文件
        2. 对每个文件先计算 md5
        3. 如果这个 md5 之前已经处理过，就跳过
        4. 如果没处理过，就读取文件内容
        5. 把文档切分成更小的片段
        6. 把片段写入向量库
        7. 最后把这个文件的 md5 记录下来

        为什么这里要额外用 md5？
        因为这样可以避免同一个文件被重复导入。
        如果每次启动程序都重新把同样的文件塞进向量库，
        既浪费时间，也可能造成重复数据。

        Returns:
            None
        """

        def check_md5_hex(md5_for_check: str):
            """
            检查某个 md5 是否已经被记录过。

            这里的思路是：
            维护一个专门保存 md5 的文本文件。
            每次处理新文件前，先看它的 md5 是否已经出现在这个文件里。

            如果已经存在，说明这个文件以前大概率已经入过库，可以跳过。
            """
            if not os.path.exists(get_abs_path(chroma_conf["md5_hex_store"])):
                # 如果保存 md5 的文件还不存在，
                # 就先创建一个空文件。
                #
                # 为什么这里直接创建？
                # 因为后面无论是读取还是追加写入，都需要这个文件存在。
                open(get_abs_path(chroma_conf["md5_hex_store"]), "w", encoding="utf-8").close()

                # 文件刚创建时，里面当然还没有任何 md5，
                # 所以这里返回 False，表示“没找到重复”。
                return False

            # 如果 md5 记录文件已经存在，就逐行读取检查。
            with open(get_abs_path(chroma_conf["md5_hex_store"]), "r", encoding="utf-8") as f:
                for line in f.readlines():
                    # 去掉行尾换行符和两端空白。
                    line = line.strip()

                    # 如果找到完全相同的 md5，
                    # 就说明这个文件很可能已经处理过。
                    if line == md5_for_check:
                        return True

                # 如果整份文件都找完了还没命中，
                # 就说明这是一个新的 md5。
                return False

        def save_md5_hex(md5_for_check: str):
            """
            把新的 md5 追加保存到 md5 记录文件里。

            为什么这里用追加模式 `a`？
            因为我们不想覆盖旧记录，只想把新的 md5 接着写到最后。
            """
            with open(get_abs_path(chroma_conf["md5_hex_store"]), "a", encoding="utf-8") as f:
                f.write(md5_for_check + "\n")

        def get_file_documents(read_path: str):
            """
            根据文件类型，选择合适的 loader 去读取文档。

            为什么要单独封装成一个内部函数？
            因为这样主流程会更清晰：
            主循环只需要关心“给我文档列表”，
            不需要把“不同文件类型怎么读取”的分支判断散落在外面。
            """
            if read_path.endswith("txt"):
                return txt_loader(read_path)

            if read_path.endswith("pdf"):
                return pdf_loader(read_path)

            # 如果不是支持的文件类型，就返回空列表。
            return []

        # 先拿到知识目录下所有允许导入的文件路径。
        #
        # 这里通过 `allow_knowledge_file_type` 配置限制文件后缀，
        # 是为了避免把不需要的文件也误加入向量库。
        allowed_files_path: list[str] = listdir_with_allowed_type(
            get_abs_path(chroma_conf["data_path"]),
            tuple(chroma_conf["allow_knowledge_file_type"]),
        )

        # 遍历每一个允许导入的文件。
        for path in allowed_files_path:
            # 先计算当前文件的 md5。
            # 为什么先算 md5 再读取？
            # 因为如果已经处理过，就可以直接跳过，省去后面读取、切分、入库的成本。
            md5_hex = get_file_md5_hex(path)

            # 如果 md5 已经存在，说明这个文件大概率已经入过库。
            if check_md5_hex(md5_hex):
                logger.info(f"[加载向量知识] 文件 {path} 已处理过，本次跳过")
                continue

            try:
                # 先把文件读取成文档对象列表。
                documents: list[Document] = get_file_documents(path)

                # 如果没读到文档，就给出警告并跳过。
                if not documents:
                    logger.warning(f"[加载向量知识] 文件 {path} 未读取到有效文档内容")
                    continue

                # 把文档切分成更小的片段。
                #
                # 为什么要切分？
                # 因为过长的文本不适合直接做检索和向量化，
                # 分块之后更容易命中局部相关内容。
                split_document: list[Document] = self.spliter.split_documents(documents)

                # 如果切分后为空，也跳过。
                if not split_document:
                    logger.warning(f"[加载向量知识] 文件 {path} 切分后没有得到可用片段")
                    continue

                # 把切分后的文档写入向量库。
                #
                # 为什么不是写原始 documents？
                # 因为实际检索通常依赖“小片段”而不是整篇大文档。
                self.vector_store.add_documents(split_document)

                # 入库成功后，再把这个文件的 md5 记录下来。
                #
                # 为什么要放在成功入库之后再保存？
                # 因为如果入库失败但 md5 先记下来了，
                # 下次程序可能会误以为这个文件已经处理成功，从而跳过它。
                save_md5_hex(md5_hex)

                logger.info(f"[加载向量知识] 文件 {path} 已成功写入向量库")
            except Exception as e:
                # `exc_info=True` 的作用是：
                # 在日志里附带完整异常堆栈。
                #
                # 为什么这里建议保留堆栈？
                # 因为向量库、文件读取、文档切分这些步骤出错时，
                # 只看简短报错往往不够，需要完整堆栈来定位问题。
                logger.error(f"[加载向量知识] 文件 {path} 处理失败: {str(e)}", exc_info=True)
                continue


if __name__ == '__main__':
    # 直接运行本文件时，做一个简单的手动测试。

    # 创建向量库服务对象。
    vs = VectorStoreService()

    # 加载知识文件并写入向量库。
    vs.load_document()

    # 获取检索器。
    retriever = vs.get_retriever()

    # 用一个简单查询做测试。
    res = retriever.invoke("柴犬")
    for r in res:
        print(r.page_content)
        print("-"*20)
