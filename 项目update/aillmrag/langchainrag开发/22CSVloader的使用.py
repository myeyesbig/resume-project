from langchain_community.document_loaders import CSVLoader

loder = CSVLoader(
    file_path='./data/stu.csv',
    csv_args= {'delimiter':'|',#指定分隔符
               'quotechar' : '"', #指定带有分隔符文本的引号包围是单引号还是双引号
               'fieldnames':['a','b','c','d']
               },
    encoding = 'utf-8'
)

#批量加载 .load() -> [document, document, .....]
documents= loder.lazy_load()

print(documents)

#懒加载 .lazy_load() ->迭代器[Document]
for document in loder.lazy_load():
    print(document)
