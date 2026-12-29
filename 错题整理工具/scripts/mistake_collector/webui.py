# -*- coding: utf-8 -*-
"""NiceGUI Web UI - 错题整理工具"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from nicegui import ui

from scripts.mistake_collector.config import Config
from scripts.mistake_collector.core import Pipeline

TEMP_DIR = tempfile.mkdtemp(prefix="mistake_webui_")
cfg = Config()
UPLOAD_DIR = os.path.join(TEMP_DIR, "orig")
os.makedirs(UPLOAD_DIR, exist_ok=True)

uploaded_files = []
last_docx = None

print(f"[启动] {TEMP_DIR}")


@ui.page('/')
def page():
    global uploaded_files, last_docx

    ui.query('.nicegui-content').classes('max-w-[640px] mx-auto p-4')
    ui.query('body').classes('m-0')

    ui.label('错题整理工具').classes('text-2xl font-bold')
    ui.label('上传华为还原的空白卷（在照片上圈出错题），AI 自动提取').classes('text-sm text-gray-500 mb-4')

    # ---- 上传 ----
    with ui.card().classes('w-full mb-4'):
        ui.label('上传还原卷（有红色标记的）').classes('font-bold mb-1')
        file_info = ui.label('请选择文件').classes('text-sm text-gray-400')

        def on_upload(e):
            global uploaded_files
            f = e.file
            dst = os.path.join(UPLOAD_DIR, f.name)
            data = f._data if hasattr(f, '_data') else (f.content.read() if hasattr(f.content, 'read') else f.content)
            with open(dst, 'wb') as out:
                out.write(data)
            uploaded_files.append(dst)
            names = '\n'.join(f'  {i+1}. {os.path.basename(p)}' for i, p in enumerate(uploaded_files))
            file_info.set_text(f'已上传 {len(uploaded_files)} 个:\n{names}')

        ui.upload(
            label='点击选择文件上传（可多选 JPG/PNG/PDF）',
            on_upload=on_upload,
            multiple=True,
            auto_upload=True,
        ).classes('w-full').props('color=blue')

    # ---- 操作 ----
    with ui.card().classes('w-full mb-4'):
        with ui.row().classes('w-full items-center gap-2'):
            ui.select(['通义千问', 'DeepSeek'], value='通义千问').classes('flex-1')
            start_btn = ui.button('开始整理').classes('bg-blue-600 text-white px-6 py-2')

        progress_bar = ui.linear_progress(value=0).classes('w-full h-3 mt-2')
        status_label = ui.label('').classes('text-sm text-gray-500 mt-1')

    # ---- 结果 ----
    result_card = ui.card().classes('w-full').set_visibility(False)
    with result_card:
        result_title = ui.label('').classes('text-lg font-bold')
        preview_area = ui.textarea('预览').classes('w-full').props('rows=8 readonly')
        download_btn = ui.button('下载 Word', icon='download')
        download_btn.classes('bg-green-600 text-white w-full py-4 text-lg font-bold')
        download_btn.set_visibility(False)

    # ---- 处理 ----
    def start():
        global last_docx
        last_docx = None

        if not uploaded_files:
            ui.notify('请先上传文件', type='warning')
            return

        import threading

        start_btn.disable()
        result_card.set_visibility(False)
        download_btn.set_visibility(False)
        progress_bar.set_value(0.05)
        status_label.set_text('正在整理... 5%')

        def run_in_thread():
            global last_docx
            try:
                progress_bar.set_value(0.15)
                status_label.set_text('正在连接 AI... 15%')

                pipeline = Pipeline(cfg)
                progress_bar.set_value(0.35)
                status_label.set_text('AI 识别标记区域中... 35%')

                result = pipeline.run(UPLOAD_DIR, None, mark_mode=True)

                if result['success']:
                    progress_bar.set_value(0.85)
                    status_label.set_text('生成 Word 文档... 85%')

                    docx_path = result['outputs'].get('docx', '')
                    last_docx = docx_path

                    preview = ''
                    if docx_path and os.path.exists(docx_path):
                        from docx import Document
                        doc = Document(docx_path)
                        lines = []
                        for p in doc.paragraphs[:15]:
                            t = p.text.strip()
                            if t:
                                lines.append(t)
                        preview = '\n'.join(lines)

                    progress_bar.set_value(1.0)
                    status_label.set_text('完成')

                    result_title.set_text(f'处理完成，共 {result["total_questions"]} 道题')
                    preview_area.set_value(preview)
                    result_card.set_visibility(True)
                    download_btn.set_visibility(True)
                else:
                    ui.notify(result['message'], type='error')
                    status_label.set_text('失败')

            except Exception as e:
                import traceback
                traceback.print_exc()
                ui.notify(f'失败: {e}', type='error')
                status_label.set_text('失败')

            finally:
                start_btn.enable()

        threading.Thread(target=run_in_thread, daemon=True).start()

    def do_download():
        if last_docx and os.path.exists(last_docx):
            ui.download(last_docx)

    start_btn.on('click', start)
    download_btn.on('click', do_download)

    ui.label('').classes('h-8')


def main():
    for port in range(7860, 7870):
        try:
            ui.run(title='错题整理', host='127.0.0.1', port=port, show=True, reload=False)
            break
        except OSError:
            continue


if __name__ == '__main__':
    main()
