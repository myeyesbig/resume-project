from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.output_parsers import StrOutputParser

model = ChatTongyi(model = 'qwen3-max')

str_parser = StrOutputParser()

prompt = ChatPromptTemplate.from_messages(
    [
        ('system','你将会根据历史上下文回答问题，提供的上下文为：'),
        MessagesPlaceholder('chat_history'),
        ('human','请回答以下问题:{input}')
    ]
)

base_chain = prompt | model | str_parser

store = {}

def get_history(session_id):
    if session_id not in store:
        store[session_id] = InMemoryChatMessageHistory()
    return store[session_id]

conversation_chain = RunnableWithMessageHistory(
    base_chain,
    get_history,
    input_messages_key = 'input',
    history_messages_key = 'chat_history'
)

if __name__ == '__main__':
    session_config = {
        'configurable':{
            'session_id':'lbr'
        }
    }

    res1 = conversation_chain.invoke({'input':'小明有三只狗'}, session_config)
    print(res1)

    res2 = conversation_chain.invoke({'input': '小刚有三只狗'}, session_config)
    print(res2)

    res3 = conversation_chain.invoke({'input': '一共有几只猫'}, session_config)
    print(res3)