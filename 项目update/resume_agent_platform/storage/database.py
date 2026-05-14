"""
这个模块定义平台自己的数据库模型和数据库连接。

主要职责包括：
1. 确定 SQLite 数据库文件的存放位置。
2. 用 SQLModel 定义 User、Conversation、Message 三张表。
3. 创建数据库 engine，并提供 FastAPI 依赖可用的 session 生成器。
4. 在应用启动时自动创建缺失的数据表。

这里的注释会解释：
- SQLModel 字段声明和表字段之间的关系。
- `Field(index=True)`、`primary_key=True`、`default_factory` 这些写法的用途。
- 为什么 SQLite 在 Web 服务里需要 `check_same_thread=False`。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 让类型标注延迟解析，避免导入时立刻求值。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

from datetime import datetime  # 导入日期时间类；`datetime.utcnow()` 可以获取当前 UTC 时间，后面用它生成 created_at/updated_at。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from pathlib import Path  # 导入路径处理类；`Path(...)` 把字符串路径变成路径对象，路径对象可以用 `.resolve()`、`.parents`、`/` 拼接路径。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。
from typing import Optional  # 导入可选类型标注；`Optional[int]` 等价于“这个值可以是 int，也可以是 None”。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。

from sqlmodel import Field, Session, SQLModel, create_engine  # 导入 SQLModel 核心工具；`Field()` 定义表字段，`Session` 操作数据库，`SQLModel` 定义模型，`create_engine()` 创建数据库连接入口。详细：`from ... import ...` 表示从某个模块里只导入需要的名字，后面可以直接使用这些类或函数，不必每次写完整模块路径。


# 这一段负责定位运行期存储目录，并确保 SQLite 文件所在目录存在。
ROOT_DIR = Path(__file__).resolve().parents[1]  # 计算平台项目根目录；`__file__` 是当前文件路径，`Path(...)` 转路径对象，`.resolve()` 转绝对路径，`.parents[1]` 取上上级目录。详细：`Path` 是 pathlib 的路径对象；`.resolve()` 转成绝对路径，`.parents[...]` 可以按层级向上找父目录。
STORAGE_DIR = ROOT_DIR / "storage"  # pathlib 里 `/` 被重载成路径拼接；这行等价于在项目根目录下面拼一个 storage 文件夹。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
STORAGE_DIR.mkdir(parents=True, exist_ok=True)  # 确保存储目录存在；`.mkdir()` 创建目录，`parents=True` 表示父目录不存在也创建，`exist_ok=True` 表示目录已存在不报错。详细：`.mkdir(...)` 用来创建目录；`parents=True` 会连父目录一起创建，`exist_ok=True` 表示目录已存在也不报错。
DB_PATH = STORAGE_DIR / "agent_platform.db"  # 再用 `/` 拼出 SQLite 数据库文件路径。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。


def utc_now() -> str:  # 定义一个返回字符串的时间工具函数，后面 `default_factory=utc_now` 会反复调用它。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    生成统一格式的 UTC 时间字符串。

    当 User、Conversation、Message 创建新记录时，
    SQLModel 会通过 default_factory 自动调用这个函数填充时间字段。

    这个函数主要做几件事：
    1. 获取当前 UTC 时间。
    2. 去掉微秒，让时间字符串更简洁。
    3. 转成 ISO 格式字符串。
    4. 在末尾加 Z，表示这是 UTC 时间。
    """

    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"  # 生成 UTC 时间字符串；`datetime.utcnow()` 取当前 UTC 时间，`.replace(microsecond=0)` 清掉微秒，`.isoformat()` 转字符串，`+ "Z"` 标记 UTC。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。


# 下面定义用户数据库表；`SQLModel, table=True` 表示这个类不仅是数据模型，也会映射成数据库表。
class User(SQLModel, table=True):  # 定义用户表模型；`class` 定义类，继承 `SQLModel`，`table=True` 表示这个类会真的变成数据库表。详细：`class` 用来定义类；继承 `BaseModel` 常用于请求体校验，继承 `SQLModel, table=True` 会映射成数据库表。
    """用户表，保存登录账号、密码哈希和角色信息。"""

    id: Optional[int] = Field(default=None, primary_key=True)  # 定义用户自增主键；`Field(default=None, primary_key=True)` 表示创建时为空，提交数据库后作为主键自动生成。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    username: str = Field(index=True)  # 定义用户名字段并建立索引；`Field(index=True)` 表示给 username 建索引，让按用户名查询更快。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    password_hash: str  # 只有类型标注没有 `Field(...)` 时，SQLModel 也会把它作为普通必填字段。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    role: str = Field(default="user", index=True)  # 定义用户角色字段；`default="user"` 表示不传 role 时默认普通用户，`index=True` 方便按角色筛选。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    display_name: str = Field(default="")  # 定义展示名字段；`default=""` 表示默认空字符串，这样创建用户时可以不传展示名。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    default_city: str = Field(default="上海")  # 默认城市写成“上海”；天气工具如果没拿到城市，会用这个字段。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    created_at: str = Field(default_factory=utc_now)  # 定义创建时间字段；`default_factory=函数名` 表示每创建一条记录就调用一次函数，不能写成 `utc_now()`。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。


# Conversation 表记录用户创建的会话列表，和 Message 表通过 conversation_id 关联。
class Conversation(SQLModel, table=True):  # 定义会话表模型；`table=True` 让每个 Conversation 对象对应数据库里一行会话记录。详细：`class` 用来定义类；继承 `BaseModel` 常用于请求体校验，继承 `SQLModel, table=True` 会映射成数据库表。
    """会话表，保存每个用户的聊天会话元信息。"""

    id: str = Field(primary_key=True)  # 定义会话主键；`primary_key=True` 表示这是主键，这里使用类似 `conv-xxx` 的字符串。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    user_id: int = Field(index=True)  # 定义会话所属用户；`user_id` 保存“这个会话属于哪个用户”，`index=True` 让查询某个用户的会话更快。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    title: str = Field(default="新会话")  # 定义会话标题；`Field(default=...)` 给字段设置默认值，前端不传标题时也能创建成功。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    created_at: str = Field(default_factory=utc_now)  # 每条会话创建时自动调用 `utc_now()` 生成创建时间。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    updated_at: str = Field(default_factory=utc_now)  # 每条会话创建时也先给一个更新时间；后续追加消息时会改这个字段。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。


# Message 表保存每轮对话内容，并额外保存 Agent 工具调用轨迹。
class Message(SQLModel, table=True):  # 定义消息表模型；一行 Message 就是一条用户或助手消息。详细：`class` 用来定义类；继承 `BaseModel` 常用于请求体校验，继承 `SQLModel, table=True` 会映射成数据库表。
    """消息表，保存用户和助手的聊天内容。"""

    id: Optional[int] = Field(default=None, primary_key=True)  # 自增主键常写成 `Optional[int] + default=None`，意思是创建前没有 ID，数据库提交后生成。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    conversation_id: str = Field(index=True)  # 保存这条消息属于哪个会话；`index=True` 让按 conversation_id 加载历史消息更快。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    role: str = Field(index=True)  # 定义消息角色字段；`role` 保存 user/assistant 等身份，加索引方便将来调试或统计。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    content: str  # 消息正文是必填字符串；没有默认值就表示创建 Message 时必须传 content。详细：冒号后面是类型标注，帮助你知道这个字段或参数应该是什么类型；Python 运行时通常不会因为标注自动转换数据。
    tool_trace_json: str = Field(default="[]")  # 工具轨迹存成 JSON 字符串；默认 `"[]"` 表示空列表。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。
    created_at: str = Field(default_factory=utc_now)  # 每条消息创建时自动调用 `utc_now()` 生成创建时间。详细：`Field(...)` 用来给 SQLModel 字段补充数据库规则，例如默认值、主键、索引或自动生成时间。


# engine 是 SQLModel 和数据库之间的连接入口，整个应用复用同一个 engine。
engine = create_engine(  # 创建数据库连接入口；`create_engine(...)` 返回 engine，后续所有 `Session(engine)` 都靠它连接数据库。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
    f"sqlite:///{DB_PATH}",  # f-string 会把 `{DB_PATH}` 替换成真实路径；`sqlite:///路径` 是 SQLAlchemy/SQLModel 的 SQLite 连接格式。详细：这是字符串字面量，通常作为提示词、日志模板或普通文本；如果前面有 `f`，里面的 `{变量}` 会被替换成真实值。
    connect_args={"check_same_thread": False},  # 配置 SQLite 线程检查；`connect_args` 传给底层 sqlite，`check_same_thread=False` 允许 FastAPI 多线程请求使用同一个数据库配置。详细：这是函数调用里的关键字参数；`connect_args=...` 明确告诉被调用函数这个值要传给哪个参数，比只按位置传参更清楚。
)  # engine 创建结束。详细：这是多行调用或字典/列表结构的收尾行；右括号负责结束前面打开的括号，逗号表示它可能还是外层结构里的一个元素。


def init_db() -> None:  # 初始化数据库的函数；返回 None，说明它只做建表动作。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    初始化平台需要的数据库表。

    后端应用启动时会调用这个函数，
    确保 SQLite 数据库里已经有 User、Conversation、Message 等表。

    这个函数主要做几件事：
    1. 读取 SQLModel 收集到的所有 table=True 模型。
    2. 使用全局 engine 连接 SQLite 数据库。
    3. 创建还不存在的数据表。
    4. 已存在的表不会重复创建，也不会清空数据。
    """

    SQLModel.metadata.create_all(engine)  # 创建所有缺失的数据表；`SQLModel.metadata` 收集所有 `table=True` 的模型，`.create_all(engine)` 按模型建表。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
    """去 storage/agent_platform.db 这个 SQLite 数据库里，检查 User、Conversation、Message 这些表有没有存在。如果不存在，就创建它们。"""

def get_session():  # 这是 FastAPI 依赖函数；接口里写 `Depends(get_session)` 时会自动执行它。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
    """
    为一次 FastAPI 请求提供数据库 session。

    当接口参数里写 Session = Depends(get_session) 时，
    FastAPI 会自动调用这个函数，并把 yield 出来的 session 传给接口。

    这个函数主要做几件事：
    1. 基于全局 engine 创建一个 SQLModel Session。
    2. 用 yield 把 session 交给当前请求使用。
    3. 请求处理完成后回到 with 代码块。
    4. 自动关闭数据库连接，避免连接泄漏。
    """

    with Session(engine) as session:  # 打开一次数据库会话；`Session(engine)` 创建 session，`with ... as ...` 确保用完后自动关闭。详细：`with` 是上下文管理语法；进入时打开资源，离开缩进块时自动关闭或清理，常用于文件、网络响应和数据库 session。
        yield session  # 把 session 交给 FastAPI 接口使用；`yield` 暂时交出对象，接口执行完后回到这里，with 会负责关闭连接。详细：`yield` 会产出一个值但不结束函数；调用方下次继续遍历时，函数会从这里后面接着执行，适合流式返回。
