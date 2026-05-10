from conda.base.context import context
from langchain_core.output_parsers import StrOutputParser
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_core.prompts import ChatPromptTemplate
from langchain_community.embeddings import DashScopeEmbeddings

from 自己敲.临时对话记忆 import conversation_chain

model = ChatTongyi(model = 'qwen3-max')

vector_store = InMemoryVectorStore(
    embedding=DashScopeEmbeddings(model = 'text-embedding-v4')
)

vector_store.add_texts(['减肥就是要少吃多练','在减脂期间吃东西很重要，清淡少油控制卡路里摄入并运动起来','跑步是很好的运动噢'])
input_text = '怎么减肥'

prompt = ChatPromptTemplate.from_messages(
    [
        ('system','你要根据已提供的内容来回答用户的问题，已提供的内容：{context}'),
        ('user''用户提问：{input}')
    ]
)

result = vector_store.similarity_search(input_text,2)
reference_text = '['
for doc in result:
    reference_text += doc.page_content
reference_text += ']'

def prompt_print(prompt):
    print(prompt.to_string())
    print('='*20)
    return prompt

chain = prompt | prompt_print | model | StrOutputParser()

res =  chain.invoke({'input':input_text, 'context':reference_text})
print(res)



