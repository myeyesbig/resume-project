"""
这个模块是一个“路径工具模块”。

它的核心作用只有一个：
帮我们稳定地得到项目里的绝对路径。

为什么这件事重要？
因为 Python 程序运行时，当前工作目录不一定总是项目根目录。
如果直接写相对路径，比如 `config/a.txt`，
程序有时能找到文件，有时就会报“找不到文件”。

所以这里提供两个函数：
1. `get_project_root()`：先找到项目根目录
2. `get_abs_path()`：再把相对路径拼成绝对路径

你可以把它理解成：
“以后别的模块如果要找项目里的文件，就先来这里拿标准路径。”
"""

import os


def get_project_root() -> str:
    """
    获取当前项目根目录的绝对路径。

    这个函数的思路是：
    1. 先找到当前文件 `path_tool.py` 自己的路径
    2. 再拿到这个文件所在目录，也就是 `utils`
    3. `utils` 的上一级目录就是项目根目录

    Returns:
        str: 项目根目录的绝对路径
    """
    # `__file__` 是 Python 提供的特殊变量，
    # 它表示“当前这个 .py 文件自己的路径”。
    #
    # `os.path.abspath(...)` 会把这个路径变成绝对路径，
    # 这样后面继续处理时更稳定。
    current_file = os.path.abspath(__file__)

    # `os.path.dirname(...)` 的作用是：
    # 取“这个路径所在的目录”。
    #
    # 如果 `current_file` 是：
    # D:/xxx/Agent项目/utils/path_tool.py
    #
    # 那这一行拿到的 `current_dir` 就会是：
    # D:/xxx/Agent项目/utils
    current_dir = os.path.dirname(current_file)

    # 再对 `current_dir` 取一次上一级目录。
    #
    # 如果 `current_dir` 是：
    # D:/xxx/Agent项目/utils
    #
    # 那这里得到的 `project_root` 就会是：
    # D:/xxx/Agent项目
    #
    # 这就是我们想要的项目根目录。
    project_root = os.path.dirname(current_dir)

    # 把结果返回给调用者。
    return project_root


def get_abs_path(relative_path: str) -> str:
    """
    把“相对于项目根目录的路径”转换成绝对路径。

    举个例子：
    如果项目根目录是：
        D:/demo_project
    传入参数是：
        config/config.txt
    最后返回的大致会是：
        D:/demo_project/config/config.txt

    Args:
        relative_path (str): 相对于项目根目录的路径

    Returns:
        str: 对应的绝对路径
    """
    # 第一步：先拿到项目根目录。
    # 你可以把它理解成“先确定起点”。
    project_root = get_project_root()

    # 第二步：把项目根目录和传入的相对路径拼起来。
    #
    # 这里用 `os.path.join(...)`，而不是手动字符串拼接，
    # 是因为它会自动处理不同操作系统下的路径分隔符。
    return os.path.join(project_root, relative_path)


# 只有在“直接运行这个文件”时，下面的代码才会执行。
# 如果只是被别的文件 import，这段不会执行。
if __name__ == '__main__':
    # 这里做一个最简单的测试：
    # 把相对路径 `config/config.txt` 转成绝对路径后打印出来。
    print(get_abs_path('config/config.txt'))
