from langchain.agents import create_agent
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.tools import tool

@tool(description='获取体重,返回是整值，单位千克')
def get_weight() -> int:
    return 90

@tool(description='获取身高,返回是整值，单位厘米')
def get_height() -> int:
    return 172

agent = create_agent(
    model = ChatTongyi(model = 'qwen3-max'),
    tools = [get_weight, get_height],
    system_prompt='你是一个严格遵循ReAct框架的智能体，必须按照[思考，行动，观察，再思考]的流程接菌问题，并告知我你的思考过程，工具的调用原因、按思考、行动、观察三个结构告诉我'
)

for chunk in agent.stream({'messages':[{'role':'user', 'content':'我的BMI'}]},
                          stream_mode = 'values'):
    latest_message = chunk['messages'][-1]

    if latest_message.content:
        print(type(latest_message).__name__ ,latest_message.content)

    try:
        if latest_message.content.tool_calls:
            print(f'工具调用：{[tc['name'] for tc in latest_message.content.tool_calls] }')
    except AttributeError as e:
        pass