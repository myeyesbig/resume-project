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

from __future__ import annotations  # 开启类型标注延迟解析；`__future__` 是 Python 的未来特性模块，`annotations` 让类型标注先按字符串保存。详细：这是 Python 的未来特性开关；开启后类型标注会延迟解析，能更方便地写 `list[dict] | None` 这类现代类型。

import json  # 导入 JSON 转换工具；`json.dumps()` 能把 Python 对象转成 JSON 字符串，`json.loads()` 能把 JSON 字符串转回 Python 对象。详细：`import` 会加载 Python 模块，后面的代码才能使用 `json` 提供的函数、类或常量。
import os  # 导入读取环境变量的工具；`os.getenv()` 可以读取系统环境变量，适合把 Redis 地址、缓存时间这类配置放到代码外面。详细：`import` 会加载 Python 模块，后面的代码才能使用 `os` 提供的函数、类或常量。

import fakeredis  # 导入内存版 Redis；`fakeredis.FakeRedis()` 不需要启动真实 Redis 服务，适合本地开发兜底。详细：`import` 会加载 Python 模块，后面的代码才能使用 `fakeredis` 提供的函数、类或常量。
import redis  # 导入真实 Redis 客户端；`redis.Redis.from_url()` 可以根据 redis:// 地址创建连接。详细：`import` 会加载 Python 模块，后面的代码才能使用 `redis` 提供的函数、类或常量。


# 这个类集中管理缓存读写；`CacheService` 把 Redis/fakeredis 的差异藏起来，其他模块不用关心底层后端。
class CacheService:
    """封装平台的短期缓存读写逻辑。"""

    def __init__(self) -> None:  # 初始化缓存服务对象；`__init__` 是类的构造方法，每次执行 `CacheService()` 时 Python 会自动调用它。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        初始化缓存服务对象。

        后端应用创建全局 cache_service 时，
        会执行这个构造方法准备可用的缓存客户端。

        这个方法主要做几件事：
        1. 从环境变量读取缓存过期时间。
        2. 先把后端名称默认设置为 fakeredis。
        3. 调用 _connect() 尝试连接真实 Redis。
        4. 保存最终可用的 Redis 风格客户端到 self.client。
        """

        self.ttl_seconds = int(os.getenv("CACHE_TTL_SECONDS", "900"))  # 读取缓存过期秒数；`os.getenv(key, default)` 读取环境变量，`int(...)` 把字符串秒数转成整数。详细：`os.getenv(变量名, 默认值)` 会读取环境变量；如果系统没配置，就使用代码里的默认值。
        self.backend_name = "fakeredis"  # 记录当前缓存后端名称；`self.xxx` 表示保存到当前对象上，先默认写 fakeredis，真实 Redis 连上后再改名。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        self.client = self._connect()  # 创建并保存缓存客户端；`self._connect()` 调用当前类里的连接方法，返回值保存到 `self.client` 后就能读写缓存。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。

    def _connect(self):  # 方法名前的 `_` 是约定俗成的“内部方法”标记，表示它主要给类自己调用。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        创建一个可用的 Redis 风格缓存客户端。

        CacheService 初始化时会调用这个内部方法，
        其他业务代码不需要关心底层是真 Redis 还是 fakeredis。

        这个方法主要做几件事：
        1. 从 REDIS_URL 环境变量读取真实 Redis 地址。
        2. 尝试创建 redis.Redis 客户端并 ping 一次。
        3. 如果连接成功，把 backend_name 标记为 redis。
        4. 如果连接失败，返回内存版 fakeredis 作为本地开发兜底。
        """

        redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")  # 读取 Redis 连接地址；`os.getenv("REDIS_URL", 默认地址)` 没有配置时默认连本机 6379 的 0 号库。详细：`os.getenv(变量名, 默认值)` 会读取环境变量；如果系统没配置，就使用代码里的默认值。
        try:  # 尝试连接真实 Redis；`try` 里面如果连接失败抛异常，就跳到下面的 `except`。详细：`try` 表示先尝试执行下面缩进的代码；如果发生指定异常，程序不会直接崩溃，而是跳到对应的 `except` 处理。
            client = redis.Redis.from_url(redis_url, decode_responses=True)  # 根据 URL 创建 Redis 客户端；`Redis.from_url(url, ...)` 用 URL 连接，`decode_responses=True` 表示返回值自动解码成 str。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            client.ping()  # 测试 Redis 服务是否在线；`client.ping()` 会发测试请求，如果服务没开，这里会抛异常。详细：这行是当前流程中的一步，缩进决定它属于哪个函数、条件分支或循环；行尾注释用于解释它在业务里的作用。
            self.backend_name = "redis"  # 连接成功后，把当前对象的 backend_name 改成 redis，方便前端知道真实后端。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            return client  # 返回真实 Redis 客户端；`return` 会把它交给调用方，也就是 `self.client = ...` 那一行。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
        except Exception:  # Redis 不可用时进入兜底逻辑；`except Exception` 会捕获大多数普通异常，避免程序直接崩掉。详细：`except` 用来捕获 `try` 里发生的指定异常；`as exc` 会把异常对象保存到变量里，方便后面读取错误信息或保留异常链。
            self.backend_name = "fakeredis"  # Redis 失败时，把后端名设置成 fakeredis。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
            return fakeredis.FakeRedis(decode_responses=True)  # 返回内存版 Redis 客户端；`FakeRedis(...)` 创建内存版 Redis，参数同样让返回值是字符串。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def _load_json(self, key: str):  # 定义读取 JSON 缓存的内部方法；`key: str` 表示调用时要传一个字符串 key。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        从缓存读取一个 JSON 值。

        get_messages() 和 get_tool_trace() 会调用这个内部方法，
        用统一方式把缓存字符串还原成 Python 对象。

        这个方法主要做几件事：
        1. 根据 key 调用 Redis get 读取原始字符串。
        2. 如果 key 不存在，返回 None 表示缓存未命中。
        3. 如果 key 存在，使用 json.loads() 解析字符串。
        4. 返回解析后的列表或字典。
        """

        payload = self.client.get(key)  # 按 key 读取缓存原始字符串；`self.client.get(key)` 找不到这个 key 时返回 None。详细：等号左边是变量名，右边是计算、函数返回或对象创建出来的值；执行后这个变量可以在后续代码里继续使用。
        return None if payload is None else json.loads(payload)  # 返回空值或解析后的对象；`A if 条件 else B` 是三元表达式，`json.loads(payload)` 把 JSON 字符串解析回列表/字典。详细：`return` 会结束函数并返回结果；这里用了三元表达式，条件成立返回前半段，否则返回后半段。

    def _save_json(self, key: str, value) -> None:  # 定义保存 JSON 缓存的内部方法；`-> None` 表示这个方法只做保存动作，不需要返回结果。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        把一个 Python 对象保存成带过期时间的 JSON 缓存。

        set_messages() 和 set_tool_trace() 会调用这个内部方法，
        统一完成序列化和 TTL 设置。

        这个方法主要做几件事：
        1. 接收缓存 key 和要保存的 value。
        2. 用 json.dumps() 把 value 转成 JSON 字符串。
        3. 使用 setex 写入 Redis，并设置 ttl_seconds 过期时间。
        4. 不返回数据，只负责保存缓存。
        """

        self.client.setex(key, self.ttl_seconds, json.dumps(value, ensure_ascii=False))  # 保存对象并设置过期时间；`setex(key, 秒数, 值)` 写缓存，`json.dumps(..., ensure_ascii=False)` 把对象转 JSON 且保留中文。详细：`json.dumps(...)` 会把 Python 字典或列表转成 JSON 字符串；`ensure_ascii=False` 可以保留中文不被转义。

    def get_messages(self, conversation_id: str):  # 公开方法：外部传入会话 ID，读取这个会话的消息缓存。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        读取某个会话的消息列表缓存。

        后端加载历史消息时会先调用这个方法，
        如果缓存命中就可以避免再次查询数据库。

        这个方法主要做几件事：
        1. 根据 conversation_id 拼出消息缓存 key。
        2. 调用 _load_json() 读取并解析缓存内容。
        3. 缓存存在时返回消息列表。
        4. 缓存不存在时返回 None。
        """

        return self._load_json(f"conversation:{conversation_id}:messages")  # 读取这个会话的消息缓存；`f"..."` 会把 `{conversation_id}` 替换成变量值，再调用 `_load_json()` 读取。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。

    def set_messages(self, conversation_id: str, messages) -> None:  # 外部传入会话 ID 和消息列表，把它们存进缓存。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        保存某个会话的消息列表缓存。

        当后端从数据库成功读取历史消息后，
        会调用这个方法把结果缓存起来，方便下一次快速返回。

        这个方法主要做几件事：
        1. 根据 conversation_id 拼出消息缓存 key。
        2. 接收已经序列化好的 messages 列表。
        3. 调用 _save_json() 写入 Redis 或 fakeredis。
        4. 使用统一 TTL，让缓存自动过期。
        """

        self._save_json(f"conversation:{conversation_id}:messages", messages)  # 调用 `_save_json(key, value)`；第一个参数是拼出来的缓存 key，第二个参数是要保存的消息列表。详细：前面的 `f` 表示 f-string，字符串里的 `{变量}` 会被替换成变量当前值，常用于拼 URL、ID 或提示文本。

    def invalidate_conversation(self, conversation_id: str) -> None:  # 定义让会话缓存失效的方法；`invalidate` 常表示“让缓存失效”，这里通过删除 key 实现。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        删除某个会话的旧消息缓存。

        当用户或助手追加新消息后，
        后端会调用这个方法让旧缓存失效。

        这个方法主要做几件事：
        1. 根据 conversation_id 拼出消息缓存 key。
        2. 调用 Redis delete 删除这份缓存。
        3. 让下一次读取消息时重新查数据库。
        4. 避免前端看到过期的聊天记录。
        """

        self.client.delete(f"conversation:{conversation_id}:messages")  # 删除这个会话的消息缓存；`delete(key)` 删除指定缓存，下次读取会重新查数据库。详细：前面的 `f` 表示 f-string，字符串里的 `{变量}` 会被替换成变量当前值，常用于拼 URL、ID 或提示文本。

    def set_tool_trace(self, conversation_id: str, tool_events) -> None:  # 保存 Agent 调用了哪些工具、参数和结果，方便前端展示或调试。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        缓存某个会话最近一次 Agent 工具调用轨迹。

        AgentRuntime 完成本轮回答后，
        会调用这个方法保存 tool_events，方便调试或前端展示。

        这个方法主要做几件事：
        1. 根据 conversation_id 拼出工具轨迹缓存 key。
        2. 接收工具名、参数、观察结果和时间组成的列表。
        3. 调用 _save_json() 写入带 TTL 的缓存。
        4. 不影响数据库里的正式消息记录。
        """

        self._save_json(f"conversation:{conversation_id}:tool_trace", tool_events)  # key 里包含 `tool_trace`，和消息缓存 key 区分开；调用 `_save_json()` 自动序列化。详细：前面的 `f` 表示 f-string，字符串里的 `{变量}` 会被替换成变量当前值，常用于拼 URL、ID 或提示文本。

    def get_tool_trace(self, conversation_id: str):  # 读取指定会话最近缓存的工具调用轨迹。详细：`def` 用来定义函数，括号里是参数，`->` 后面是返回值类型提示，冒号后面的缩进代码才是函数体。
        """
        读取某个会话缓存中的工具调用轨迹。

        如果后续页面或调试接口需要查看最近一次工具过程，
        可以通过这个方法从缓存里拿到 tool_events。

        这个方法主要做几件事：
        1. 根据 conversation_id 拼出工具轨迹缓存 key。
        2. 调用 _load_json() 读取缓存内容。
        3. 命中时返回工具事件列表。
        4. 未命中时返回 None。
        """

        return self._load_json(f"conversation:{conversation_id}:tool_trace")  # 拼出工具轨迹 key，并通过 `_load_json()` 自动完成读取和 JSON 解析。详细：`return` 会立刻结束当前函数，并把后面的值交给调用这个函数的代码。
