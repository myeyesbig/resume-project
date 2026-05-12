"""
这个模块是平台的缓存服务层，负责把会话消息和工具调用轨迹临时放进 Redis。

主要职责包括：
1. 优先连接真实 Redis，方便多进程或重启后共享短期缓存。
2. 如果本地 Redis 不可用，就自动切换到 fakeredis，让开发环境也能正常运行。
3. 把 Python 对象统一序列化成 JSON 字符串再缓存，并在读取时还原。

这里的注释会同时解释：
- Redis / fakeredis 分别承担什么作用。
- TTL、key 命名、JSON 序列化这些缓存常见写法怎么理解。
"""

from __future__ import annotations  # 开启类型标注延迟解析；`__future__` 是 Python 的未来特性模块，`annotations` 让类型标注先按字符串保存。

import json  # 导入 JSON 转换工具；`json.dumps()` 能把 Python 对象转成 JSON 字符串，`json.loads()` 能把 JSON 字符串转回 Python 对象。
import os  # 导入读取环境变量的工具；`os.getenv()` 可以读取系统环境变量，适合把 Redis 地址、缓存时间这类配置放到代码外面。

import fakeredis  # 导入内存版 Redis；`fakeredis.FakeRedis()` 不需要启动真实 Redis 服务，适合本地开发兜底。
import redis  # 导入真实 Redis 客户端；`redis.Redis.from_url()` 可以根据 redis:// 地址创建连接。


# 这个类集中管理缓存读写；`CacheService` 把 Redis/fakeredis 的差异藏起来，其他模块不用关心底层后端。
class CacheService:
    """封装平台的短期缓存读写逻辑。"""

    def __init__(self) -> None:  # 初始化缓存服务对象；`__init__` 是类的构造方法，每次执行 `CacheService()` 时 Python 会自动调用它。
        """读取缓存配置，并创建可用的 Redis 风格客户端。"""

        self.ttl_seconds = int(os.getenv("CACHE_TTL_SECONDS", "900"))  # 读取缓存过期秒数；`os.getenv(key, default)` 读取环境变量，`int(...)` 把字符串秒数转成整数。
        self.backend_name = "fakeredis"  # 记录当前缓存后端名称；`self.xxx` 表示保存到当前对象上，先默认写 fakeredis，真实 Redis 连上后再改名。
        self.client = self._connect()  # 创建并保存缓存客户端；`self._connect()` 调用当前类里的连接方法，返回值保存到 `self.client` 后就能读写缓存。

    def _connect(self):  # 方法名前的 `_` 是约定俗成的“内部方法”标记，表示它主要给类自己调用。
        """优先连接 Redis；连接失败时返回内存版 fakeredis。"""

        redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")  # 读取 Redis 连接地址；`os.getenv("REDIS_URL", 默认地址)` 没有配置时默认连本机 6379 的 0 号库。
        try:  # 尝试连接真实 Redis；`try` 里面如果连接失败抛异常，就跳到下面的 `except`。
            client = redis.Redis.from_url(redis_url, decode_responses=True)  # 根据 URL 创建 Redis 客户端；`Redis.from_url(url, ...)` 用 URL 连接，`decode_responses=True` 表示返回值自动解码成 str。
            client.ping()  # 测试 Redis 服务是否在线；`client.ping()` 会发测试请求，如果服务没开，这里会抛异常。
            self.backend_name = "redis"  # 连接成功后，把当前对象的 backend_name 改成 redis，方便前端知道真实后端。
            return client  # 返回真实 Redis 客户端；`return` 会把它交给调用方，也就是 `self.client = ...` 那一行。
        except Exception:  # Redis 不可用时进入兜底逻辑；`except Exception` 会捕获大多数普通异常，避免程序直接崩掉。
            self.backend_name = "fakeredis"  # Redis 失败时，把后端名设置成 fakeredis。
            return fakeredis.FakeRedis(decode_responses=True)  # 返回内存版 Redis 客户端；`FakeRedis(...)` 创建内存版 Redis，参数同样让返回值是字符串。

    def _load_json(self, key: str):  # 定义读取 JSON 缓存的内部方法；`key: str` 表示调用时要传一个字符串 key。
        """读取一个缓存 key；不存在返回 None，存在则解析 JSON。"""

        payload = self.client.get(key)  # 按 key 读取缓存原始字符串；`self.client.get(key)` 找不到这个 key 时返回 None。
        return None if payload is None else json.loads(payload)  # 返回空值或解析后的对象；`A if 条件 else B` 是三元表达式，`json.loads(payload)` 把 JSON 字符串解析回列表/字典。

    def _save_json(self, key: str, value) -> None:  # 定义保存 JSON 缓存的内部方法；`-> None` 表示这个方法只做保存动作，不需要返回结果。
        """把对象序列化成 JSON，并使用 setex 写入带 TTL 的缓存。"""

        self.client.setex(key, self.ttl_seconds, json.dumps(value, ensure_ascii=False))  # 保存对象并设置过期时间；`setex(key, 秒数, 值)` 写缓存，`json.dumps(..., ensure_ascii=False)` 把对象转 JSON 且保留中文。

    def get_messages(self, conversation_id: str):  # 公开方法：外部传入会话 ID，读取这个会话的消息缓存。
        """读取会话消息列表缓存。"""

        return self._load_json(f"conversation:{conversation_id}:messages")  # 读取这个会话的消息缓存；`f"..."` 会把 `{conversation_id}` 替换成变量值，再调用 `_load_json()` 读取。

    def set_messages(self, conversation_id: str, messages) -> None:  # 外部传入会话 ID 和消息列表，把它们存进缓存。
        """缓存一个会话的消息列表。"""

        self._save_json(f"conversation:{conversation_id}:messages", messages)  # 调用 `_save_json(key, value)`；第一个参数是拼出来的缓存 key，第二个参数是要保存的消息列表。

    def invalidate_conversation(self, conversation_id: str) -> None:  # 定义让会话缓存失效的方法；`invalidate` 常表示“让缓存失效”，这里通过删除 key 实现。
        """当数据库消息变化后，删除旧缓存，避免读到过期内容。"""

        self.client.delete(f"conversation:{conversation_id}:messages")  # 删除这个会话的消息缓存；`delete(key)` 删除指定缓存，下次读取会重新查数据库。

    def set_tool_trace(self, conversation_id: str, tool_events) -> None:  # 保存 Agent 调用了哪些工具、参数和结果，方便前端展示或调试。
        """缓存 Agent 工具调用过程，方便调试或前端展示。"""

        self._save_json(f"conversation:{conversation_id}:tool_trace", tool_events)  # key 里包含 `tool_trace`，和消息缓存 key 区分开；调用 `_save_json()` 自动序列化。

    def get_tool_trace(self, conversation_id: str):  # 读取指定会话最近缓存的工具调用轨迹。
        """读取缓存中的工具调用轨迹。"""

        return self._load_json(f"conversation:{conversation_id}:tool_trace")  # 拼出工具轨迹 key，并通过 `_load_json()` 自动完成读取和 JSON 解析。
