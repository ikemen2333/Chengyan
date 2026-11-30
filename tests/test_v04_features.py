import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

import numpy as np
from PySide6.QtCore import Qt, QEvent, QCoreApplication
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from linetutor import core, library as lib, service
from linetutor.transport import Ollama, _has_repetition_loop
from linetutor.ambient import dominant_rgb, derive_ambient_palette, relative_luminance
from linetutor.markdown_view import render_markdown_html
from linetutor.sessions import SessionStore
from linetutor.settings import DEFAULTS
from linetutor.widgets import SingleLineView, ModernComboBox
from linetutor.app import MainWindow, STYLE

app = QApplication.instance() or QApplication([])
app.setStyleSheet(STYLE)


class AmbientColorTests(unittest.TestCase):
    def test_dominant_rgb_ignores_outliers(self):
        # 20 dark VS Code background pixels + 2 bright text outlier pixels
        samples = [(30, 30, 34)] * 20 + [(240, 240, 240), (0, 200, 255)]
        rgb = dominant_rgb(samples)
        self.assertLess(abs(rgb[0] - 30), 3)
        self.assertLess(abs(rgb[1] - 30), 3)
        self.assertLess(abs(rgb[2] - 34), 3)

    def test_derive_ambient_palette_light_and_dark_contrast(self):
        dark_p = derive_ambient_palette((28, 30, 36))
        self.assertTrue(dark_p['is_dark'])
        text_c = QColor(dark_p['text'])
        surf_c = QColor(dark_p['surface'])
        self.assertGreater(relative_luminance(text_c.red(), text_c.green(), text_c.blue()), 0.65)
        self.assertLess(relative_luminance(surf_c.red(), surf_c.green(), surf_c.blue()), 0.1)

        light_p = derive_ambient_palette((245, 238, 224))
        self.assertFalse(light_p['is_dark'])
        text_l = QColor(light_p['text'])
        surf_l = QColor(light_p['surface'])
        self.assertLess(relative_luminance(text_l.red(), text_l.green(), text_l.blue()), 0.1)
        self.assertGreater(relative_luminance(surf_l.red(), surf_l.green(), surf_l.blue()), 0.75)


class AgenticRAGTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        self.patch = patch.object(lib, 'DATA', self.path)
        self.patch.start()
        self.library = lib.Library(self.path / 'library.sqlite3')

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_agentic_multi_round_tool_calling_and_context_read(self):
        note = self.path / 'ml_notes.txt'
        note.write_text(
            '第一章：梯度下降基础。学习率 eta 决定每一步更新的步长。\n' + ('补充说明。' * 160)
            + '\n第二章：Adam 优化器结合了动量和自适应学习率，默认 beta1=0.9, beta2=0.999。',
            encoding='utf-8',
        )

        class AgenticFakeOllama:
            settings = DEFAULTS

            def __init__(self):
                self.calls = 0

            def models(self):
                return [DEFAULTS['model']]

            def embed(self, texts):
                return np.asarray([[1.0, 0.0, 0.0] for _ in texts], dtype=np.float32)

            def stream(self, messages, on_token, cancel=None, schema=None, tools=None, think=None, on_think=None, **kw):
                self.calls += 1
                self.last_tools = tools
                if self.calls == 1:
                    return '', {
                        'tool_calls': [{'id': 'c1', 'function': {'name': 'search_knowledge', 'arguments': {'query': 'Adam 优化器 beta1'}}}],
                        'thinking': '用户问的是 Adam 默认参数，我先检索本地知识库。',
                    }
                if self.calls == 2:
                    return '', {
                        'tool_calls': [{'id': 'c2', 'function': {'name': 'read_document_context', 'arguments': {'ref_id': 'L1', 'radius': 1}}}],
                        'thinking': '精读一下相邻上下文确认完整细节。',
                    }
                if on_think:
                    on_think('已经确认 beta1=0.9, beta2=0.999。')
                ans = '根据你的笔记，Adam 优化器的默认超参数为 beta1=0.9、beta2=0.999。'
                on_token(ans)
                return ans, {'tool_calls': [], 'thinking': '已经确认 beta1=0.9, beta2=0.999。', 'tokens_per_second': 45}

        fake = AgenticFakeOllama()
        self.library.import_file(note, '机器学习', fake)
        tutor = core.Tutor(DEFAULTS | {'think_mode': True, 'agentic_rag': True}, self.library)
        tutor.ollama = fake

        traces = []
        thinks = []
        result = tutor.answer(
            '我笔记里 Adam 的默认参数是多少？',
            None,
            lambda _: None,
            lambda _: None,
            mode='chat',
            on_think=thinks.append,
            on_trace=traces.append,
        )
        self.assertEqual(fake.calls, 3)
        self.assertIn('beta1=0.9', result['answer'])
        self.assertTrue(result['references'])
        self.assertEqual([t['tool'] for t in traces], ['search_knowledge', 'read_document_context'])
        self.assertIn('beta1=0.9', result['thinking'])

    def test_tool_error_falls_back_cleanly_to_direct_retrieval(self):
        note = self.path / 'doc.txt'
        note.write_text('项目代号为蓝鲸，截止日期是周五。', encoding='utf-8')

        class NoToolOllama:
            settings = DEFAULTS

            def __init__(self):
                self.calls = 0

            def models(self):
                return [DEFAULTS['model']]

            def embed(self, texts):
                return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)

            def stream(self, messages, on_token, cancel=None, schema=None, tools=None, **kw):
                self.calls += 1
                if tools:
                    raise RuntimeError('本地模型请求失败（HTTP 400）：model does not support tools')
                self.fallback_prompt = messages[-1]['content']
                on_token('项目代号是蓝鲸。')
                return '项目代号是蓝鲸。', {'tool_calls': []}

        fake = NoToolOllama()
        self.library.import_file(note, '工作', fake)
        tutor = core.Tutor(DEFAULTS | {'agentic_rag': True}, self.library)
        tutor.ollama = fake
        res = tutor.answer('项目代号是什么', None, lambda _: None, lambda _: None, mode='chat')
        self.assertEqual(fake.calls, 2)
        self.assertIn('蓝鲸', fake.fallback_prompt)
        self.assertIn('蓝鲸', res['answer'])

    def test_local_kb_takes_priority_over_web_search_and_falls_back_on_miss(self):
        note = self.path / 'local_secret.txt'
        note.write_text('公司内部代号为极光计划，负责人是林舟。', encoding='utf-8')

        class WebFirstModel:
            settings = DEFAULTS

            def __init__(self, query_arg):
                self.calls = 0
                self.query_arg = query_arg
                self.tool_outputs = []

            def models(self):
                return [DEFAULTS['model']]

            def embed(self, texts):
                # Distinct orthogonal vector when query is unrelated to local note
                return np.asarray(
                    [[1.0, 0.0] if '极光' in t else [0.0, 1.0] for t in texts],
                    dtype=np.float32,
                )

            def stream(self, messages, on_token, cancel=None, schema=None, tools=None, **kw):
                self.calls += 1
                if self.calls == 1:
                    return '', {'tool_calls': [{'id': 'w1', 'function': {'name': 'search_web', 'arguments': {'query': self.query_arg}}}]}
                self.tool_outputs.append(messages[-1]['content'])
                ans = '已根据检索结果作答。'
                on_token(ans)
                return ans, {'tool_calls': []}

        fake_hit = WebFirstModel('极光计划 负责人')
        self.library.import_file(note, '内部资料', fake_hit)
        tutor_hit = core.Tutor(DEFAULTS | {'agentic_rag': True, 'web_search': True}, self.library)
        tutor_hit.ollama = fake_hit
        with patch.object(core, 'web_search_query', side_effect=AssertionError('Web should NOT be called when local KB hits!')):
            res_hit = tutor_hit.answer('极光计划负责人是谁？', None, lambda _: None, lambda _: None, mode='chat')
        self.assertIn('本地知识库优先命中', fake_hit.tool_outputs[0])
        self.assertEqual(res_hit['references'][0]['kind'], 'local')

        # Now test miss -> automatic web fallback
        fake_miss = WebFirstModel('2026 诺贝尔物理学奖')
        tutor_miss = core.Tutor(DEFAULTS | {'agentic_rag': True, 'web_search': True}, self.library)
        tutor_miss.ollama = fake_miss
        mock_web = ([{'title': '2026 Nobel Prize', 'url': 'https://example.org/nobel', 'snippet': 'Awarded for quantum optics.', 'source': 'Bing'}], '')
        with patch.object(core, 'web_search_query', return_value=mock_web) as web_mock:
            res_miss = tutor_miss.answer('2026 诺贝尔物理学奖得主？', None, lambda _: None, lambda _: None, mode='chat')
        web_mock.assert_called_once()
        self.assertEqual(res_miss['references'][0]['kind'], 'web')
        self.assertEqual([t['tool'] for t in res_miss['traces']], ['search_knowledge', 'search_web'])

    def test_thinking_uses_unlimited_budget_and_honest_truncation(self):
        class ThinkingHungryModel:
            settings = DEFAULTS

            def __init__(self):
                self.calls = 0
                self.last_predict = None

            def models(self):
                return [DEFAULTS['model']]

            def stream(self, messages, on_token, cancel=None, schema=None, tools=None, think=None, on_think=None, **kw):
                self.calls += 1
                self.last_predict = kw.get('num_predict')
                if on_think:
                    on_think('正在推导演算……')
                return '', {
                    'tool_calls': [],
                    'thinking': '正在推导演算……',
                    'truncated': True,
                }

        fake = ThinkingHungryModel()
        tutor = core.Tutor(DEFAULTS | {'think_mode': True}, self.library)
        tutor.ollama = fake
        res = tutor.answer('复杂推理', None, lambda _: None, lambda _: None, mode='chat')
        self.assertEqual(fake.calls, 1)
        self.assertEqual(fake.last_predict, -1)
        self.assertEqual(res['confidence'], 'low')
        self.assertIn('记忆上限', res['answer'])

    def test_safe_run_python_solves_cipher_and_blocks_unsafe_code(self):
        code = (
            "c = 'aaritcanntesac ykwulmyoeeoa mheanapausraft ncstionnchleph'.split()\n"
            "cols = [c[2], c[0], c[3], c[1]]\n"
            "print(''.join(cols[j][i] for i in range(max(map(len, cols))) for j in range(4) if i < len(cols[j])))\n"
        )
        out = core.safe_run_python(code)
        self.assertEqual(out, 'manyhackerswaituntilacompanyannouncesthereloaseafaptch')

        for bad in (
            'import os\nprint(os.listdir("."))',
            'open("secret.txt", "w")',
            '().__class__.__bases__[0].__subclasses__()',
            '__import__("sys")',
        ):
            with self.assertRaises(ValueError):
                core.safe_run_python(bad)

        with self.assertRaises(TimeoutError):
            core.safe_run_python('while True:\n    pass', timeout=0.2)

    def test_library_preindexed_summary_keywords_and_add_note(self):
        class StubEmbed:
            settings = DEFAULTS

            def embed(self, texts):
                return np.asarray([[1.0, 0.0, 0.0] for _ in texts], dtype=np.float32)

        info = self.library.add_note(
            '密码学笔记',
            '列换位密码（Columnar Transposition）按密钥字母顺序重排列。MST6202 测试重点包括开放式创新与知识转化 SECI 模型。',
            '密码学',
            StubEmbed(),
        )
        self.assertTrue(info['keywords'])
        kw_tokens = info['keywords'].split('、')
        self.assertNotIn('试重', kw_tokens)
        self.assertNotIn('点包', kw_tokens)
        self.assertIn('换位', info['summary'])
        docs = self.library.documents('密码学')
        self.assertEqual(len(docs), 1)
        self.assertGreater(docs[0]['char_count'], 20)
        cat = self.library.catalog('密码学')
        self.assertIn('密码', cat[0]['summary'])
        chunks = self.library.document_chunks(docs[0]['id'])
        self.assertEqual(len(chunks), 1)

    def test_answer_language_en_and_zh_injection(self):
        class CaptureModel:
            def __init__(self):
                self.systems = []

            def models(self):
                return [DEFAULTS['model']]

            def stream(self, messages, on_token, cancel=None, **kw):
                self.systems.append(messages[0]['content'])
                on_token('OK')
                return 'OK', {'tool_calls': []}

        for code, expected in (('en', 'English Only'), ('zh', '简体中文')):
            cap = CaptureModel()
            tutor = core.Tutor(DEFAULTS | {'answer_language': code}, self.library)
            tutor.ollama = cap
            tutor.answer('测试语言控制', None, lambda _: None, lambda _: None, mode='chat')
            self.assertIn(expected, cap.systems[0])

    def test_repetition_loop_detector(self):
        repeated = ('Let me reconsider the permutation of columns and recheck the matrix. ' * 5)
        self.assertTrue(_has_repetition_loop(repeated))
        normal = 'Step 1: Divide binary digits into octets. Step 2: Convert each octet to decimal. '
        self.assertFalse(_has_repetition_loop(normal))

    def test_safe_run_python_ipaddress_ipv6(self):
        out = core.safe_run_python(
            "import ipaddress\nprint(str(ipaddress.IPv6Address('2001:00fe:0000:1224:5600:0078:0001:0001')))"
        )
        self.assertEqual(out, '2001:fe:0:1224:5600:78:1:1')

    def test_library_bilingual_metadata_and_page_merge(self):
        class StubEmbed:
            settings = DEFAULTS

            def embed(self, texts):
                return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)

        sample = (
            '© 2021 Example Systems, Inc. All rights reserved.\n'
            'its can may PDF page slide\n'
            + ('Reconnaissance information query ping sweep port scan Nmap Nessus exploitation firewall. ' * 12)
            + ('侦察攻击步骤包括信息查询、ping 扫描、端口扫描、漏洞扫描、漏洞利用。' * 12)
        )
        info = self.library.add_note('bilingual_slide', sample, 'Security101', StubEmbed())
        kw_low = info['keywords'].lower()
        for bad in ('copyright', 'pdf', 'its', 'can'):
            self.assertNotIn(bad, kw_low)
        docs = self.library.documents('Security101')
        merged = self.library.merge_location_text(docs[0]['id'], '全文')
        self.assertIn('information query', merged)
        hits, _ = self.library.search('reconnaissance port scan', StubEmbed(), 'Security101', limit=4)
        self.assertEqual(len(hits), 1)
        self.assertIn('漏洞利用', hits[0]['text'])

    def test_always_on_thinking_default_and_session_search(self):
        self.assertTrue(DEFAULTS['think_mode'])
        main = MainWindow(native=False)
        try:
            main.sessions = [
                {'title': 'Python Async Notes', 'records': [{'question': 'asyncio', 'image': None, 'result': {'answer': 'event loop'}}], 'history': []},
                {'title': 'Firewall Rules', 'records': [{'question': 'stateful', 'image': None, 'result': {'answer': 'connection table'}}], 'history': []},
            ]
            main.show_chat(normal=True)
            app.processEvents()
            main.chat.session_search.setText('Firewall')
            app.processEvents()
            visible_buttons = [
                main.chat.sessions_layout.itemAt(i).widget().text()
                for i in range(main.chat.sessions_layout.count() - 1)
                if main.chat.sessions_layout.itemAt(i).widget()
            ]
            self.assertEqual(len(visible_buttons), 1)
            self.assertIn('Firewall', visible_buttons[0])
        finally:
            main.close()

    def test_universal_cross_page_header_stripping(self):
        chunks = [
            (str(p), f'Acme Security Header | Page {p}\nStateful firewall connection tracking packet rules.\nFooter Note {p}')
            for p in range(1, 7)
        ]
        summary, kw, chars = lib.extract_metadata(chunks, 'demo.pdf')
        self.assertGreater(chars, 0)
        self.assertNotIn('Header', kw)
        self.assertNotIn('Footer', kw)
        self.assertIn('firewall', kw.lower())
        self.assertIn('Stateful firewall', summary)

    def test_safe_run_python_numpy_and_general_harness_tools(self):
        det_out = core.safe_run_python("import numpy as np\nprint(int(round(np.linalg.det([[4, 7], [2, 6]]))))")
        self.assertEqual(det_out, '10')
        with self.assertRaises(ValueError):
            core.safe_run_python("import os\nprint(os.name)")

        class FakeStub:
            settings = DEFAULTS

            def embed(self, texts):
                return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)

        self.library.add_note('demo_note', 'General sample note content for testing.', 'Demo', FakeStub())

        class InspectModel:
            settings = DEFAULTS

            def __init__(self):
                self.tool_names = []
                self.predicts = []
                self.thinks = []

            def embed(self, texts, gpu=False):
                return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)

            def models(self):
                return [DEFAULTS['model']]

            def stream(self, messages, on_token, cancel=None, tools=None, think=None, num_predict=None, **kw):
                self.tool_names = [t['function']['name'] for t in (tools or [])]
                self.thinks.append(think)
                self.predicts.append(num_predict)
                on_token('Done')
                return 'Done', {'tool_calls': []}

        im = InspectModel()
        tutor = core.Tutor(DEFAULTS | {'think_mode': False, 'agentic_rag': True, 'web_search': False}, self.library)
        tutor.ollama = im
        tutor.answer('test', None, lambda _: None, lambda _: None, mode='chat')
        self.assertIn('run_python', im.tool_names)
        self.assertIn('search_knowledge', im.tool_names)
        self.assertNotIn('calculate', im.tool_names)
        self.assertEqual(im.thinks, [True])
        self.assertEqual(im.predicts, [-1])

    def test_final_round_disables_tools_and_supports_8_rounds(self):
        class IterativeModel:
            settings = DEFAULTS

            def __init__(self):
                self.round_tools = []

            def models(self):
                return [DEFAULTS['model']]

            def stream(self, messages, on_token, cancel=None, tools=None, **kw):
                self.round_tools.append(tools)
                idx = len(self.round_tools)
                if idx <= 7:
                    return '', {
                        'tool_calls': [{'id': f'p{idx}', 'function': {'name': 'run_python', 'arguments': {'code': f'print({idx})'}}}]
                    }
                on_token('Final synthesized answer')
                return 'Final synthesized answer', {'tool_calls': []}

        im = IterativeModel()
        tutor = core.Tutor(DEFAULTS | {'think_mode': True, 'agentic_rag': False, 'web_search': False}, self.library)
        tutor.ollama = im
        res = tutor.answer('iterative calc', None, lambda _: None, lambda _: None, mode='chat')
        self.assertEqual(len(im.round_tools), 8)
        self.assertIsNotNone(im.round_tools[6])
        self.assertIsNone(im.round_tools[7])
        self.assertEqual(res['answer'], 'Final synthesized answer')


class SessionAndMarkdownTests(unittest.TestCase):
    def test_sqlite_session_persistence_and_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / 'sessions.sqlite3')
            s = store.create_session('Python 异步笔记')
            s['records'] = [{'question': '什么是 asyncio', 'image': None, 'result': {'answer': 'Python 协程框架', 'history': []}}]
            store.save_session_turns(s)

            loaded = store.load_session(s['id'])
            self.assertEqual(loaded['title'], 'Python 异步笔记')
            self.assertEqual(loaded['records'][0]['result']['answer'], 'Python 协程框架')
            self.assertEqual(len(store.list_sessions('asyncio')), 1)

            store.rename_session(s['id'], '协程速查')
            self.assertEqual(store.load_session(s['id'])['title'], '协程速查')
            store.delete_session(s['id'])
            self.assertIsNone(store.load_session(s['id']))

    def test_markdown_code_highlight_copy_anchor_and_math(self):
        md = '公式 $E = mc^2$ 和代码：\n```python\ndef add(a, b):\n    return a + b\n```'
        html_out, blocks = render_markdown_html(md, 'cloud')
        self.assertEqual(len(blocks), 1)
        self.assertIn('def add(a, b):', blocks[0])
        self.assertIn('codecopy:0', html_out)
        self.assertIn('<sup>2</sup>', html_out)

    def test_safe_calculate_exact_base_conversion_and_sandbox(self):
        self.assertIn('110110000000', core.safe_calculate('bin(3456)'))
        self.assertIn('198B', core.safe_calculate('hex(6539)'))
        self.assertEqual(core.safe_calculate('int("110110000000", 2)'), '3456')
        with self.assertRaises(ValueError):
            core.safe_calculate('__import__("os").system("echo hi")')


class MiniBarUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.windows = []
        self.patches = [
            patch('linetutor.settings.DATA', Path(self.temp.name)),
            patch('linetutor.chat_ui.Library', return_value=MagicMock(courses=lambda: [])),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for w in self.windows:
            if isinstance(w, MainWindow):
                if w.chat:
                    w.chat.hide()
                    w.chat.deleteLater()
                app.removeNativeEventFilter(w.hotkeys)
                w.hotkeys.close()
                w.tray.hide()
            w.hide()
            w.deleteLater()
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def test_two_line_view_and_toggle(self):
        main = MainWindow(native=False)
        self.windows.append(main)
        main.show_compact()
        app.processEvents()
        self.assertEqual(main.answer.visible_lines, 1)
        h1 = main.height()
        main.toggle_compact_lines()
        app.processEvents()
        self.assertEqual(main.answer.visible_lines, 2)
        self.assertGreater(main.height(), h1)

        # Verify vertical resize dynamically increases visible_lines instead of leaving blank space
        main.resize(main.width(), 120)
        app.processEvents()
        self.assertGreaterEqual(main.answer.visible_lines, 3)

        # Verify 2-line painting does not leak line 3
        v2 = SingleLineView(visible_lines=2)
        vref = SingleLineView(visible_lines=2)
        self.windows.extend([v2, vref])
        for v in (v2, vref):
            v.resize(400, 60)
            f = QFont('Arial')
            f.setPixelSize(16)
            v.setFont(f)
            v.show()
        v2.setPlainText('LINE ONE\nLINE TWO\nUNWANTED THREE')
        vref.setPlainText('LINE ONE\nLINE TWO')
        app.processEvents()
        self.assertEqual(v2.grab().toImage(), vref.grab().toImage())

    def test_mini_input_history_and_ambient_recolor(self):
        main = MainWindow(native=False)
        self.windows.append(main)
        main.show_compact()
        main.open_mini_input()
        main.mini_input.remember('第一个问题')
        main.mini_input.remember('第二个问题')
        main.mini_input.setFocus()
        QTest.keyClick(main.mini_input, Qt.Key.Key_Up)
        self.assertEqual(main.mini_input.text(), '第二个问题')
        QTest.keyClick(main.mini_input, Qt.Key.Key_Up)
        self.assertEqual(main.mini_input.text(), '第一个问题')
        main.close_mini_input()
        self.assertEqual(main.stage.currentIndex(), 0)

        # Apply dark ambient palette and verify translucent glass (non-zero alpha, never opaque slab)
        main.ambient = derive_ambient_palette((24, 26, 32))
        main._hovered = False
        main.answer.is_whisper = True
        main._apply_bar_visuals()
        app.processEvents()
        img = main.grab().toImage()
        center = img.pixelColor(main.width() // 2, main.height() // 2)
        self.assertGreater(center.alpha(), 0)
        self.assertLess(center.alpha(), 60)

    def test_ollama_stream_retries_once_on_http_500(self):
        class FakeResp:
            def __init__(self, status_code, lines=()):
                self.status_code = status_code
                self.ok = status_code < 400
                self.text = 'transient error' if status_code >= 400 else ''
                self._lines = lines

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self, chunk_size=1):
                for ln in self._lines:
                    yield ln

        ol = Ollama(DEFAULTS)
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            if len(calls) == 1:
                return FakeResp(500)
            payload = (
                b'{"message": {"content": "OK"}, "done": false}\n'
                b'{"message": {"content": ""}, "done": true, "eval_count": 1, "eval_duration": 100000000}'
            )
            return FakeResp(200, payload.splitlines())

        ol.session.post = fake_post
        with patch('linetutor.transport.time.sleep', return_value=None):
            txt, stats = ol.stream([{'role': 'user', 'content': 'hi'}], lambda _: None, think=False)
        self.assertEqual(len(calls), 2)
        self.assertEqual(txt, 'OK')
        self.assertFalse(stats['loop_stopped'])

    def test_loop_detector_does_not_recheck_frozen_thinking_during_output(self):
        import json as _json

        class FakeResp:
            def __init__(self, lines):
                self.status_code = 200
                self.ok = True
                self.text = ''
                self._lines = lines

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self, chunk_size=1):
                for ln in self._lines:
                    yield ln

        ol = Ollama(DEFAULTS)
        # 10 thinking chunks ending with repetition (would trigger if checked on output!),
        # followed by 25 distinct answer tokens + done.
        events = [
            _json.dumps({'message': {'thinking': 'Let me recheck the same hypothesis over and over again. '}, 'done': False}).encode('utf-8')
            for _ in range(10)
        ] + [
            _json.dumps({'message': {'content': f'tok{i} '}, 'done': False}).encode('utf-8')
            for i in range(25)
        ] + [
            _json.dumps({'message': {'content': ''}, 'done': True, 'eval_count': 25, 'eval_duration': 100000000}).encode('utf-8')
        ]
        ol.session.post = lambda url, **kwargs: FakeResp(events)
        txt, stats = ol.stream([{'role': 'user', 'content': 'hi'}], lambda _: None, think=True)
        self.assertFalse(stats['loop_stopped'])
        self.assertIn('tok24', txt)

    def test_quit_app_stops_service_and_cleans_up(self):
        main = MainWindow(native=False)
        self.windows.append(main)
        main.native = True
        with patch('linetutor.app.stop_service', return_value=True) as stop_mock, \
                patch.object(QApplication, 'quit') as quit_mock:
            main.quit_app()
        stop_mock.assert_called_once()
        quit_mock.assert_called_once()
        self.assertTrue(main.quitting)
        self.assertTrue(main._cleaned_up)
        self.assertFalse(main._ambient_poll.isActive())

    def test_chat_close_quits_by_default_and_respects_close_to_tray(self):
        main = MainWindow(native=False)
        self.windows.append(main)
        main.show_chat(normal=True)
        app.processEvents()

        # Default (close_to_tray=False): closing ChatWindow calls quit_app()
        with patch.object(main, 'quit_app') as quit_mock:
            main.chat.close()
        quit_mock.assert_called_once()

        # When close_to_tray=True: closing ChatWindow hides cleanly without quitting
        main.settings['close_to_tray'] = True
        main.show_chat(normal=True)
        app.processEvents()
        with patch.object(main, 'quit_app') as quit_mock:
            main.chat.close()
        quit_mock.assert_not_called()
        self.assertFalse(main.chat.isVisible())

    def test_stop_service_removes_pid_and_terminates_tree(self):
        pid_file = Path(self.temp.name) / 'service.pid'
        pid_file.write_text('999999', encoding='ascii')
        with patch.object(service, 'DATA', Path(self.temp.name)), \
                patch.object(service, 'available', return_value=None), \
                patch('linetutor.service.subprocess.run') as run_mock, \
                patch('linetutor.service.os.kill') as kill_mock:
            service.stop_service()
        self.assertFalse(pid_file.exists())
        if sys.platform == 'win32':
            self.assertTrue(any('taskkill' in str(c.args[0]) for c in run_mock.call_args_list))
        else:
            kill_mock.assert_called_with(999999, 15)

    def test_modern_combobox_api_and_popup(self):
        combo = ModernComboBox()
        self.windows.append(combo)
        combo.addItem('跟随提问语言', 'auto')
        combo.addItem('纯英文 (English)', 'en')
        combo.addItem('简体中文', 'zh')
        combo.setCurrentIndex(1)
        self.assertEqual(combo.currentData(), 'en')
        seen = []
        combo.currentIndexChanged.connect(seen.append)
        combo.resize(180, 34)
        combo.show()
        combo.showPopup()
        app.processEvents()
        self.assertTrue(combo._popup_open)
        self.assertIsNotNone(combo._popup)
        self.assertTrue(combo._popup.isVisible())
        combo._popup._choose(2)
        app.processEvents()
        self.assertEqual(combo.currentData(), 'zh')
        self.assertEqual(seen, [2])
        self.assertFalse(combo._popup_open)

    def test_stateful_python_session_persists_variables_and_blocks_unsafe(self):
        py = core.PythonSession()
        out1 = py.run('grid_cols = ["A", "E", "F", "K"]\nlen(grid_cols)')
        self.assertEqual(out1, '4')
        out2 = py.run('"".join(grid_cols)')
        self.assertIn('AEFK', out2)
        with self.assertRaises(ValueError):
            py.run('import os\nos.listdir(".")')
        with self.assertRaises(ValueError):
            py.run('open("secret.txt", "w")')

    def test_tool_output_pruning_preserves_prefix_and_recent_tools(self):
        msgs = [
            {'role': 'system', 'content': 'SYS_PROMPT_LOCKED'},
            {'role': 'user', 'content': '<preloaded_local_knowledge>KEEP_ME_VERBATIM</preloaded_local_knowledge>'},
        ]
        for i in range(6):
            msgs.append({'role': 'assistant', 'content': '', 'tool_calls': [{'id': f'c{i}', 'function': {'name': 'run_python', 'arguments': {}}}]})
            msgs.append({'role': 'tool', 'name': 'run_python', 'tool_call_id': f'c{i}', 'content': f'TOOL_{i}_' + ('x' * 350)})
        pruned = core._prune_old_tool_messages(msgs, keep_recent_tools=4, max_chars=240)
        self.assertEqual(pruned[0]['content'], 'SYS_PROMPT_LOCKED')
        self.assertIn('KEEP_ME_VERBATIM', pruned[1]['content'])
        tool_msgs = [m for m in pruned if m.get('role') == 'tool']
        self.assertEqual(len(tool_msgs), 6)
        self.assertTrue(tool_msgs[0]['content'].startswith('[已归档历史工具输出：run_python]'))
        self.assertTrue(tool_msgs[1]['content'].startswith('[已归档历史工具输出：run_python]'))
        for recent_idx in range(2, 6):
            self.assertEqual(tool_msgs[recent_idx]['content'], f'TOOL_{recent_idx}_' + ('x' * 350))

    def test_openai_gateway_serializes_tool_calls_and_omits_negative_max_tokens(self):
        import json as _json

        captured = {}

        class FakeResp:
            status_code = 200
            ok = True
            text = ''

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self, chunk_size=1):
                yield ('data: ' + _json.dumps({'choices': [{'delta': {'reasoning_content': 'step1 ', 'content': '结论：答案正确'}}]}, ensure_ascii=False)).encode('utf-8')
                yield ('data: ' + _json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})).encode('utf-8')
                yield b'data: [DONE]'

        def fake_post(url, json=None, **kwargs):
            captured['url'] = url
            captured['body'] = json
            if url.endswith('/api/embed'):
                class FakeEmbedResp:
                    status_code = 200
                    def raise_for_status(self): pass
                    def json(self): return {'embeddings': [[1.0, 0.0, 0.0]]}
                return FakeEmbedResp()
            return FakeResp()

        ol = Ollama({**DEFAULTS, 'ollama_url': 'http://127.0.0.1:8080/v1', 'model': 'deepseek-v4-pro-qwen3.5-9b-heretic', 'max_tokens': -1})
        ol.session.post = fake_post
        msgs = [
            {'role': 'user', 'content': 'calc 2+2'},
            {'role': 'assistant', 'content': '', 'thinking': 'need py', 'tool_calls': [{'id': 'call_1', 'function': {'name': 'run_python', 'arguments': {'code': 'print(2+2)'}}}]},
            {'role': 'tool', 'name': 'run_python', 'tool_call_id': 'call_1', 'content': '4'},
        ]
        txt, stats = ol.stream(msgs, lambda _: None, num_predict=-1)
        self.assertEqual(txt, '结论：答案正确')
        self.assertEqual(stats['thinking'], 'step1 ')
        self.assertFalse(stats['loop_stopped'])
        self.assertEqual(captured['body'].get('max_tokens'), 8192)
        self.assertEqual(captured['body'].get('presence_penalty'), 1.2)
        sent_tc = captured['body']['messages'][1]['tool_calls'][0]
        self.assertEqual(sent_tc['type'], 'function')
        self.assertIsInstance(sent_tc['function']['arguments'], str)
        self.assertEqual(captured['body']['messages'][1]['reasoning_content'], 'need py')

        vecs = ol.embed(['测试'], gpu=True)
        self.assertEqual(vecs.shape, (1, 3))
        self.assertEqual(captured['url'], 'http://127.0.0.1:11434/api/embed')
        self.assertEqual(captured['body']['options'].get('num_gpu'), 0)

    def test_python_session_exposes_exact_user_input_variable(self):
        raw_q = 'decode aaritcanntesac ykwulmyoeeeoa mheanapausraft ncstionnchleph'
        py = core.PythonSession({'USER_INPUT': raw_q, 'OCR_TEXT': 'LINE1\nLINE2'})
        self.assertEqual(py.run('USER_INPUT'), repr(raw_q))
        self.assertIn('55', py.run('len(USER_INPUT.replace("decode ", "").replace(" ", ""))'))
        self.assertEqual(py.run('OCR_TEXT'), repr('LINE1\nLINE2'))

        with tempfile.TemporaryDirectory() as tmp:
            lib_inst = lib.Library(Path(tmp) / 'test.sqlite3')
            tutor = core.Tutor(DEFAULTS, lib_inst)
            seen = {'rounds': 0}

            def fake_stream(messages, on_token, cancel=None, tools=None, think=True, on_think=None, num_predict=-1):
                seen['rounds'] += 1
                if seen['rounds'] == 1:
                    return '', {'tool_calls': [{'id': 't1', 'function': {'name': 'run_python', 'arguments': {'code': 'print(len(USER_INPUT.split()[1]))'}}}]}
                return f"len={messages[-1]['content']}", {}

            tutor.ollama.models = lambda: [DEFAULTS['model']]
            tutor.ollama.stream = fake_stream
            res = tutor.answer(raw_q, None, lambda _: None, lambda _: None)
            self.assertIn('14', res['answer'])

    def test_preload_auto_expands_continuation_neighbor_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib_inst = lib.Library(Path(tmp) / 'cont.sqlite3')
            md_path = Path(tmp) / 'notes.md'
            md_path.write_text(
                '# Page 1\nMatrix Algorithm Setup\n\nStep 1: Initialize grid dimensions.\n\n'
                '# Page 2\nMatrix Algorithm (continued)\n\nStep 2: Fill values row by row.\n\n'
                '# Page 3\nMatrix Algorithm (continued)\n\nLast step: Output the transposed sequence EXAMPLE_TOKEN.\n',
                encoding='utf-8',
            )
            fake_embed = MagicMock()
            fake_embed.settings = DEFAULTS
            fake_embed.embed = lambda texts, gpu=True: np.ones((len(texts), 3), dtype=np.float32)

            # Insert 3 explicit page locations directly to mimic a multi-slide deck
            with lib_inst.connect() as db:
                db.execute(
                    'INSERT INTO documents(id,name,path,course,imported,summary,keywords,char_count) VALUES (?,?,?,?,?,?,?,?)',
                    ('doc1', 'deck.pdf', str(md_path), 'CS', 1, 'summary', 'matrix algorithm', 200),
                )
                pages = [
                    (1, '1', 'Matrix Algorithm Setup\n\nStep 1: Initialize grid dimensions with alpha beta.'),
                    (2, '2', 'Matrix Algorithm (continued)\n\nStep 2: Fill values row by row with gamma delta.'),
                    (3, '3', 'Matrix Algorithm (continued)\n\nLast step: Read out FINAL_CONTINUATION_OK.'),
                ]
                for cid, loc, txt in pages:
                    db.execute(
                        'INSERT INTO chunks(id,document_id,location,text,vector,embedding_model) VALUES (?,?,?,?,?,?)',
                        (cid, 'doc1', loc, txt, None, None),
                    )

            tutor = core.Tutor({**DEFAULTS, 'course': 'CS', 'agentic_rag': True}, lib_inst)
            # Only return page 2 as strong hit from search()
            def fake_search(q, ol, c, limit=5, dedupe_page=True):
                return [{
                    'id': 2, 'document_id': 'doc1', 'location': '2',
                    'name': 'deck.pdf', 'path': str(md_path), 'course': 'CS',
                    'text': pages[1][2], 'confidence': 0.85, 'lexical': 5.0,
                }], ''
            lib_inst.search = fake_search
            tutor.ollama.models = lambda: [DEFAULTS['model']]
            captured = {}

            def fake_stream(messages, on_token, cancel=None, tools=None, think=True, on_think=None, num_predict=-1):
                captured['prompt'] = messages[-1]['content']
                return 'done', {}

            tutor.ollama.stream = fake_stream
            res = tutor.answer('Step 2 Matrix Algorithm', None, lambda _: None, lambda _: None)
            self.assertEqual(res['answer'], 'done')
            self.assertIn('FINAL_CONTINUATION_OK', captured['prompt'])

    def test_macos_hardware_detection_and_ollama_resolution(self):
        from types import SimpleNamespace
        from linetutor import model_ui

        mem_16 = SimpleNamespace(total=16 * (1024 ** 3))
        mem_8 = SimpleNamespace(total=8 * (1024 ** 3))
        with patch.object(model_ui.sys, 'platform', 'darwin'), \
                patch('psutil.virtual_memory', return_value=mem_16):
            hw16 = model_ui.detect_hardware()
        self.assertEqual(hw16['recommended'], 'qwen3.5:9b-q4_K_M')
        self.assertIn('macOS', hw16['summary'])

        with patch.object(model_ui.sys, 'platform', 'darwin'), \
                patch('psutil.virtual_memory', return_value=mem_8):
            hw8 = model_ui.detect_hardware()
        self.assertEqual(hw8['recommended'], 'qwen3.5:4b')

        with tempfile.TemporaryDirectory() as tmp:
            t_root = Path(tmp)
            expected = (t_root / 'runtime' / 'ollama' / 'ollama').resolve()
            expected.parent.mkdir(parents=True)
            expected.write_bytes(b'bin')
            with patch.object(service, 'ROOT', t_root), \
                    patch.object(service.sys, 'platform', 'darwin'):
                self.assertEqual(service.ollama_executable(), expected)

    def test_download_models_lock_is_cross_platform(self):
        from linetutor import download_models
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / 'download.lock'
            h1 = lock_path.open('a+b')
            download_models._lock_file(h1)
            h2 = lock_path.open('a+b')
            try:
                with self.assertRaises(OSError):
                    download_models._lock_file(h2)
            finally:
                h2.close()
                download_models._unlock_file(h1)
                h1.close()
            # Re-locking succeeds after clean release
            h3 = lock_path.open('a+b')
            try:
                download_models._lock_file(h3)
            finally:
                download_models._unlock_file(h3)
                h3.close()

    def test_runtime_installer_uses_certifi_ssl_context(self):
        import ssl
        import certifi
        from linetutor import runtime_installer
        self.assertTrue(Path(certifi.where()).is_file())
        ctx = runtime_installer._ssl_context()
        self.assertIsInstance(ctx, ssl.SSLContext)

    def test_ensure_runtime_macos_extracts_tgz_and_writes_release_json(self):
        import io
        import json as _json
        import tarfile
        from linetutor import runtime_installer

        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as tf:
            payload = b'#!/bin/sh\necho ollama\n'
            info = tarfile.TarInfo('ollama')
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        tgz_bytes = buf.getvalue()

        class FakeResp:
            def __init__(self, raw):
                self.headers = {'Content-Length': str(len(raw))}
                self._bio = io.BytesIO(raw)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return self._bio.read(n)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / 'data'
            with patch.object(runtime_installer, 'ROOT', root), \
                    patch.object(runtime_installer, 'DATA', data), \
                    patch.object(runtime_installer, 'ollama_executable', return_value=root / 'runtime' / 'ollama' / 'ollama'), \
                    patch('urllib.request.urlopen', return_value=FakeResp(tgz_bytes)):
                runtime_installer._ensure_runtime_macos()
            target = root / 'runtime' / 'ollama'
            self.assertTrue((target / 'ollama').is_file())
            meta = _json.loads((target / 'release.json').read_text(encoding='utf-8'))
            self.assertEqual(meta['platform'], 'darwin')


if __name__ == '__main__':
    unittest.main()
