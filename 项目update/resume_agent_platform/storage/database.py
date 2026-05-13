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

from __future__ import annotations  # 开启类型标注延迟解析；`__future__.annotations` 让类型标注延迟解析，避免导入时立刻求值。

from datetime import datetime  # 导入日期时间类；`datetime.utcnow()` 可以获取当前 UTC 时间，后面用它生成 created_at/updated_at。
from pathlib import Path  # 导入路径处理类；`Path(...)` 把字符串路径变成路径对象，路径对象可以用 `.resolve()`、`.parents`、`/` 拼接路径。
from typing import Optional  # 导入可选类型标注；`Optional[int]` 等价于“这个值可以是 int，也可以是 None”。

from sqlmodel import Field, Session, SQLModel, create_engine  # 导入 SQLModel 核心工具；`Field()` 定义表字段，`Session` 操作数据库，`SQLModel` 定义模型，`create_engine()` 创建数据库连接入口。


# 这一段负责定位运行期存储目录，并确保 SQLite 文件所在目录存在。
ROOT_DIR = Path(__file__).resolve().parents[1]  # 计算平台项目根目录；`__file__` 是当前文件路径，`Path(...)` 转路径对象，`.resolve()` 转绝对路径，`.parents[1]` 取上上级目录。
STORAGE_DIR = ROOT_DIR / "storage"  # pathlib 里 `/` 被重载成路径拼接；这行等价于在项目根目录下面拼一个 storage 文件夹。
STORAGE_DIR.mkdir(parents=True, exist_ok=True)  # 确保存储目录存在；`.mkdir()` 创建目录，`parents=True` 表示父目录不存在也创建，`exist_ok=True` 表示目录已存在不报错。
DB_PATH = STORAGE_DIR / "agent_platform.db"  # 再用 `/` 拼出 SQLite 数据库文件路径。


def utc_now() -> str:  # 定义一个返回字符串的时间工具函数，后面 `default_factory=utc_now` 会反复调用它。
    """返回不带微秒、以 Z 结尾的 UTC ISO 时间。"""

    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"  # 生成 UTC 时间字符串；`datetime.utcnow()` 取当前 UTC 时间，`.replace(microsecond=0)` 清掉微秒，`.isoformat()` 转字符串，`+ "Z"` 标记 UTC。


# 下面定义用户数据库表；`SQLModel, table=True` 表示这个类不仅是数据模型，也会映射成数据库表。
class User(SQLModel, table=True):  # 定义用户表模型；`class` 定义类，继承 `SQLModel`，`table=True` 表示这个类会真的变成数据库表。
    """用户表，保存登录账号、密码哈希和角色信息。"""

    id: Optional[int] = Field(default=None, primary_key=True)  # 定义用户自增主键；`Field(default=None, primary_key=True)` 表示创建时为空，提交数据库后作为主键自动生成。
    username: str = Field(index=True)  # 定义用户名字段并建立索引；`Field(index=True)` 表示给 username 建索引，让按用户名查询更快。
    password_hash: str  # 只有类型标注没有 `Field(...)` 时，SQLModel 也会把它作为普通必填字段。
    role: str = Field(default="user", index=True)  # 定义用户角色字段；`default="user"` 表示不传 role 时默认普通用户，`index=True` 方便按角色筛选。
    display_name: str = Field(default="")  # 定义展示名字段；`default=""` 表示默认空字符串，这样创建用户时可以不传展示名。
    default_city: str = Field(default="上海")  # 默认城市写成“上海”；天气工具如果没拿到城市，会用这个字段。
    created_at: str = Field(default_factory=utc_now)  # 定义创建时间字段；`default_factory=函数名` 表示每创建一条记录就调用一次函数，不能写成 `utc_now()`。


# Conversation 表记录用户创建的会话列表，和 Message 表通过 conversation_id 关联。
class Conversation(SQLModel, table=True):  # 定义会话表模型；`table=True` 让每个 Conversation 对象对应数据库里一行会话记录。
    """会话表，保存每个用户的聊天会话元信息。"""

    id: str = Field(primary_key=True)  # 定义会话主键；`primary_key=True` 表示这是主键，这里使用类似 `conv-xxx` 的字符串。
    user_id: int = Field(index=True)  # 定义会话所属用户；`user_id` 保存“这个会话属于哪个用户”，`index=True` 让查询某个用户的会话更快。
    title: str = Field(default="新会话")  # 定义会话标题；`Field(default=...)` 给字段设置默认值，前端不传标题时也能创建成功。
    created_at: str = Field(default_factory=utc_now)  # 每条会话创建时自动调用 `utc_now()` 生成创建时间。
    updated_at: str = Field(default_factory=utc_now)  # 每条会话创建时也先给一个更新时间；后续追加消息时会改这个字段。


# Message 表保存每轮对话内容，并额外保存 Agent 工具调用轨迹。
class Message(SQLModel, table=True):  # 定义消息表模型；一行 Message 就是一条用户或助手消息。
    """消息表，保存用户和助手的聊天内容。"""

    id: Optional[int] = Field(default=None, primary_key=True)  # 自增主键常写成 `Optional[int] + default=None`，意思是创建前没有 ID，数据库提交后生成。
    conversation_id: str = Field(index=True)  # 保存这条消息属于哪个会话；`index=True` 让按 conversation_id 加载历史消息更快。
    role: str = Field(index=True)  # 定义消息角色字段；`role` 保存 user/assistant 等身份，加索引方便将来调试或统计。
    content: str  # 消息正文是必填字符串；没有默认值就表示创建 Message 时必须传 content。
    tool_trace_json: str = Field(default="[]")  # 工具轨迹存成 JSON 字符串；默认 `"[]"` 表示空列表。
    created_at: str = Field(default_factory=utc_now)  # 每条消息创建时自动调用 `utc_now()` 生成创建时间。


# engine 是 SQLModel 和数据库之间的连接入口，整个应用复用同一个 engine。
engine = create_engine(  # 创建数据库连接入口；`create_engine(...)` 返回 engine，后续所有 `Session(engine)` 都靠它连接数据库。
    f"sqlite:///{DB_PATH}",  # f-string 会把 `{DB_PATH}` 替换成真实路径；`sqlite:///路径` 是 SQLAlchemy/SQLModel 的 SQLite 连接格式。
    connect_args={"check_same_thread": False},  # 配置 SQLite 线程检查；`connect_args` 传给底层 sqlite，`check_same_thread=False` 允许 FastAPI 多线程请求使用同一个数据库配置。
)  # engine 创建结束。


def init_db() -> None:  # 初始化数据库的函数；返回 None，说明它只做建表动作。
    """根据 SQLModel 元数据创建所有还不存在的表。"""

    SQLModel.metadata.create_all(engine)  # 创建所有缺失的数据表；`SQLModel.metadata` 收集所有 `table=True` 的模型，`.create_all(engine)` 按模型建表。
    """去 storage/agent_platform.db 这个 SQLite 数据库里，检查 User、Conversation、Message 这些表有没有存在。如果不存在，就创建它们。"""

def get_session():  # 这是 FastAPI 依赖函数；接口里写 `Depends(get_session)` 时会自动执行它。
    """为一次请求提供数据库会话，用完自动关闭。"""

    with Session(engine) as session:  # 打开一次数据库会话；`Session(engine)` 创建 session，`with ... as ...` 确保用完后自动关闭。
        yield session  # 把 session 交给 FastAPI 接口使用；`yield` 暂时交出对象，接口执行完后回到这里，with 会负责关闭连接。
