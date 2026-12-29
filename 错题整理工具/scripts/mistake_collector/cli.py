# -*- coding: utf-8 -*-
"""命令行界面"""

import sys
import os
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from scripts.mistake_collector.config import Config
from scripts.mistake_collector.core import Pipeline


def main():
    parser = argparse.ArgumentParser(
        description="错题自动整理工具 - Mistake Collector",
    )
    parser.add_argument("--original", "-o",
                        help="原卷文件或目录 (有批改痕迹)")
    parser.add_argument("--clean", "-c",
                        help="还原卷文件或目录 (可选，提高精度)")
    parser.add_argument("--output", "-O", default="./错题集",
                        help="输出目录 (默认: ./错题集)")
    parser.add_argument("--provider", "-p",
                        choices=["opencode-go", "qwen", "deepseek", "openai", "anthropic"],
                        help="AI 服务商（默认 opencode-go）")
    parser.add_argument("--check-config", action="store_true",
                        help="检查配置状态")

    args = parser.parse_args()

    cfg = Config()
    if args.provider:
        cfg.ai_provider = args.provider
    if args.output:
        cfg.output_dir = args.output

    # 检查配置
    if args.check_config:
        print("=" * 50)
        print("配置状态检查")
        print("=" * 50)
        print(f"  AI 提供商: {cfg.ai_provider}")
        print(f"  模型: {cfg.get_model()}")
        print(f"  输出目录: {cfg.output_dir}")
        api_key = cfg.get_api_key()
        key_display = api_key[:8] + "..." + api_key[-4:] if len(api_key) > 12 else "(空)"
        print(f"  API Key: {key_display}")
        issues = cfg.check()
        if issues:
            print(f"\n  [!] 存在以下问题:")
            for issue in issues:
                print(f"      - {issue}")
        else:
            print(f"\n  [OK] 配置正常")
        return

    # 校验必要参数
    if not args.original:
        parser.print_help()
        print("\n[ERR] 请指定 --original 参数")
        sys.exit(1)

    # 运行流水线
    pipeline = Pipeline(cfg)
    result = pipeline.run(args.original, args.clean)

    print("\n" + "=" * 50)
    if result["success"]:
        print(f"  [OK] {result['message']}")
        outputs = result["outputs"]
        for key in ["markdown", "docx", "json"]:
            path_val = outputs.get(key, "")
            if path_val and os.path.exists(path_val):
                print(f"       {key.upper()}: {path_val}")
    else:
        print(f"  [ERR] {result['message']}")
    print("=" * 50)


if __name__ == "__main__":
    main()
