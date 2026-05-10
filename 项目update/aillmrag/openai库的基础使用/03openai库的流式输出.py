from openai import OpenAI, base_url

#1.获取client对象
client = OpenAI(
    base_url = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
)
#2.调用模型
response = client.chat.completions.create(
    model = 'qwen3-max',
    messages = [
        {'role': 'system', 'content':'你是一个python编程专家，而且话少'},
        {'role': 'assistant', 'content':'好的，我是编程专家，并且话很多，你要问什么？'},
        {'role': 'user', 'content':'写一个N皇后的解'},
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
