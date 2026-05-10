from langchain_core.prompts import FewShotPromptTemplate, PromptTemplate
from langchain_community.llms.tongyi import Tongyi

example_template = PromptTemplate.from_template('单词:{word}, 反义词:{antonym}')

example_data = [
    {'word':'大', 'antonym':'小'},
    {'word':'高', 'antonym':'低'}
]

few_shot_template = FewShotPromptTemplate(
    example_prompt = example_template,
    examples = example_data,
    prefix = '告诉我单词的反义词，我将给你以下示例',
    suffix = '根据我跟你的示例，告诉我{input_word}的反义词是',
    input_variables = ['input_word']
)



prompt_text = few_shot_template.invoke(input = {'input_word':'左'}).to_string()
print(prompt_text)
model = Tongyi(model = 'qwen-max')
print(model.invoke(input = prompt_text))