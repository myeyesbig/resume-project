from langchain_community.document_loaders import JSONLoader

loder = JSONLoader(
    file_path='./data/stu_json_lines.json',
    jq_schema='.name',
    #text_content=False, #告知JSONLoder 我抽取的内容不是字符串
    json_lines=True #告诉JSONLoder 这是一个jsonlines文件，每一行都是一个独立的标准JSON
)

document = loder.load()
print(document)