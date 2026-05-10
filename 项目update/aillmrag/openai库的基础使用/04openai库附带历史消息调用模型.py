from openai import OpenAI

#1.获取client对象
client = OpenAI(
    base_url = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
)
#2.调用模型
response = client.chat.completions.create(
    model = 'qwen3-max',
    messages = [
        {'role': 'system', 'content':'你是ai助理，而且话少'},
        {'role': 'assistant', 'content':'好的，我是ai助理，并且话少多，你要问什么？'},
        {'role': 'user', 'content': '小明有两条宠物狗'},
        {'role': 'assistant', 'content':'好的.'},
        {'role': 'user', 'content': '小红有三条宠物狗'},
        {'role': 'assistant', 'content':'好的。'},
        {'role': 'user', 'content': '总共有几条宠物呢'},
    ],
    stream = True
)
#3.处理结果
for chunk in response:
    print(
        chunk.choices[0].delta.content,
        end = ' ',#每段之间以空格分隔
        flush = True #立刻刷新缓冲区
    )