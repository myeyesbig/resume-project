"""
这个模块负责用户认证相关逻辑，包括密码哈希、JWT 令牌、注册、登录和令牌反查用户。

主要职责包括：
1. 使用 passlib 对明文密码做不可逆哈希，避免数据库保存明文密码。
2. 使用 JWT 生成登录令牌，让前端后续请求可以带 Bearer Token 访问接口。
3. 控制第一个用户自动成为管理员，以及是否允许后续用户注册管理员身份。
4. 根据 token 找回当前登录用户，供 FastAPI 依赖注入使用。

这里的注释会同时解释：
- 密码哈希和密码校验的区别。
- JWT payload 里各字段的用途。
- SQLModel 的查询语句应该怎么读。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__` 是 Python 的未来特性开关，`annotations` 表示类型标注先当字符串保存，运行时不急着解析。

import os  # 导入读取环境变量的标准库；`os.getenv()` 可以从系统环境变量里读取配置。
from datetime import datetime, timedelta, timezone  # 导入处理时间的工具；`datetime` 表示日期时间，`timedelta` 表示时间长度，`timezone.utc` 表示 UTC 零时区。

from jose import JWTError, jwt  # 导入 JWT 相关工具；`jwt` 用来生成/解析登录令牌，`JWTError` 是 token 无效、过期、签名错误时会抛出的异常类型。
from passlib.context import CryptContext  # 导入密码哈希管理器；`CryptContext` 负责“生成密码哈希”和“校验密码哈希”。
from sqlmodel import Session, select  # 导入数据库会话和查询构造器；`Session` 是一次数据库连接/事务对象，`select()` 用来写“我要查哪张表”。

from resume_agent_platform.storage.database import User  # 导入用户表模型；`User` 是用户表对应的 Python 类，后面会用它查询和创建用户记录。


# 这一段是认证模块的全局配置，模块加载时读取一次，后续函数直接复用。
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")  # 创建全局密码哈希工具；`CryptContext(...)` 创建密码工具，`schemes=[...]` 指定用 pbkdf2_sha256 算法，`deprecated="auto"` 表示旧算法自动标记为过时。
SECRET_KEY = os.getenv("APP_SECRET_KEY", "resume-agent-platform-dev-secret")  # 读取 JWT 签名密钥；`os.getenv(变量名, 默认值)` 读取环境变量，如果没配置 `APP_SECRET_KEY`，就使用第二个参数作为开发默认密钥。
ALGORITHM = "HS256"  # 设置 JWT 签名算法；`HS256` 表示用同一个密钥进行签名和验证。
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))  # 读取 token 有效期分钟数；`os.getenv(...)` 返回字符串，`int(...)` 把 `"720"` 这种数字字符串转成整数。
ALLOW_ADMIN_SIGNUP = os.getenv("ALLOW_ADMIN_SIGNUP", "true").lower() == "true"  # 读取是否允许注册管理员；`.lower()` 把字符串转小写，`== "true"` 把配置字符串转换成布尔值 True/False。


def hash_password(password: str) -> str:  # 定义“生成密码哈希”的函数；`def` 定义函数，`password: str` 表示参数应是字符串，`-> str` 表示返回值也是字符串。
    """对用户密码做哈希，返回可存入数据库的字符串。"""

    return pwd_context.hash(password)  # 生成并返回密码哈希；`pwd_context.hash(明文密码)` 会自动加盐并生成不可逆哈希，返回值是可存入数据库的长字符串。


def verify_password(password: str, hashed_password: str) -> bool:  # 定义“校验密码是否正确”的函数；它接收“用户输入的明文密码”和“数据库里的哈希”，返回布尔值 True/False。
    """验证登录时输入的密码是否和数据库中的哈希一致。"""

    return pwd_context.verify(password, hashed_password)  # 返回密码校验结果；`verify(明文, 哈希)` 会重新计算并比较，匹配返回 True，不匹配返回 False。


def create_access_token(user: User) -> str:  # 定义“创建登录 token”的函数；`user: User` 表示传入一条用户表记录，函数返回一个 JWT token 字符串。
    """创建一个带用户身份和过期时间的 JWT。"""

    expire_at = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)  # 计算 token 的过期时间；`datetime.now(timezone.utc)` 获取当前 UTC 时间，`timedelta(minutes=数字)` 创建分钟长度，`+` 表示当前时间再往后推这些分钟。
    payload = {  # 组装 JWT 里要保存的信息；`{...}` 创建字典，JWT 的 payload 就是“要放进令牌里的信息字典”。
        "sub": str(user.id),  # 保存 token 属于哪个用户；`str(user.id)` 把用户 ID 转成字符串，JWT 标准里 `sub` 表示 subject。
        "username": user.username,  # 保存用户名；`user.username` 读取 User 对象的 username 属性，方便调试和前端识别。
        "role": user.role,  # 保存用户角色；`user.role` 读取用户角色，前端可用它判断是否展示管理员功能。
        "exp": expire_at,  # 保存 token 过期时间；`exp` 是 JWT 约定字段，`jwt.decode()` 会自动检查这个时间是否已过期。
    }  # payload 定义结束。
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)  # 生成并返回 JWT 字符串；`jwt.encode(内容, 密钥, algorithm=算法)` 会把 payload 签名，别人没有密钥就不能伪造。类似eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.xxx.yyy


def decode_access_token(token: str) -> dict:  # 定义“解析登录 token”的函数；它接收 token 字符串，成功时返回原来的 payload 字典，失败时 jose 会抛异常。
    """验证 JWT 签名和过期时间，并返回 payload。"""

    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])  # 解析并验证 JWT；`jwt.decode(token, 密钥, algorithms=[允许算法])` 会验证签名、算法和过期时间，然后返回原 payload。


# 注册流程负责创建用户，并处理“首个用户默认管理员”的产品规则。
def register_user(
    session: Session,  # 接收数据库会话；`session` 是数据库会话对象，用它执行查询、添加数据、提交事务。
    username: str,  # 接收用户名；`username` 是字符串，这里假设 API 层已经用 `.strip()` 去掉首尾空格。
    password: str,  # 接收明文密码；`password` 只短暂使用，马上会通过 `hash_password()` 变成哈希。
    display_name: str,  # 接收展示名；如果为空，后面会用 `display_name or username` 回退到用户名。
    default_city: str,  # 接收默认城市；天气工具没有城市参数时会用它。
    requested_role: str = "user",  # 接收请求角色并提供默认值；`= "user"` 表示调用者不传时自动使用普通用户角色。
) -> User:  # 声明返回用户对象；`-> User` 表示函数最后会返回一个 User 对象，也就是数据库里的用户记录。
    """注册新用户；首个用户自动成为管理员。"""

    existing = session.exec(select(User).where(User.username == username)).first()  # 查询是否已有同名用户；`select(User)` 查询 User 表，`.where(...)` 加筛选条件，`session.exec(...)` 执行查询，`.first()` 取第一条或 None。
    if existing is not None:  # 判断用户名已被占用；`is not None` 表示变量不是空值，也就是数据库里已经查到了同名用户。
        raise ValueError("用户名已存在")  # 主动抛出业务错误；`raise` 抛出异常，`ValueError(...)` 表示这是一个业务值不合法的问题。

    first_user = session.exec(select(User)).first() is None  # 判断这是不是系统第一个用户；`select(User)` 不加 where 表示查用户表任意一条，`.first() is None` 表示用户表目前为空。
    normalized_role = requested_role if requested_role in {"admin", "user"} else "user"  # 清洗用户请求的角色；三元表达式 `x if 条件 else y` 表示条件成立取 x，否则取 y，`in {...}` 判断角色是否在允许集合里。
    resolved_role = "admin" if first_user else normalized_role  # 计算最终角色；如果 `first_user` 为 True，第一个注册用户强制是 admin，否则用上面校验后的角色。
    if resolved_role == "admin" and not first_user and not ALLOW_ADMIN_SIGNUP:  # 判断是否需要禁止管理员注册；`and` 表示三个条件都成立才进入，`not` 表示取反。
        resolved_role = "user"  # 把不允许的管理员注册降级为普通用户；如果配置不允许管理员注册，就把最终角色改回 user。
    user = User(  # 创建用户模型对象；`User(...)` 只是创建内存对象，还没有真正写入数据库。
        username=username,  # 设置用户名字段；把函数参数 username 存到 User.username。
        password_hash=hash_password(password),  # 设置密码哈希字段；`hash_password(password)` 调用上面的函数，把明文密码转成安全哈希后保存。
        role=resolved_role,  # 设置角色字段；把计算出的最终角色存到 User.role。
        display_name=display_name or username,  # 设置展示名字段；`a or b` 表示 a 有值就用 a，a 为空字符串时用 b。
        default_city=default_city or "上海",  # 设置默认城市字段；同样用 `or` 做兜底，默认城市为空时用“上海”。
    )  # 用户对象构造结束。
    session.add(user)  # 把用户对象加入待保存列表；`session.add(对象)` 只是放进数据库会话，还没有真正写入磁盘。
    session.commit()  # 提交事务并写入数据库；`session.commit()` 才真正保存用户，并生成自增 id。
    session.refresh(user)  # 刷新用户对象的新字段；`session.refresh(对象)` 从数据库重新读取这条记录，把新生成的 id 等字段同步回 Python 对象。
    return user  # 返回已持久化的用户对象。


def authenticate_user(session: Session, username: str, password: str) -> User | None:  # 定义“登录校验”的函数；`User | None` 表示返回值可能是 User，也可能是 None。
    """登录校验：先按用户名找用户，再验证密码。"""

    user = session.exec(select(User).where(User.username == username)).first()  # 按用户名查找用户；这一串构建“按用户名查 User 表”的 SQL，执行后取第一条。
    if user is None:  # 判断用户不存在；`is None` 表示没有查到用户。
        return None  # 用 None 表示认证失败，API 层会转成 401。
    if not verify_password(password, user.password_hash):  # 判断密码是否错误；`verify_password(...)` 返回 True/False，`not` 把 False 变 True，所以密码不对时进入这里。
        return None  # 密码错误同样返回 None，避免泄露具体失败原因。
    return user  # 用户存在且密码正确，返回用户对象。


def resolve_user_from_token(session: Session, token: str) -> User:  # 定义“通过 token 找用户”的函数；它把前端传来的 token 转回数据库里的 User 对象。
    """把 Bearer Token 转换成数据库中的 User 对象。"""

    try:  # 尝试解析 token；`try` 表示“先尝试执行”，如果里面代码报了指定异常，就跳到 except 处理。
        payload = decode_access_token(token)  # 得到 token 里的信息字典；`decode_access_token(token)` 会验证并解析 JWT，成功返回 payload。
    except JWTError as exc:  # 捕获 JWT 解析失败；`except JWTError as exc` 捕获 JWT 相关错误，并把错误对象命名为 exc。
        raise ValueError("无效令牌") from exc  # 把底层 JWT 错误转成业务错误；`raise ... from exc` 会保留原始错误链路。
    user_id = payload.get("sub")  # 从 token 信息里取用户 ID；`dict.get("key")` 没有这个 key 时返回 None，不会像 `payload["sub"]` 那样报错。
    if user_id is None:  # 判断 token 是否缺少用户 ID；如果没有 sub 字段，就不知道这个 token 对应哪个用户。
        raise ValueError("令牌缺少用户标识")  # 主动抛出 token 缺字段错误；API 层会把它转成未登录/无效 token。
    user = session.get(User, int(user_id))  # 按主键查询用户；`int(user_id)` 把字符串 ID 转成整数，`session.get(模型类, 主键)` 按主键快速查询一条记录。
    if user is None:  # 判断数据库里是否找不到用户；`session.get(...)` 找不到记录时返回 None，可能用户已被删除。
        raise ValueError("用户不存在")  # token 合法但用户不存在，也视为认证失败。
    return user  # 返回当前登录用户对象，后续接口可以继续做权限判断。
