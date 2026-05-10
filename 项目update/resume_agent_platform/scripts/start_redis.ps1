$container = docker ps -a --filter "name=^resume-agent-redis$" --format "{{.ID}}"
if ($container) {
    docker start resume-agent-redis
} else {
    docker run -d --name resume-agent-redis -p 6379:6379 redis:7-alpine
}
