from langchain_core.output_parsers import StrOutputParser
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.prompts import PromptTemplate

model = ChatTongyi(model='qwen3-max')
prompt = PromptTemplate.from_template('我邻居姓：{lastname}，刚生了一个{gender}，请起名无需告知其它信息,要简洁')

parser = StrOutputParser()
chain = prompt | model | parser| model | parser
res = chain.invoke({'lastname':'卢','gender':'男孩儿'})
print(res)