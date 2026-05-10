from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableLambda

str_parser = StrOutputParser()

# 函数的入参：AIMessage 返回值：字典
myfun = RunnableLambda(lambda ai_msg: {'name': ai_msg.content})

model = ChatTongyi(model = 'qwen3-max')

#第一个提示词模板
first_prompt = PromptTemplate.from_template('我邻居姓：{lastname}，刚生了一个{gender}，仅告知我姓名')

second_prompt = PromptTemplate.from_template('姓名:{name}，请帮我解析含义')

chain = first_prompt | model | myfun | second_prompt | model

res = chain.invoke({'lastname':'张','gender':'男孩儿'}).content

print(res, type(res))