# 飞书文档智能体 — feishu_doc_agent

> 仓库：[GDY-ai/feishu_doc_agent](https://github.com/GDY-ai/feishu_doc_agent)
> 一个 ~500 行的 Python 单文件脚本：自动用飞书开放平台 API 创建在线文档、写入富文本内容（标题 / 段落 / 列表 / 代码块 / 引用 …）、设置权限并生成分享链接。

适合作为「AI Agent → 飞书文档」的输出端：让 Agent 跑完任务后，把结构化结果直接落到一份格式干净、可分享的飞书在线文档里。

## 能力

| 富文本 Block | 函数 |
|---|---|
| 标题（H1–H9） | `heading(text, level)` |
| 段落（含加粗 / 斜体 / 链接） | `paragraph(text, ...)` |
| 富文本段落（多行内样式混排） | `rich_paragraph(elements)` |
| 无序列表 | `bullet(items)` |
| 有序列表 | `ordered(items)` |
| 代码块（Go / Python / Java / JS / PlainText 等） | `code_block(code, language)` |

文档生命周期 API：

- 获取 `tenant_access_token`（带过期缓存）
- 创建空文档
- 批量插入 blocks
- 设置权限（公开链接 / 组织内可读可写 / 指定人员）
- 输出最终分享 URL

## 前置条件

1. 在 [飞书开放平台](https://open.feishu.cn) 创建**企业自建应用**
2. 获取 **App ID** 与 **App Secret**
3. 给应用开通以下权限：
   - `docx:document` —— 创建 / 编辑文档
   - `drive:drive` —— 云空间文件操作
   - `drive:drive:permission` —— 文件权限管理

## 安装

```bash
pip install requests python-dotenv
```

## 配置

在脚本同目录下放一个 `.env`：

```ini
FEISHU_APP_ID=cli_xxxxxxxxxxxx
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

脚本启动时通过 `python-dotenv` 自动加载。

## 用法示例

```python
from feishu_doc_agent import (
    create_document, insert_blocks, share_document,
    heading, paragraph, bullet, code_block,
)

doc_id = create_document(title="今日 AI 周报")

insert_blocks(doc_id, [
    heading("一、本周亮点", level=1),
    paragraph("Qwen2.5-1.5B v19_v5_lora 上线，红队评分 84.6。", bold=True),
    heading("二、关键指标", level=2),
    *bullet([
        "LLM-Judge 20.7 / 30",
        "AI 泄露率 7%",
        "用户盲评胜率 35%",
    ]),
    heading("三、复现脚本", level=2),
    code_block("python scripts/eval.py --model v19_v5_lora", language="Python"),
])

url = share_document(doc_id, scope="anyone_can_view")
print(url)
```

## 项目结构

```
.
└── feishu_doc_agent.py           # 单文件脚本，包含全部 API 调用 + Block 构建辅助函数
```

## 设计要点

- **零依赖框架**：只用 `requests` 直接调飞书 OpenAPI，方便嵌入任何 Agent / cron / serverless 环境。
- **Token 缓存**：`tenant_access_token` 有 2 小时有效期，脚本内部带过期判断，避免每次调用都重新签发。
- **Block 构建器**：把飞书 docx OpenAPI 的 JSON 结构封装成简单函数（`heading / paragraph / bullet / ordered / code_block / rich_paragraph`），写文档像写 Markdown 一样直观。

## 用作 Agent 工具

可以把这套函数包成 OpenAI Function Calling 的工具，让 LLM 自主决定文档结构后调用：

```python
tools = [{
  "type": "function",
  "function": {
    "name": "create_feishu_doc",
    "description": "创建一份飞书在线文档，写入富文本内容并返回分享链接",
    "parameters": {
      "type": "object",
      "properties": {
        "title": {"type": "string"},
        "blocks": {"type": "array", "items": {"type": "object"}}
      },
      "required": ["title", "blocks"]
    }
  }
}]
```

## License

仅供个人 / 内部使用，未额外声明开源协议。
