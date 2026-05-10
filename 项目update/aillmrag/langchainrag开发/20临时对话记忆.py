from mailbox import Message

from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate, ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_core.chat_history import InMemoryChatMessageHistory

model = ChatTongyi(model='qwen3-max')
prompt = ChatPromptTemplate.from_messages(
    [
        ('system','你需要根据会话历史回答用户问题。对话历史：“'),
        MessagesPlaceholder('chat_history'), 
        ('human', '请回答如下问题：{input}')
    ]
)
str_parser = StrOutputParser()

def print_prompt(full_prompt):
    print('='*20, full_prompt.to_string(), '='*20)
    return full_prompt

base_chain = prompt | print_prompt | model | str_parser

store = {} #key就是session_ID value就是InMemoryChatMessageHistory类对象
#实现通过会话ID获取InMemoryChatMessageHistory类对象
def get_history(session_id):
    if session_id  not in store:
        store[session_id] = InMemoryChatMessageHistory()
    return store[session_id]

#创建一个新的链，对原有链增强功能：自动附加历史消息
conversation_chain = RunnableWithMessageHistory(
    base_chain, #被增强的原有链
    get_history, #通过会话ID获取InMemoryChatMessageHistory类的对象
    input_messages_key = 'input', #用户输入在模板中的占位符
    history_messages_key = 'chat_history' #用户的历史消息占位符
)

if __name__ == '__main__':
    #固定格式，添加langChain的配置，为当前程序配置所属的session_id
    session_config = {
        'configurable':{
            'session_id' : 'luboru'
        }
    }
    res = conversation_chain.invoke({'input':'小明有两个猫'}, session_config)
    print('第一次执行：', res)

    res = conversation_chain.invoke({'input': '小刚有一只狗'}, session_config)
    print('第二次执行：', res)

    res = conversation_chain.invoke({'input': '总共有几个宠物'}, session_config)
    print('第三次执行：', res)