#!/usr/bin/env python3
"""
飞书文档智能体 —— 自动创建飞书在线文档、写入富文本内容并分享

使用前请确保:
1. 已在飞书开放平台 (https://open.feishu.cn) 创建企业自建应用
2. 已获取 App ID 和 App Secret
3. 已为应用开通以下权限:
   - docx:document           (创建/编辑文档)
   - drive:drive             (云空间文件操作)
   - drive:drive:permission  (文件权限管理)

依赖: pip install requests python-dotenv
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 自动加载项目目录下的 .env 文件
load_dotenv(Path(__file__).parent / ".env")
import time
import json
import requests
from typing import Optional

# ============================================================================
#  飞书 API 基地址
# ============================================================================
BASE_URL = "https://open.feishu.cn/open-apis"


# ============================================================================
#  富文本 Block 构建辅助函数
# ============================================================================

def heading(text: str, level: int = 1) -> dict:
    """
    构建标题 block

    Args:
        text:  标题文字
        level: 标题级别 (1-9), 对应飞书 heading1 ~ heading9
    """
    level = max(1, min(9, level))
    return {
        "block_type": f"heading{level}",
        "content": {
            "elements": [_text_element(text)]
        },
    }


def paragraph(text: str, bold: bool = False, italic: bool = False,
              link: Optional[str] = None) -> dict:
    """
    构建段落 block

    Args:
        text:   段落文字
        bold:   是否加粗
        italic: 是否斜体
        link:   可选超链接 URL
    """
    return {
        "block_type": "paragraph",
        "content": {
            "elements": [_text_element(text, bold=bold, italic=italic, link=link)]
        },
    }


def rich_paragraph(elements: list[dict]) -> dict:
    """
    构建包含多种行内样式的段落 block

    用法:
        rich_paragraph([
            _text_element("普通文字"),
            _text_element("加粗", bold=True),
            _text_element("链接", link="https://example.com"),
        ])
    """
    return {
        "block_type": "paragraph",
        "content": {
            "elements": elements
        },
    }


def bullet(items: list[str]) -> list[dict]:
    """
    构建无序列表 (返回多个 block)

    Args:
        items: 列表项文字列表
    """
    return [
        {
            "block_type": "bullet",
            "content": {
                "elements": [_text_element(item)]
            },
        }
        for item in items
    ]


def ordered(items: list[str]) -> list[dict]:
    """
    构建有序列表 (返回多个 block)

    Args:
        items: 列表项文字列表
    """
    return [
        {
            "block_type": "ordered",
            "content": {
                "elements": [_text_element(item)]
            },
        }
        for item in items
    ]


def code_block(code: str, language: str = "PlainText") -> dict:
    """
    构建代码块 block

    Args:
        code:     代码内容
        language: 编程语言 (Go, Python, Java, JavaScript, PlainText 等)
    """
    return {
        "block_type": "code",
        "content": {
            "elements": [_text_element(code)],
            "language": language,
        },
    }


def divider() -> dict:
    """构建分割线 block"""
    return {"block_type": "divider"}


def _text_element(text: str, bold: bool = False, italic: bool = False,
                  link: Optional[str] = None) -> dict:
    """构建 text_run 行内元素 (内部使用)"""
    style = {}
    if bold:
        style["bold"] = True
    if italic:
        style["italic"] = True
    if link:
        style["link"] = {"url": link}

    element = {
        "tag": "textRun",
        "textRun": {
            "text": text,
        },
    }
    if style:
        element["textRun"]["style"] = style
    return element


# ============================================================================
#  FeishuClient 核心类
# ============================================================================

class FeishuClient:
    """飞书开放平台 API 客户端"""

    def __init__(self, app_id: Optional[str] = None, app_secret: Optional[str] = None):
        """
        初始化客户端

        优先使用传入的参数, 其次读取环境变量:
          FEISHU_APP_ID / FEISHU_APP_SECRET
        """
        self.app_id = app_id or os.getenv("FEISHU_APP_ID", "")
        self.app_secret = app_secret or os.getenv("FEISHU_APP_SECRET", "")
        if not self.app_id or not self.app_secret:
            raise ValueError(
                "请提供 app_id 和 app_secret，"
                "或设置环境变量 FEISHU_APP_ID / FEISHU_APP_SECRET"
            )

        self._token: str = ""
        self._token_expire: float = 0

    # ------------------------------------------------------------------
    #  认证
    # ------------------------------------------------------------------

    def _get_token(self) -> str:
        """获取 tenant_access_token (自动缓存, 过期前 5 分钟刷新)"""
        if self._token and time.time() < self._token_expire - 300:
            return self._token

        resp = requests.post(
            f"{BASE_URL}/auth/v3/tenant_access_token/internal",
            json={
                "app_id": self.app_id,
                "app_secret": self.app_secret,
            },
        )
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"获取 token 失败: {data}")

        self._token = data["tenant_access_token"]
        self._token_expire = time.time() + data.get("expire", 7200)
        return self._token

    # ------------------------------------------------------------------
    #  统一请求
    # ------------------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs) -> dict:
        """
        发送 API 请求 (自动携带 token, 统一错误处理)

        Args:
            method: HTTP 方法 (GET / POST / PATCH / DELETE)
            path:   API 路径, 如 /docx/v1/documents
        """
        url = f"{BASE_URL}{path}"
        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "Content-Type": "application/json",
        }
        resp = requests.request(method, url, headers=headers, **kwargs)
        data = resp.json()

        code = data.get("code", -1)
        if code != 0:
            raise RuntimeError(
                f"API 请求失败 [{method} {path}]\n"
                f"  code: {code}\n"
                f"  msg:  {data.get('msg', '未知错误')}\n"
                f"  响应: {json.dumps(data, ensure_ascii=False, indent=2)}"
            )
        return data

    # ------------------------------------------------------------------
    #  创建文档
    # ------------------------------------------------------------------

    def create_document(self, title: str = "未命名文档", folder_token: Optional[str] = None) -> dict:
        """
        创建空白飞书文档

        Args:
            title:        文档标题
            folder_token: 目标文件夹 token (可选, 不传则创建在"我的空间"根目录)

        Returns:
            {"document_id": "...", "title": "...", "url": "..."}
        """
        body = {"title": title}
        if folder_token:
            body["folder_token"] = folder_token

        data = self._request("POST", "/docx/v1/documents", json=body)
        doc = data.get("data", {}).get("document", {})
        document_id = doc.get("document_id", "")

        return {
            "document_id": document_id,
            "title": doc.get("title", title),
            "url": f"https://feishu.cn/docx/{document_id}",
        }

    # ------------------------------------------------------------------
    #  获取文档根 block_id
    # ------------------------------------------------------------------

    def _get_root_block_id(self, document_id: str) -> str:
        """获取文档的根 block_id (即 document_id 本身, 飞书的约定)"""
        return document_id

    # ------------------------------------------------------------------
    #  写入内容
    # ------------------------------------------------------------------

    def write_blocks(self, document_id: str, blocks: list[dict],
                     parent_block_id: Optional[str] = None, index: int = -1) -> list[str]:
        """
        向文档写入内容 block

        Args:
            document_id:    文档 ID
            blocks:         block 列表 (由辅助函数生成)
            parent_block_id: 父 block ID, 默认为文档根节点
            index:          插入位置, -1 表示追加到末尾

        Returns:
            新创建的 block_id 列表
        """
        if not blocks:
            return []

        parent_id = parent_block_id or self._get_root_block_id(document_id)

        # 将辅助函数生成的 block 转换为飞书 API 格式
        children = []
        for block in blocks:
            # 列表辅助函数 (bullet / ordered) 返回 list, 这里做展平
            if isinstance(block, list):
                for b in block:
                    children.append(self._to_api_block(b))
            else:
                children.append(self._to_api_block(block))

        body = {"children": children}
        if index >= 0:
            body["index"] = index

        data = self._request(
            "POST",
            f"/docx/v1/documents/{document_id}/blocks/{parent_id}/children",
            json=body,
        )

        created = data.get("data", {}).get("children", [])
        return [b.get("block_id", "") for b in created]

    @staticmethod
    def _to_api_block(block: dict) -> dict:
        """将辅助函数生成的简化 block 转为飞书 API 要求的格式"""
        block_type = block.get("block_type", "paragraph")

        # 分割线特殊处理
        if block_type == "divider":
            return {"block_type": 22, "divider": {}}

        # block_type 字符串 → 飞书枚举编号映射
        type_map = {
            "paragraph": 2,
            "heading1": 3, "heading2": 4, "heading3": 5,
            "heading4": 6, "heading5": 7, "heading6": 8,
            "heading7": 9, "heading8": 10, "heading9": 11,
            "bullet": 12,
            "ordered": 13,
            "code": 14,
        }
        type_num = type_map.get(block_type, 2)

        # 构建 API block
        api_block = {"block_type": type_num}

        content = block.get("content", {})
        elements = content.get("elements", [])

        # 根据 block 类型选择对应的 key
        type_key_map = {
            2: "text",
            3: "heading1", 4: "heading2", 5: "heading3",
            6: "heading4", 7: "heading5", 8: "heading6",
            9: "heading7", 10: "heading8", 11: "heading9",
            12: "bullet", 13: "ordered",
            14: "code",
        }
        key = type_key_map.get(type_num, "text")

        block_body = {"elements": [FeishuClient._to_api_element(e) for e in elements]}

        # 代码块: language 放在 style 里
        if block_type == "code" and "language" in content:
            lang_map = {
                "PlainText": 1, "Python": 49, "Go": 18, "Java": 26,
                "JavaScript": 27, "TypeScript": 67, "C": 6, "CPP": 7,
                "Rust": 53, "Shell": 56, "SQL": 59, "JSON": 28,
                "HTML": 21, "CSS": 9, "Markdown": 37, "Ruby": 52,
                "PHP": 47, "Swift": 61, "Kotlin": 32,
            }
            block_body["style"] = {
                "language": lang_map.get(content["language"], 1)
            }

        api_block[key] = block_body
        return api_block

    @staticmethod
    def _to_api_element(element: dict) -> dict:
        """将 textRun 元素转为飞书 API 格式"""
        if element.get("tag") != "textRun":
            return element

        text_run = element.get("textRun", {})
        api_elem = {
            "text_run": {
                "content": text_run.get("text", ""),
            },
        }

        style = text_run.get("style", {})
        if style:
            text_style = {}
            if style.get("bold"):
                text_style["bold"] = True
            if style.get("italic"):
                text_style["italic"] = True
            if "link" in style:
                text_style["link"] = style["link"]
            if text_style:
                api_elem["text_run"]["text_element_style"] = text_style

        return api_elem

    # ------------------------------------------------------------------
    #  分享文档
    # ------------------------------------------------------------------

    def share_document(self, document_id: str, members: list[dict]) -> list[dict]:
        """
        分享文档给指定用户

        Args:
            document_id: 文档 ID
            members:     分享对象列表, 每项格式:
                {
                    "type": "email" | "openid" | "userid",
                    "id":   "用户标识",
                    "perm": "view" | "edit" | "full_access"  (默认 view)
                }

        Returns:
            每个成员的分享结果列表
        """
        # 飞书权限 API 使用的 token 类型和值
        # 新版文档的 type 为 docx, token 即 document_id
        results = []

        for member in members:
            member_type_map = {
                "email": "email",
                "openid": "openid",
                "userid": "userid",
            }
            m_type = member_type_map.get(member.get("type", ""), "email")
            perm = member.get("perm", "view")

            body = {
                "member_type": m_type,
                "member_id": member["id"],
                "perm": perm,
            }

            try:
                data = self._request(
                    "POST",
                    f"/drive/v1/permissions/{document_id}/members"
                    f"?type=docx&need_notification=true",
                    json=body,
                )
                results.append({
                    "member": member["id"],
                    "status": "success",
                    "detail": data.get("data", {}),
                })
            except RuntimeError as e:
                results.append({
                    "member": member["id"],
                    "status": "failed",
                    "error": str(e),
                })

        return results

    # ------------------------------------------------------------------
    #  一键创建 + 填充 + 分享
    # ------------------------------------------------------------------

    def create_and_fill(
        self,
        title: str,
        content: list,
        share_to: Optional[list[dict]] = None,
        folder_token: Optional[str] = None,
    ) -> str:
        """
        一键完成: 创建文档 → 写入内容 → 分享

        Args:
            title:        文档标题
            content:      内容 block 列表 (由辅助函数生成)
            share_to:     分享对象列表 (可选)
            folder_token: 目标文件夹 token (可选)

        Returns:
            文档 URL
        """
        # 1. 创建文档
        print(f"📄 正在创建文档: {title}")
        doc = self.create_document(title=title, folder_token=folder_token)
        document_id = doc["document_id"]
        doc_url = doc["url"]
        print(f"   ✅ 文档已创建: {doc_url}")

        # 2. 写入内容
        if content:
            print(f"📝 正在写入内容 ({len(content)} 个内容块)...")
            # 展平列表 (bullet/ordered 返回 list)
            flat_blocks = []
            for block in content:
                if isinstance(block, list):
                    flat_blocks.extend(block)
                else:
                    flat_blocks.append(block)

            self.write_blocks(document_id, flat_blocks)
            print(f"   ✅ 内容写入完成")

        # 3. 分享
        if share_to:
            print(f"🔗 正在分享文档给 {len(share_to)} 位用户...")
            results = self.share_document(document_id, share_to)
            for r in results:
                status = "✅" if r["status"] == "success" else "❌"
                print(f"   {status} {r['member']}: {r['status']}")

        print(f"\n🎉 全部完成! 文档地址: {doc_url}")
        return doc_url


# ============================================================================
#  示例入口
# ============================================================================

def main():
    """示例: 创建一份周报文档并分享"""

    # ---- 配置 (请替换为你自己的值, 或设置环境变量) ----
    APP_ID = os.getenv("FEISHU_APP_ID", "your_app_id_here")
    APP_SECRET = os.getenv("FEISHU_APP_SECRET", "your_app_secret_here")

    client = FeishuClient(app_id=APP_ID, app_secret=APP_SECRET)

    # ---- 构建文档内容 ----
    content = [
        heading("本周工作总结", level=1),

        heading("项目进展", level=2),
        paragraph("本周完成了用户模块的重构工作，整体性能提升约 30%。"),
        bullet([
            "完成用户认证流程重构，支持 OAuth 2.0",
            "优化核心数据库查询，P99 延迟从 200ms 降至 50ms",
            "修复 3 个线上 bug，涉及支付和订单模块",
        ]),

        divider(),

        heading("技术亮点", level=2),
        paragraph("本次重构引入了新的缓存策略:"),
        code_block(
            'CACHE_CONFIG = {\n'
            '    "strategy": "write-through",\n'
            '    "ttl": 3600,\n'
            '    "max_size": "256MB",\n'
            '}',
            language="Python",
        ),

        divider(),

        heading("下周计划", level=1),
        ordered([
            "启动支付模块 v2 开发",
            "完成 API 文档更新",
            "组织技术分享会",
        ]),

        heading("需要的支持", level=2),
        paragraph("需要产品团队确认支付模块的需求细节。", bold=True),
    ]

    # ---- 创建文档 ----
    doc_url = client.create_and_fill(
        title="周报 - 2026年第14周",
        content=content,
        # 如需分享, 取消注释并填写邮箱:
        # share_to=[
        #     {"type": "email", "id": "colleague@company.com", "perm": "full_access"},
        #     {"type": "email", "id": "boss@company.com", "perm": "view"},
        # ],
    )

    print(f"\n文档地址: {doc_url}")


if __name__ == "__main__":
    main()
