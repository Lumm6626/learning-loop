# -*- coding: utf-8 -*-
"""配置管理 - AI 提供商、API密钥、文件后缀、输出设置

默认走 opencode-go（pi agent 当前使用的网关）。
API Key 优先级：环境变量 OPENCODE_GO_API_KEY > pi 的 auth.json > 本文件配置
"""

import os
import json
from pathlib import Path
from typing import Optional, Dict


# ===== opencode-go 网关常量 =====
OPENCODE_GO_BASE_URL = "https://opencode.ai/zen/go/v1"
OPENCODE_GO_TEXT_MODEL = "deepseek-v4-flash"
OPENCODE_GO_VISION_MODEL = "deepseek-v4-flash-vision-exp"
PI_AUTH_PATH = Path.home() / ".pi" / "agent" / "auth.json"


def _read_pi_opencode_key() -> str:
    """从 pi agent 的 auth.json 读 opencode-go 密钥"""
    try:
        if PI_AUTH_PATH.exists():
            data = json.loads(PI_AUTH_PATH.read_text(encoding="utf-8"))
            return (data.get("opencode-go") or {}).get("key", "") or ""
    except (OSError, json.JSONDecodeError):
        pass
    return ""


class Config:
    """全局配置"""

    def __init__(self):
        # AI 提供商：默认 opencode-go（pi agent 同款网关）
        # 首段避免与旧配置 qwen 冲突，但保留兼容
        self.ai_provider: str = "opencode-go"

        # --- opencode-go ---
        self.opencode_go_api_key: str = (
            os.environ.get("OPENCODE_GO_API_KEY", "").strip()
            or _read_pi_opencode_key()
        )
        self.opencode_go_base_url: str = OPENCODE_GO_BASE_URL
        # 需要读图的场景（错题分析）用视觉模型
        self.opencode_go_model: str = OPENCODE_GO_VISION_MODEL

        # --- 保留旧提供商（兼容） ---
        self.qwen_api_key: str = os.environ.get("QWEN_API_KEY", "").strip()
        self.deepseek_api_key: str = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        self.openai_api_key: str = os.environ.get("OPENAI_API_KEY", "").strip()
        self.anthropic_api_key: str = os.environ.get("ANTHROPIC_API_KEY", "").strip()

        # 模型名称
        self.qwen_model: str = "qwen-vl-plus"
        self.deepseek_model: str = "deepseek-chat"
        self.openai_model: str = "gpt-4o"
        self.anthropic_model: str = "claude-sonnet-4-20250514"

        # API 地址
        self.qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        self.deepseek_base_url: str = "https://api.deepseek.com/v1"
        self.openai_base_url: str = "https://api.openai.com/v1"
        self.anthropic_base_url: str = ""

        # 输出设置
        self.output_format: str = "markdown"   # markdown | docx | both
        self.output_dir: str = "./错题集"

        # 图片处理
        self.max_image_size: int = 1600
        self.jpeg_quality: int = 85

        # 文件匹配后缀
        self.original_suffixes = [
            "_original", "_原卷", "_原图", "_原", "_marked",
            "_answer", "_作答", "_批改",
        ]
        self.clean_suffixes = [
            "_clean", "_还原", "_空白", "_new", "_restored", "_empty",
        ]

        # 从环境变量和配置文件加载
        self._load_from_env()
        self._load_from_file()

    @property
    def _provider_attr_prefix(self) -> str:
        """把 provider 名转成属性前缀（opencode-go -> opencode_go）"""
        return self.ai_provider.replace("-", "_")

    def _load_from_env(self):
        """从环境变量加载 API 密钥"""
        for key in [
            "opencode_go_api_key",
            "qwen_api_key",
            "deepseek_api_key",
            "openai_api_key",
            "anthropic_api_key",
        ]:
            env_val = os.environ.get(key.upper(), "")
            if env_val:
                setattr(self, key, env_val)

    def _load_from_file(self):
        """从配置文件加载（文件会覆盖默认值，但不覆盖已从环境变量/pi 读到的 opencode key）"""
        config_paths = [
            Path.home() / ".mistake_collector.json",
            Path.cwd() / ".mistake_collector.json",
        ]
        for cp in config_paths:
            if cp.exists():
                try:
                    with open(cp, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    # ai_provider 允许被配置文件指定
                    if data.get("ai_provider"):
                        self.ai_provider = data["ai_provider"]
                    for k, v in data.items():
                        if k == "ai_provider":
                            continue
                        if hasattr(self, k) and v:
                            # opencode key 已从 env/pi 读到则不覆盖
                            if k == "opencode_go_api_key" and self.opencode_go_api_key:
                                continue
                            setattr(self, k, v)
                except Exception:
                    pass

    def get_api_key(self) -> str:
        """获取当前AI提供商对应的密钥"""
        key = getattr(self, f"{self._provider_attr_prefix}_api_key", "")
        return key or ""

    def get_model(self) -> str:
        """获取当前AI提供商对应的模型名"""
        return getattr(self, f"{self._provider_attr_prefix}_model", "")

    def get_base_url(self) -> str:
        """获取当前AI提供商对应的 API 地址"""
        return getattr(self, f"{self._provider_attr_prefix}_base_url", "")

    def get_extra_headers(self) -> Dict[str, str]:
        """opencode 网关需要专属请求头"""
        if "opencode" in (self.get_base_url() or ""):
            import uuid
            sid = os.environ.get("PI_SESSION_ID") or str(uuid.uuid4())
            return {"x-opencode-session": sid, "x-opencode-client": "pi"}
        return {}

    def save(self, path: Optional[Path] = None):
        """保存配置到文件"""
        if path is None:
            path = Path.cwd() / ".mistake_collector.json"
        data = {
            "ai_provider": self.ai_provider,
            "opencode_go_api_key": self.opencode_go_api_key or "",
            "qwen_api_key": self.qwen_api_key or "",
            "deepseek_api_key": self.deepseek_api_key or "",
            "openai_api_key": self.openai_api_key or "",
            "anthropic_api_key": self.anthropic_api_key or "",
            "output_format": self.output_format,
            "max_image_size": self.max_image_size,
            "jpeg_quality": self.jpeg_quality,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"[OK] 配置已保存: {path}")

    def check(self) -> list:
        """检查配置状态，返回问题列表"""
        issues = []
        if not self.get_api_key():
            issues.append(
                f"未设置 {self.ai_provider} 的 API Key"
                + ("（可设环境变量 OPENCODE_GO_API_KEY，或确认 pi 的 auth.json）"
                   if self.ai_provider == "opencode-go" else "")
            )
        return issues
