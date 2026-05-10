"""
这个模块专门负责“读取 prompt 文本文件”。

你可以把它理解成：
配置文件里先写好 prompt 文件放在哪里，
这个模块再根据配置去打开对应文件，把里面的文本读出来。

为什么不把 prompt 直接写死在 Python 代码里？
因为把 prompt 单独放在文件里，会更方便后续修改、替换和维护。
比如你想改提示词时，只需要改文本文件，不一定要改 Python 逻辑。

这个文件里一共有 3 个函数：
1. `load_system_prompt()`：读取主系统提示词
2. `load_rag_prompt()`：读取 RAG 总结用提示词
3. `load_report_prompt()`：读取报告生成用提示词

这 3 个函数的整体结构几乎一样，区别只是它们读取的配置项不同。
"""

# 从配置模块中导入 `prompt_conf`。
# 这个变量通常是一个字典，来自 `config/prompts.yml`。
# 里面保存了多个 prompt 文件路径，例如：
# - main_prompt_path
# - rag_summarize_prompt_path
# - report_prompt_path
from utils.config_handler import prompt_conf

# 导入项目里统一使用的 logger。
# 如果读取过程中出错，就可以把错误信息记录下来，方便排查。
from utils.logger_handler import logger

# 导入路径工具函数。
# 因为配置文件里保存的通常是“相对路径”，
# 所以这里要先转成“绝对路径”再去打开文件。
from utils.path_tool import get_abs_path


def load_system_prompts():
    # 这个函数的目标很明确：
    # 读取“系统提示词”文件，并把文件中的完整文本返回出去。
    #
    # 最终返回值通常是一个字符串，
    # 这个字符串就是 prompt 文件里的全部内容。

    # 第一步：先从配置字典 `prompt_conf` 里取出系统提示词文件路径。
    try:
        # `prompt_conf['main_prompt_path']` 的意思是：
        # 到配置字典里找键名为 `main_prompt_path` 的值。
        #
        # 这个值通常是一个相对路径，例如：
        # `prompts/main.txt`
        #
        # 然后再用 `get_abs_path(...)` 把它转换成绝对路径，
        # 这样后面 `open(...)` 时更稳定。
        system_prompt_path = get_abs_path(prompt_conf['main_prompt_path'])
    except KeyError as e:
        # 如果配置字典里根本没有 `main_prompt_path` 这个键，
        # Python 会抛出 `KeyError`。
        #
        # 这里先记录错误日志，
        # 再把异常继续抛出去，让调用者知道配置有问题。
        logger.error('[load_system_prompt] 配置文件中缺少 main_prompt_path 字段')
        raise e

    # 第二步：拿到路径后，真正去读取文件内容。
    try:
        # `open(..., 'r', encoding='utf-8')` 表示：
        # 用“只读模式”打开这个文本文件，并按 utf-8 编码读取。
        #
        # `.read()` 的作用是：
        # 一次性把整个文件内容全部读成一个字符串。
        #
        # 所以这个函数最后返回的是“提示词全文字符串”。
        return open(system_prompt_path, 'r', encoding='utf-8').read()

    except Exception as e:
        # 如果文件不存在、路径错误、编码异常，或者其他读取问题，
        # 都会进入这里。
        #
        # 我们同样先记日志，再把异常抛出去。
        logger.error(f'[load_system_prompt] 读取系统提示词失败: {str(e)}')
        raise e


def load_rag_prompts():
    # 这个函数和 `load_system_prompt()` 的结构是一样的，
    # 区别只是它读取的是 RAG 相关提示词文件。
    #
    # 返回值同样是一个字符串，
    # 内容是对应 prompt 文件中的全部文本。

    # 第一步：从配置里拿到 RAG prompt 的路径。
    try:
        # 这里读取的键名是 `rag_summarize_prompt_path`。
        # 它表示 RAG 总结提示词文件的位置。
        rag_prompt_path = get_abs_path(prompt_conf['rag_summarize_prompt_path'])
    except KeyError as e:
        # 如果配置里缺少这个字段，就记录错误并抛出异常。
        logger.error('[load_rag_prompt] 配置文件中缺少 rag_summarize_prompt_path 字段')
        raise e

    # 第二步：真正打开文件并读取全文。
    try:
        # 这里返回的是 RAG prompt 文件里的完整字符串内容。
        return open(rag_prompt_path, 'r', encoding='utf-8').read()

    except Exception as e:
        # 如果读取失败，就记录错误并抛出异常。
        logger.error(f'[load_rag_prompt] 读取 RAG 提示词失败: {str(e)}')
        raise e


def load_report_prompts():
    # 这个函数负责读取“报告生成”用的 prompt 文件。
    #
    # 它和前两个函数的套路完全一样：
    # 1. 先从配置里拿路径
    # 2. 再根据路径读取文本文件
    # 3. 最后返回文件内容字符串

    # 第一步：从配置字典中找到报告 prompt 的路径。
    try:
        # 这里读取的配置项是 `report_prompt_path`。
        report_prompt_path = get_abs_path(prompt_conf['report_prompt_path'])
    except KeyError as e:
        # 如果配置文件中没有这个键，
        # 说明配置不完整，所以记录错误并抛出异常。
        logger.error('[load_report_prompt] 配置文件中缺少 report_prompt_path 字段')
        raise e

    # 第二步：根据拿到的路径读取文件内容。
    try:
        # 返回报告 prompt 文件的全文内容。
        return open(report_prompt_path, 'r', encoding='utf-8').read()

    except Exception as e:
        # 如果文件打开失败、路径不对、编码有问题等，
        # 都会走到这里。
        logger.error(f'[load_report_prompt] 读取报告提示词失败: {str(e)}')
        raise e


# `if __name__ == '__main__':` 的意思是：
# 只有你直接运行这个文件时，下面的代码才会执行。
# 如果这个模块只是被别的文件 import，就不会执行这里。
if __name__ == '__main__':
    # 这里做了一个最简单的测试：
    # 直接把“报告 prompt”的内容打印出来，
    # 用来验证这个读取函数能不能正常工作。
    print(load_report_prompts())
