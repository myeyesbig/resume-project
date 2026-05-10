# 可折叠逐行注释示例

这个文件演示一种更适合小白学习代码的注释方式：

- 代码文件里只保留简短注释，避免阅读时被大段文字打断。
- 学习文档里每一行先显示“基础解释”。
- 看不懂时，点击“展开详细解释”再看完整说明。

在 VS Code 里打开这个 Markdown 文件后，按 `Cmd + Shift + V` 打开预览，就可以点击每一行下面的折叠说明。

## 示例：`frontend/app.py` 登录表单片段

来源文件：[frontend/app.py](/Users/luboru/Documents/项目update/项目update/resume_agent_platform/frontend/app.py:172)

### 第 172 行

```python
with st.form("login-form"):
```

基础注释：创建一个登录表单容器，把用户名、密码和登录按钮放在一起提交。

<details>
<summary>展开详细解释</summary>

`st.form(...)` 是 Streamlit 提供的“表单容器”。

普通的 Streamlit 输入框有一个特点：用户改一次输入，页面脚本就可能重新运行一次。表单可以把多个输入控件包起来，等用户点击提交按钮时，再一次性处理整组输入。

这里的 `"login-form"` 是表单的唯一 key。Streamlit 页面里可能有多个表单，比如登录表单和注册表单，key 可以帮助 Streamlit 区分它们，避免状态混乱。

`with st.form(...)` 是 Python 的上下文管理语法。缩进在它下面的代码，都会被放进这个表单里。

</details>

### 第 175 行

```python
username = st.text_input("Username")
```

基础注释：创建用户名输入框，并把用户输入的内容保存到 `username` 变量。

<details>
<summary>展开详细解释</summary>

`st.text_input(...)` 是 Streamlit 的文本输入框组件。

括号里的 `"Username"` 是输入框显示给用户看的标签。用户在页面上输入什么，这个函数就返回什么。

左边的 `username = ...` 表示把返回值保存到变量 `username`。后面点击登录时，会把这个变量发给后端。

如果用户还没输入内容，通常返回空字符串。

</details>

### 第 177 行

```python
password = st.text_input("Password", type="password")
```

基础注释：创建密码输入框，并用密码模式隐藏用户输入。

<details>
<summary>展开详细解释</summary>

这行仍然使用 `st.text_input(...)`，但多了一个参数：`type="password"`。

`type="password"` 的意思是：用户输入内容时，页面不要直接显示明文，而是显示成密码输入效果。

注意，这只是前端显示层面的隐藏，不代表密码已经加密。真正的密码哈希在后端 [services/auth.py](/Users/luboru/Documents/项目update/项目update/resume_agent_platform/services/auth.py:41) 里完成。

</details>

### 第 179 行

```python
submitted = st.form_submit_button("Login")
```

基础注释：创建表单提交按钮，点击后 `submitted` 会变成 `True`。

<details>
<summary>展开详细解释</summary>

`st.form_submit_button(...)` 是表单专用按钮，必须放在 `st.form(...)` 里面。

括号里的 `"Login"` 是按钮上显示的文字。

这个函数返回一个布尔值：

- 没点击按钮时，返回 `False`。
- 当前这次页面运行中点击了按钮，返回 `True`。

所以后面代码会写：

```python
if submitted:
    ...
```

意思是：只有用户真的点击了登录按钮，才向后端发送登录请求。

</details>

## 推荐最终形态

以后可以把项目注释调整成两层：

1. `.py` 文件里保留短注释，只告诉你这一行在做什么。
2. `.md` 学习文档里提供可折叠详细解释，讲 API 用法、参数含义、为什么这么写。

这样读代码不会累，看不懂时又能随时展开详细说明。
