"""End-to-end live verification against the downloaded Chengyan Release binary & models."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

ROOT_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_REPO / 'src'))

from PIL import Image, ImageDraw, ImageFont

from linetutor import core, service
from linetutor.library import Library
from linetutor.ocr import ocr_image
from linetutor.paths import ROOT, DATA
from linetutor.sessions import SessionStore
from linetutor.settings import DEFAULTS, load_settings, save_settings
from linetutor.transport import Ollama

MODEL = 'qwen3.5:4b'
EMBED_MODEL = 'qwen3-embedding:0.6b'


def _gh_escape(msg):
    return str(msg).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def _emit(level, title, msg):
    print(f'::{level} title={title}::{_gh_escape(msg)}', flush=True)


def _render_math_png(text='Solve for x: 7x - 13 = 36'):
    img = Image.new('RGB', (640, 140), 'white')
    draw = ImageDraw.Draw(img)
    font = None
    for fp in (
        'C:/Windows/Fonts/arial.ttf',
        '/System/Library/Fonts/Supplemental/Arial.ttf',
        '/System/Library/Fonts/Helvetica.ttc',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ):
        if Path(fp).is_file():
            try:
                font = ImageFont.truetype(fp, 34)
                break
            except Exception:
                pass
    if font is None:
        try:
            font = ImageFont.load_default(size=34)
        except TypeError:
            font = ImageFont.load_default()
    draw.text((24, 44), text, fill='black', font=font)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--platform', required=True, choices=('macos', 'windows'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    results = {
        'platform': args.platform,
        'root': str(ROOT),
        'data': str(DATA),
        'model': MODEL,
        'embed_model': EMBED_MODEL,
        'passed': False,
        'checks': {},
    }

    try:
        # 1. Verify one-click setup output + live Ollama + models
        prog_file = DATA / 'download-progress.json'
        if not prog_file.is_file():
            raise RuntimeError(f'Missing download-progress.json at {prog_file}')
        progress = json.loads(prog_file.read_text(encoding='utf-8'))
        if progress.get('status') != 'all_ready':
            raise RuntimeError(f'Expected download status all_ready, got: {progress}')

        service.ensure_service()
        ver = service.available()
        if not ver:
            raise RuntimeError('Ollama service failed to answer /api/version')
        tags = service._installed_tags() or []
        if MODEL not in tags or EMBED_MODEL not in tags:
            raise RuntimeError(f'Missing expected models in /api/tags: {tags}')

        results['checks']['setup'] = {
            'ok': True,
            'ollama_version': ver.get('version', ''),
            'tags': tags,
        }
        _emit('notice', f'{args.platform} setup OK', f"Ollama {ver.get('version', '')}; models={tags}")

        # Persist settings so GUI launch uses the downloaded 4B model
        cfg = {**load_settings(), 'model': MODEL, 'embed_model': EMBED_MODEL, 'think_mode': True, 'agentic_rag': True, 'web_search': False}
        save_settings(cfg)

        lib = Library(DATA / 'library.sqlite3')
        ol = Ollama(cfg)

        # 2. Q1: Local KB import + real embedding + strict cited RAG answer
        t0 = time.perf_counter()
        with tempfile.TemporaryDirectory() as tmpdir:
            note = Path(tmpdir) / 'CS999_星海系统讲义.txt'
            note.write_text(
                '《星海协议工程讲义》\n'
                '星海协议第 7 版（Xinghai-v7）的默认心跳端口固定为 47291，'
                '数据包校验算法代号为 LUMEN-84，超时重传上限为 6 次。\n',
                encoding='utf-8',
            )
            imp_info = lib.import_file(note, 'CS999', ol)
        if imp_info.get('warning'):
            raise RuntimeError(f"KB import warning (embedding failure?): {imp_info['warning']}")

        tutor_kb = core.Tutor({**cfg, 'course': 'CS999', 'strict_sources': True, 'web_search': False}, lib)
        q1 = '根据本地课程资料，星海协议第 7 版的默认心跳端口和校验算法代号分别是什么？'
        res1 = tutor_kb.answer(q1, None, lambda _: None, lambda _: None, mode='chat')
        dt1 = round(time.perf_counter() - t0, 2)
        ans1 = res1.get('answer', '')
        q1_ok = ('47291' in ans1) and ('LUMEN-84' in ans1.upper()) and (len(res1.get('references', [])) >= 1)
        results['checks']['q1_kb_rag'] = {
            'ok': q1_ok,
            'seconds': dt1,
            'answer': ans1,
            'references': [r.get('source') or r.get('title') or r.get('name', '') for r in res1.get('references', [])],
            'confidence': res1.get('confidence', ''),
        }
        _emit('notice', f'{args.platform} Q1 (KB RAG, {dt1}s)', f"ok={q1_ok} | refs={results['checks']['q1_kb_rag']['references']} | ans={ans1[:220]}")
        if not q1_ok:
            raise RuntimeError(f'Q1 KB RAG failed validation: {ans1}')

        # 3. Q2: Stateful Python tool call (run_python) calculation
        t1 = time.perf_counter()
        tutor_gen = core.Tutor({**cfg, 'course': '全部课程', 'strict_sources': False, 'web_search': False}, lib)
        q2 = '请务必调用 run_python 工具精确计算并直接给出结果：1) 矩阵 [[4, 7], [2, 6]] 的行列式是多少？ 2) 十进制数 6539 转为大写十六进制是多少？'
        traces2 = []
        res2 = tutor_gen.answer(q2, None, lambda _: None, lambda _: None, mode='chat', on_trace=traces2.append)
        dt2 = round(time.perf_counter() - t1, 2)
        ans2 = res2.get('answer', '')
        tools2 = [t.get('tool', '') for t in res2.get('traces', traces2)]
        q2_ok = ('10' in ans2) and ('198B' in ans2.upper())
        results['checks']['q2_python_tool'] = {
            'ok': q2_ok,
            'seconds': dt2,
            'tools': tools2,
            'answer': ans2,
        }
        _emit('notice', f'{args.platform} Q2 (Python Tool, {dt2}s)', f"ok={q2_ok} | tools={tools2} | ans={ans2[:220]}")
        if not q2_ok:
            raise RuntimeError(f'Q2 Python tool calculation failed validation: tools={tools2}, ans={ans2}')

        # 4. Q3: Real PNG OCR + Multimodal Equation Solving
        t2 = time.perf_counter()
        png_bytes = _render_math_png('Solve for x: 7x - 13 = 36')
        ocr_text = ocr_image(png_bytes)
        if '36' not in ocr_text:
            raise RuntimeError(f'OCR failed to read generated equation image: {ocr_text!r}')
        q3 = '请看图片里的数学方程，直接给出 x 的精确数值及简短验证。'
        res3 = tutor_gen.answer(q3, png_bytes, lambda _: None, lambda _: None, mode='chat')
        dt3 = round(time.perf_counter() - t2, 2)
        ans3 = res3.get('answer', '')
        q3_ok = bool(re.search(r'(?<!\d)7(?!\d)', ans3))
        results['checks']['q3_image_ocr_math'] = {
            'ok': q3_ok,
            'seconds': dt3,
            'ocr_text': ocr_text,
            'answer': ans3,
        }
        _emit('notice', f'{args.platform} Q3 (OCR + Vision Math, {dt3}s)', f"ok={q3_ok} | ocr={ocr_text!r} | ans={ans3[:220]}")
        if not q3_ok:
            raise RuntimeError(f'Q3 OCR+Math failed validation: ocr={ocr_text!r}, ans={ans3}')

        # 5. Persist real Q&A session so launched frozen GUI displays genuine answers
        store = SessionStore(DATA / 'sessions.sqlite3')
        sess = store.create_session('E2E 模拟题实测', mode='chat', course='全部课程')
        sess['records'] = [
            {'question': q1, 'image': None, 'result': res1},
            {'question': q2, 'image': None, 'result': res2},
            {'question': q3, 'image': png_bytes, 'result': res3},
        ]
        store.save_session_turns(sess)

        results['passed'] = True
    except Exception as exc:
        results['error'] = str(exc)
        _emit('error', f'{args.platform} E2E Verification Failed', str(exc))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')

    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_path:
        q1r = results['checks']['q1_kb_rag']
        q2r = results['checks']['q2_python_tool']
        q3r = results['checks']['q3_image_ocr_math']
        md = (
            f"\n### {args.platform.upper()} 端到端实测结果 (`{MODEL}`)\n"
            f"- **Ollama**: `{results['checks']['setup']['ollama_version']}` · 已安装模型: `{results['checks']['setup']['tags']}`\n\n"
            f"| 模拟题 | 结果 | 耗时 | 关键输出 |\n|---|---|---|---|\n"
            f"| Q1 本地知识库 RAG (`CS999`) | {'✅' if q1r['ok'] else '❌'} | {q1r['seconds']}s | 引用 `{q1r['references']}` · {q1r['answer'][:100].replace(chr(10), ' ')} |\n"
            f"| Q2 Python 沙箱计算 (`run_python`) | {'✅' if q2r['ok'] else '❌'} | {q2r['seconds']}s | 工具 `{q2r['tools']}` · {q2r['answer'][:100].replace(chr(10), ' ')} |\n"
            f"| Q3 图片 OCR + 方程求解 | {'✅' if q3r['ok'] else '❌'} | {q3r['seconds']}s | OCR `{q3r['ocr_text'].strip()}` · {q3r['answer'][:100].replace(chr(10), ' ')} |\n"
        )
        with open(summary_path, 'a', encoding='utf-8') as f:
            f.write(md)

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
