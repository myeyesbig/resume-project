"""
这个模块专门负责“读取配置文件”。

这里读取的配置文件格式是 YAML。
YAML 可以理解成一种很常见的配置文件写法，
适合保存模型名、路径、开关、参数等信息。

例如一个很简单的 YAML 片段可能长这样：

chat_model_name: gpt-4
temperature: 0.7

读取之后，Python 里通常会把它变成字典，
例如：
{
    "chat_model_name": "gpt-4",
    "temperature": 0.7
}

这个文件里提供了几个专门的读取函数，
分别读取不同用途的配置文件。
"""

import yaml
from utils.path_tool import get_abs_path


def load_rag_config(config_path: str = get_abs_path('config/rag.yml'), encoding: str = 'utf-8'):
    # 这个函数负责读取 RAG 相关配置。
    #
    # 参数 `config_path` 默认指向项目里的 `config/rag.yml`。
    # 参数 `encoding` 默认使用 utf-8。
    with open(config_path, 'r', encoding=encoding) as f:
        # `yaml.load(...)` 会把 YAML 文本解析成 Python 对象。
        # 在大多数这种配置场景里，返回值通常是字典。
        return yaml.load(f, Loader=yaml.FullLoader)


def load_chroma_config(config_path: str = get_abs_path('config/chroma.yml'), encoding: str = 'utf-8'):
    # 这个函数负责读取 Chroma 相关配置。
    # 结构和上面的函数基本一样，只是读取的文件不同。
    with open(config_path, 'r', encoding=encoding) as f:
        return yaml.load(f, Loader=yaml.FullLoader)


def load_prompts_config(config_path: str = get_abs_path('config/prompts.yml'), encoding: str = 'utf-8'):
    # 这个函数负责读取 prompts 配置。
    # 一般会包含各类 prompt 文件的路径信息。
    with open(config_path, 'r', encoding=encoding) as f:
        return yaml.load(f, Loader=yaml.FullLoader)


def load_agent_config(config_path: str = get_abs_path('config/agent.yml'), encoding: str = 'utf-8'):
    # 这个函数负责读取 agent 相关配置。
    with open(config_path, 'r', encoding=encoding) as f:
        return yaml.load(f, Loader=yaml.FullLoader)


# 下面这些全局变量会在模块被导入时就立即执行。
# 也就是说，只要其他文件 import 了这个模块，
# 这些配置就会提前被加载到内存中。

# 保存 RAG 配置
rag_conf = load_rag_config()

# 保存 Chroma 配置
chroma_conf = load_chroma_config()

# 保存 prompts 配置
prompt_conf = load_prompts_config()

# 保存 agent 配置
agent_conf = load_agent_config()


if __name__ == '__main__':
    # 简单测试：打印 RAG 配置中的聊天模型名称。
    print(rag_conf['chat_model_name'])
