from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.messages import SystemMessage, AIMessage, HumanMessage

model = ChatTongyi(model = 'qwen3-max')
#用元组来 (角色, 内容)
messages = [
    ('system', '你是一个边塞诗人'),
    ('human', '给我列出一首唐诗'),
    ('ai', '锄禾日当午，汗滴禾下土，谁知盘中餐，粒粒皆辛苦'),
    ('human','按照你上一个回答的格式，再列出一首唐诗')
]

res = model.stream(input = messages)

for chunk in res:
    print(chunk.content, end = '', flush = True)
