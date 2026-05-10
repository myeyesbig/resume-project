from langchain_core.output_parsers import StrOutputParser
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.prompts import ChatPromptTemplate

prompt_template = ChatPromptTemplate.from_template('我的邻居姓{lastname}，他刚生了一个{gender}，给他起个名字，要求回答简短')

model = ChatTongyi(model = 'qwen3-max')

parser = StrOutputParser()

chain = prompt_template | model | parser | model

res =  chain.invoke({'lastname':'卢', 'gender':'男孩儿'}).content

for chunk in res:
    print(chunk, end = '', flush = True)

