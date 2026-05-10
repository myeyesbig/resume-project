from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser
from langchain_core.prompts import PromptTemplate

str_parser = StrOutputParser()


model = ChatTongyi(model = 'qwen3-max')

#第一个提示词模板
first_prompt = PromptTemplate.from_template('我邻居姓：{lastname}，刚生了一个{gender}，你的回答严格按照json格式，key是name，value是你起的名字')

second_prompt = PromptTemplate.from_template('姓名:{name}，请帮我解析含义')

chain = first_prompt | model | json_parser | second_prompt | model

res = chain.invoke({'lastname':'张','gender':'男孩儿'}).content

print(res, type(res))