# Learning Loop · 错题整理自动化

把「手机拍照/截图 → 自动收图 → 识别错题 → 生成错题集 Word → 审核 →（可选）出题 → 批改 → 学情档案」
串成一条本地自动化流水线的工具集。**数据全部留在本机文件夹里**（纯文件、可被 Obsidian 直接打开），
由本地面板 + 手机网页服务操作，AI 识别走可替换的 LLM 接口。

```
手机拍照/截图 ──▶ 02_错题文件/<日期>/截图/ ──▶ AI 识别 ──▶ 错题集.docx / 错题数据.docx+json
                        ▲                          │
                        │                     人工审核（改 JSON / 重建文档 / 标记已审核）
                本地面板 / 手机上传页            │
                                             └▶（可选）出练习题 → 做题 → 批改记录 → 学情档案/重复错题
```

## 特点

- **手机端上传**（扫码即用，拍照 / 相册多选，自动传到电脑）
- **识别统一入口**：`scripts/quick_mistakes.py` —— 红框整页图逐框裁剪识别 / 错题截图整张识别，
  后台自动判断、并发 3 张、边识别边写文档，识别过程静默不弹窗
- **错题集排版**：只印题目 + 配图；选择题/填空题不留空行，计算/应用题留书写空间
- **配图处理**：先让 AI 按原图重绘成 SVG（白底黑线、印刷体，带质检），画不好自动退回「试卷还原」
  （去红笔 / 漂白底 / 提对比 / 二值化 / 长线修复）
- **图文去重**：题干里成段复述表格/配图的内容会自动删除，避免图文重复
- **项目化看板**：按学科 / 日期 / 状态筛选，卡片显示 4 段进度；手机 + PC 自适应，
  6:00–18:00 自动浅色主题、其余深色；审核/完成后仍可继续上传新图片
- **不强制出题**：默认流程只有 上传 → 识别 → 审核；出题、批改、重复错题扫描都是可选命令

## 目录结构（运行时生成）

```
learning-loop/
├── 01_原始素材/<日期>/         # （旧版整页素材，新流程不再读取）
├── 02_错题文件/<日期>/
│   ├── .project.json           # 项目名称 / 学科
│   ├── 截图/                   # 唯一图源：错题截图 或 红框整页图 + _quick_state.json
│   ├── 文档/                   # 生成的错题集.docx / 错题数据.docx+json+md / 插图/
│   └── 审核状态.json           # 人工审核标记
├── 03_练习题/<日期>/           # （可选）练习题 + 答题记录
├── 学习档案/                   # 学习档案.md / 错题统计.json / 重答历史.jsonl / 重复错题报告
├── scripts/                    # 全部脚本
└── 错题整理工具/                # 老版「错题整理工具」代码（红框检测、OCR 等被 scripts/ 复用）
```

> 仓库里**不包含任何真实数据**（错题图片、文档、学情档案等都在本地文件夹里，已用 .gitignore 排除）。

## 安装

```bash
pip install -r requirements.txt
```

- 识别需要 LLM API：默认使用 opencode-go 网关，密钥从环境变量 `OPENCODE_GO_API_KEY` 或
  `~/.pi/agent/auth.json` 读取（见 `scripts/llm_provider.py`，可换模型/网关）
- 导出 Word 需要 [pandoc](https://pandoc.org/)（`scripts/pipeline.py` 里 `_find_pandoc()` 自动找）
- 自动重命名（可选）需要 [Tesseract](https://github.com/tesseract-ocr/tesseract)（`TESSDATA_PREFIX` 指定语言包）
- 窗口/图片处理：Pillow、numpy、opencv-python；面板：Flask

## 快速开始

```bash
# 1) 打开本地面板（自动拉起手机上传服务）
python scripts/dashboard_server.py --port 8765
# 浏览器打开 http://127.0.0.1:8765

# 2) 或只用命令行
python scripts/quick_mistakes.py --import "D:/错题图" --date 2026-12-28   # 导入图片并识别
python scripts/quick_mistakes.py --status                                 # 看状态
python scripts/pipeline.py --date 2026-12-28 --stage identify             # 识别（= quick_mistakes）
python scripts/pipeline.py --date 2026-12-28 --stage identify --from-json 错题数据_xxx.json  # 改完 JSON 重建文档
python scripts/pipeline.py --date 2026-12-28 --stage practice --count 5   # （可选）出题
python scripts/record_grade.py --date 2026-12-28 --marks "1:错,3:错,5:部分"  # 口述批改记录
python scripts/repeat_mistakes.py scan                                    # 重复错题扫描
```

## 脚本速查

| 脚本 | 作用 |
|---|---|
| `quick_mistakes.py` | **唯一识别入口**：红框整页 / 错题截图自动分派 → 并入错题数据 → 重写错题集；后台 worker |
| `pipeline.py` | 识别 / 生成错题集 / 出题 分阶段入口；文档生成（含 Word） |
| `dashboard_server.py` + `dashboard_ui.py` | 本地面板（项目管理 + 4 步向导：上传图片→识别→审核→完成；手机/PC 自适应） |
| `phone_collect.py` | 手机上传服务（扫码打开网页，拍照/相册多选，边传边识别） |
| `paper_restore.py` | 「试卷还原」：去红笔、漂白底、提对比、二值化、长线修复 |
| `diagram_redraw.py` | 配图重绘：AI 看图出 SVG → 渲染 PNG（带质检/缺口修补/表格外框补齐） |
| `figure_text_dedup.py` | 删掉题干里与配图重复的文字 |
| `grading.py` / `record_grade.py` | 批改记录 / 学习档案汇总 |
| `repeat_mistakes.py` | 重复错题扫描 / 专项出题 |
| `auto_rename.py` | （可选）整页扫描件 OCR 重命名：日期_学科_知识点_第N页 |
| `knowledge_notes.py` | （可选）根据试卷页生成知识笔记 |
| `tunnel_mode.py` | （可选）公网隧道，让手机不在同一 WiFi 也能传 |
| `llm_provider.py` | LLM 配置（网关 / 模型 / 密钥读取） |

## 手机上传流程

见 `docs/手机收图_操作流程.md`（含界面截图说明）。

浏览器 `http://127.0.0.1:8765` 面板也可以上传、识别、审核；点右上角可切深浅主题（默认按时间 6:00–18:00 浅色）。
静态交互演示：`demo/mobile_flow_demo.html`（双击打开，纯前端假数据）。

## 开源协议

未附协议文件，使用/修改请自行决定；欢迎提 issue / PR。
