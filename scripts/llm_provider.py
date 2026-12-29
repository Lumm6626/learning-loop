# -*- coding: utf-8 -*-
"""
LLM Provider 统一配置
======================================
把所有 LLM 调用统一指向 pi agent 正在使用的 opencode-go 网关。

优先级：
  1. 环境变量 OPENCODE_GO_API_KEY
  2. pi agent 的 auth.json（~/.pi/agent/auth.json）
  3. 各项目自己的配置文件

opencode-go 网关要求两个专属头：
  x-opencode-session  —— 会话 ID（用于路由/计费归属）
  x-opencode-client   —— 客户端标识
"""

import os
import json
import uuid
from pathlib import Path
from typing import Optional, Dict

# ===== opencode-go 网关常量 =====
PROVIDER = "opencode-go"
BASE_URL = "https://opencode.ai/zen/go/v1"

# 文本模型（2026-10-27：deepseek-v4-flash 已 410 下线，改用 deepseek-v4.1-flash）
MODEL_TEXT = "deepseek-v4.1-flash"
# 视觉模型（读红框内题目 OCR；deepseek-v4-flash-vision-exp 已下线。
# 慢速高精度备选：OPENCODE_GO_VISION_MODEL=qwen3.8-max）
MODEL_VISION = "deepseek-v4.1-flash"

# pi agent 的认证文件
PI_AUTH_PATH = Path.home() / ".pi" / "agent" / "auth.json"

# 进程内稳定会话 ID（opencode 用于路由）
_SESSION_ID = os.environ.get("PI_SESSION_ID") or str(uuid.uuid4())


def get_api_key() -> str:
    """获取 opencode-go API Key"""
    key = os.environ.get("OPENCODE_GO_API_KEY", "").strip()
    if key:
        return key
    try:
        if PI_AUTH_PATH.exists():
            data = json.loads(PI_AUTH_PATH.read_text(encoding="utf-8"))
            key = (data.get(PROVIDER) or {}).get("key", "")
            if key:
                return key
    except (OSError, json.JSONDecodeError):
        pass
    return ""


def get_headers() -> Dict[str, str]:
    """opencode-go 需要的专属请求头"""
    return {
        "x-opencode-session": _SESSION_ID,
        "x-opencode-client": "pi",
    }


def get_model(vision: bool = False) -> str:
    """按用途选模型：vision=True 用视觉模型"""
    env_model = os.environ.get(
        "OPENCODE_GO_VISION_MODEL" if vision else "OPENCODE_GO_TEXT_MODEL", ""
    ).strip()
    if env_model:
        return env_model
    return MODEL_VISION if vision else MODEL_TEXT


def make_client(vision: bool = False):
    """创建指向 opencode-go 的 OpenAI 兼容客户端"""
    from openai import OpenAI

    key = get_api_key()
    if not key:
        raise RuntimeError(
            "未找到 opencode-go API Key。请设置环境变量 OPENCODE_GO_API_KEY，"
            f"或确认 {PI_AUTH_PATH} 存在且包含 opencode-go 凭证。"
        )
    return OpenAI(
        api_key=key,
        base_url=BASE_URL,
        default_headers=get_headers(),
        timeout=180,
    )


def describe() -> str:
    """返回当前配置摘要（用于启动时打印）"""
    return (
        f"provider={PROVIDER} | text={MODEL_TEXT} | vision={MODEL_VISION} | "
        f"key={'已配置' if get_api_key() else '缺失'} | "
        f"endpoint={BASE_URL}"
    )


if __name__ == "__main__":
    print(describe())
    client = make_client()
    resp = client.chat.completions.create(
        model=get_model(),
        messages=[{"role": "user", "content": "只回复四个字：连接成功"}],
        max_tokens=2000,
        temperature=0,
    )
    print("响应:", repr(resp.choices[0].message.content))
