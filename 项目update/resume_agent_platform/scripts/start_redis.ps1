# 这个脚本用于启动本地 Redis 容器，方便后端 CacheService 连接真实 Redis。

$container = docker ps -a --filter "name=^resume-agent-redis$" --format "{{.ID}}"  # 查找是否已经存在名为 resume-agent-redis 的容器；`docker ps -a` 列出所有容器，`--filter` 按名字过滤，`--format "{{.ID}}"` 只输出容器 ID。
if ($container) {  # 判断容器是否已存在；PowerShell 里变量有内容时条件为 True。
    docker start resume-agent-redis  # 启动已有 Redis 容器；`docker start 容器名` 会把已停止的容器重新启动。
} else {  # 容器不存在时进入这里；`else` 表示 if 条件不成立时执行。
    docker run -d --name resume-agent-redis -p 6379:6379 redis:7-alpine  # 创建并后台运行 Redis 容器；`-d` 后台运行，`--name` 指定名字，`-p 6379:6379` 映射端口，`redis:7-alpine` 是镜像名。
}  # if/else 结束；脚本到这里 Redis 应该已经在本地 6379 端口可用。
