from langchain_core.prompts import PromptTemplate, FewShotPromptTemplate,ChatPromptTemplate

'''
三者都继承自BasePromptTemplate
'''

template = PromptTemplate.from_template('我的邻居是：{lastname}，最喜欢{hobby}' )
res1 = template.format(lastname = '张大明', hobby = '钓鱼')
print(res1, type(res1))

res2 = template.invoke(input = {'lastname':'周杰伦','hobby':'唱歌'} )
print(res2, type(res2))