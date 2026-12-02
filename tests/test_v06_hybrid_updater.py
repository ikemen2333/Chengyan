import hashlib
import json
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QEnterEvent, QPixmap
from PySide6.QtWidgets import QApplication, QLabel

from linetutor import ambient, capture, core, library as lib, paths, secrets, settings as settings_mod, transport, updater
from linetutor.app import MainWindow
from linetutor.cloud import CloudClient, validate_cloud_url
from linetutor.router import decide_route, is_calculation_or_hard_query, parse_route_prefix
from linetutor.settings_ui import SettingsDialog
from linetutor.widgets import SingleLineView

app = QApplication.instance() or QApplication([])


class HybridRouterAndSecretsTests(unittest.TestCase):
    def test_secrets_isolated_from_settings_and_per_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            with patch.object(paths, 'DATA', data_dir), patch.object(settings_mod, 'DATA', data_dir):
                secrets.set_cloud_api_key('ds-test-key', provider='deepseek')
                secrets.set_cloud_api_key('gm-test-key', provider='gemini')
                settings_mod.save_settings({**settings_mod.DEFAULTS, 'cloud_enabled': True, 'cloud_provider': 'gemini'})
                raw_settings = (data_dir / 'settings.json').read_text(encoding='utf-8')
                self.assertNotIn('ds-test-key', raw_settings)
                self.assertNotIn('gm-test-key', raw_settings)
                self.assertEqual(secrets.get_cloud_api_key('deepseek'), 'ds-test-key')
                self.assertEqual(secrets.get_cloud_api_key('gemini'), 'gm-test-key')

    def test_zero_clutter_router_classification_and_overrides(self):
        ov1, q1 = parse_route_prefix('! 计算 17 * 23')
        self.assertEqual((ov1, q1), ('cloud', '计算 17 * 23'))
        ov2, q2 = parse_route_prefix('@ 什么是 SECI 模型')
        self.assertEqual((ov2, q2), ('local', '什么是 SECI 模型'))

        base_cfg = {**settings_mod.DEFAULTS, 'cloud_enabled': True, 'cloud_provider': 'gemini'}

        # Strict local mode ALWAYS blocks cloud even on hard calc or manual ! override
        r_strict = decide_route(
            {**base_cfg, 'strict_sources': True},
            '求解 7x - 13 = 36',
            force_route='cloud',
            api_key='fake-key',
        )
        self.assertEqual(r_strict['target'], 'local')

        # Missing key stays local cleanly
        self.assertEqual(decide_route(base_cfg, '7x - 13 = 36', api_key='')['target'], 'local')

        # Screenshot OCR-only math escalates to cloud
        r_ocr = decide_route(base_cfg, '', ocr_text='Solve det([[4,7],[2,6]])', api_key='fake-key')
        self.assertEqual(r_ocr['target'], 'cloud')
        self.assertEqual(r_ocr['reason'], 'calc_or_reasoning')

        # Strong local KB concept hit stays local
        r_kb = decide_route(
            base_cfg,
            '什么是 SECI 模型中的外化阶段？',
            preloaded_hits=[{'id': 'L1', 'title': 'notes'}],
            has_local_docs=True,
            api_key='fake-key',
        )
        self.assertEqual(r_kb['target'], 'local')

        # KB miss on real non-trivial question escalates to cloud
        r_miss = decide_route(
            base_cfg,
            '解释一下量子纠错中表面码的基本原理',
            preloaded_hits=[],
            has_local_docs=True,
            api_key='fake-key',
        )
        self.assertEqual(r_miss['target'], 'cloud')
        self.assertEqual(r_miss['reason'], 'kb_miss')

        # Greeting does not waste cloud call
        self.assertEqual(decide_route(base_cfg, '你好', preloaded_hits=[], api_key='fake-key')['target'], 'local')
        self.assertTrue(is_calculation_or_hard_query('', 'IPv6 2001:0db8::1 subnet /64')[0])

        # Conceptual questions containing 'encryption', 'recomputes', or 'h = H(x)' stay local on KB hit
        for concept_q in (
            'Explain encryption and tunnelling for evading detection.',
            'An attacker recomputes the hash; explain why the check passes.',
            'A hash function is written as h = H(x). List its properties.',
        ):
            r_concept = decide_route(
                base_cfg,
                concept_q,
                preloaded_hits=[{'id': 'L1', 'title': 'slides'}],
                has_local_docs=True,
                api_key='fake-key',
            )
            self.assertEqual(r_concept['target'], 'local', f'Expected local for {concept_q!r}')

        # Genuine calculation, cipher, and IP conversion queries escalate to cloud
        for calc_q in (
            'Encrypt the plaintext "SEND HELP AT MIDNIGHT" using a transposition cipher.',
            'Convert the IPv4 address 192.168.10.5 to binary.',
            'Expand the abbreviated IPv6 address 2001:db8::1.',
            'Solve for x: 7x - 13 = 36',
            '计算 x=2 时的加密值 E(2)',
        ):
            self.assertTrue(is_calculation_or_hard_query(calc_q)[0], f'Expected calc for {calc_q!r}')

    def test_extract_pages_pptx_handles_none_notes_text_frame(self):
        from types import SimpleNamespace
        slide = SimpleNamespace(
            shapes=[SimpleNamespace(shape_type=1, has_table=False, has_text_frame=True, text='Slide title')],
            has_notes_slide=True,
            notes_slide=SimpleNamespace(notes_text_frame=None),
        )
        fake_prs = SimpleNamespace(slides=[slide])
        with tempfile.TemporaryDirectory() as tmp:
            pptx_path = Path(tmp) / 'empty_notes.pptx'
            pptx_path.write_bytes(b'placeholder')
            with patch('pptx.Presentation', return_value=fake_prs):
                pages = list(lib.extract_pages(pptx_path))
        self.assertEqual(pages, [(1, 'Slide title')])


class CloudClientAndTutorRoutingTests(unittest.TestCase):
    def test_gemini_and_deepseek_payloads_and_thought_signature_continuity(self):
        with self.assertRaises(ValueError):
            validate_cloud_url('http://api.deepseek.com/v1')
        self.assertEqual(validate_cloud_url('http://127.0.0.1:9000/v1/'), 'http://127.0.0.1:9000/v1')

        # 1. Gemini medium thinking + multimodal image + thought_signature preservation
        gm_cfg = {
            **settings_mod.DEFAULTS,
            'cloud_enabled': True,
            'cloud_provider': 'gemini',
            'cloud_base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
            'cloud_model': 'gemini-4-hydrogen',
            'cloud_thinking_level': 'medium',
        }
        gm = CloudClient(gm_cfg, api_key='gm-key')
        captured_bodies = []

        class FakeStreamResp:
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

        sig = 'sig_abc_123'
        round_calls = [0]

        def fake_post(url, headers=None, json=None, **kw):
            captured_bodies.append(json)
            round_calls[0] += 1
            if round_calls[0] == 1:
                ev = [
                    ('data: ' + __import__('json').dumps({
                        'choices': [{'delta': {
                            'tool_calls': [{'index': 0, 'id': 'c1', 'function': {'name': 'run_python', 'arguments': '{"code":"print(7)"}'}, 'extra_content': {'google': {'thought_signature': sig}}}]
                        }}]
                    })).encode('utf-8'),
                    b'data: [DONE]',
                ]
                return FakeStreamResp(ev)
            ev = [
                ('data: ' + __import__('json').dumps({'choices': [{'delta': {'content': 'x = 7'}}]})).encode('utf-8'),
                b'data: [DONE]',
            ]
            return FakeStreamResp(ev)

        gm.session.post = fake_post
        out1, st1 = gm.stream([{'role': 'user', 'content': 'solve', 'images': ['AAAA']}], lambda _: None, think=True)
        self.assertEqual(st1['tool_calls'][0]['extra_content']['google']['thought_signature'], sig)
        self.assertEqual(captured_bodies[0]['extra_body']['google']['thinking_config']['thinking_level'], 'medium')
        self.assertIsInstance(captured_bodies[0]['messages'][0]['content'], list)

        # Send tool call back -> verify extra_content preserved verbatim
        gm.stream([
            {'role': 'user', 'content': 'solve'},
            {'role': 'assistant', 'content': '', 'tool_calls': st1['tool_calls']},
            {'role': 'tool', 'name': 'run_python', 'tool_call_id': 'c1', 'content': '7'},
        ], lambda _: None, think=True)
        self.assertEqual(captured_bodies[1]['messages'][1]['tool_calls'][0]['extra_content']['google']['thought_signature'], sig)

        # 2.5 Gemini boolean extra_content.google.thought + split <thought>...</thought> tags
        thought_events = [
            ('data: ' + json.dumps({'choices': [{'delta': {'content': '<thou', 'extra_content': {'google': {'thought': True}}}}]})).encode('utf-8'),
            ('data: ' + json.dumps({'choices': [{'delta': {'content': 'ght>Step 1', 'extra_content': {'google': {'thought': True}}}}]})).encode('utf-8'),
            ('data: ' + json.dumps({'choices': [{'delta': {'content': ' check</thou'}}]})).encode('utf-8'),
            ('data: ' + json.dumps({'choices': [{'delta': {'content': 'ght>\n\nFinal answer: 42'}}]})).encode('utf-8'),
            b'data: [DONE]',
        ]
        gm.session.post = lambda *a, **kw: FakeStreamResp(thought_events)
        seen_toks, seen_thinks = [], []
        out_th, st_th = gm.stream(
            [{'role': 'user', 'content': 'q'}],
            seen_toks.append,
            think=True,
            on_think=seen_thinks.append,
        )
        self.assertEqual(out_th, 'Final answer: 42')
        self.assertEqual(''.join(seen_toks), 'Final answer: 42')
        self.assertEqual(st_th['thinking'], 'Step 1 check')
        self.assertEqual(''.join(seen_thinks), 'Step 1 check')

        # 2. DeepSeek deepseek-flash payload mapping (medium -> high, no temperature)
        ds_cfg = {
            **settings_mod.DEFAULTS,
            'cloud_enabled': True,
            'cloud_provider': 'deepseek',
            'cloud_base_url': 'https://api.deepseek.com/v1',
            'cloud_model': 'deepseek-flash',
            'cloud_thinking_level': 'medium',
        }
        ds = CloudClient(ds_cfg, api_key='ds-key')
        ds_body = ds._build_body([{'role': 'user', 'content': 'hi'}], think=True)
        self.assertEqual(ds_body['reasoning_effort'], 'high')
        self.assertEqual(ds_body['thinking'], {'type': 'enabled'})
        self.assertNotIn('temperature', ds_body)

    def test_tutor_routes_calc_to_cloud_with_kb_and_falls_back_on_cloud_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            with patch.object(lib, 'DATA', tpath), patch.object(paths, 'DATA', tpath):
                library = lib.Library(tpath / 'library.sqlite3')
                note = tpath / 'crypto.txt'
                note.write_text('仿射密码加密公式为 E(x) = (5x + 8) mod 26。', encoding='utf-8')

                class StubOllama:
                    settings = settings_mod.DEFAULTS
                    def models(self): return [settings_mod.DEFAULTS['model']]
                    def embed(self, texts): return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)
                    def stream(self, messages, on_token, **kw):
                        ans = '本地兜底结果：198B'
                        on_token(ans)
                        return ans, {'tool_calls': []}

                stub_ol = StubOllama()
                library.import_file(note, 'Crypto', stub_ol)
                secrets.set_cloud_api_key('fake-cloud-key', 'gemini')

                cfg = {
                    **settings_mod.DEFAULTS,
                    'course': 'Crypto',
                    'cloud_enabled': True,
                    'cloud_provider': 'gemini',
                    'cloud_model': 'gemini-4-hydrogen',
                    'cloud_include_kb': True,
                }
                tutor = core.Tutor(cfg, library)
                tutor.ollama = stub_ol

                seen_prompts = []

                class FakeCloud:
                    def __init__(self, *a, **kw): pass
                    def display_label(self): return '云端 Gemini'
                    def stream(self, messages, on_token, **kw):
                        seen_prompts.append(messages[-1]['content'])
                        on_token('计算结果为 18')
                        return '计算结果为 18', {'tool_calls': [], 'thinking': 'checked'}

                with patch.object(core, 'CloudClient', FakeCloud):
                    res = tutor.answer('根据课件仿射公式，计算 x=2 时的加密值 E(2)', None, lambda _: None, lambda _: None, mode='chat')
                self.assertEqual(res['backend'], 'cloud')
                self.assertEqual(res['backend_label'], '云端 Gemini')
                self.assertIn('5x + 8', seen_prompts[0])
                self.assertTrue(any(t['tool'] == 'cloud_route' for t in res['traces']))

                # Cloud runtime failure falls back cleanly to local Ollama
                class BrokenCloud:
                    def __init__(self, *a, **kw): pass
                    def display_label(self): return '云端 Gemini'
                    def stream(self, *a, **kw): raise RuntimeError('network timeout')

                with patch.object(core, 'CloudClient', BrokenCloud):
                    res_fb = tutor.answer('计算 6539 转十六进制', None, lambda _: None, lambda _: None, mode='chat')
                self.assertEqual(res_fb['backend'], 'local')
                self.assertIn('198B', res_fb['answer'])
                self.assertTrue(any('自动切换本地模型' in w for w in res_fb['warnings']))


class UpdaterAndSettingsUITests(unittest.TestCase):
    def test_version_compare_and_sha256_verified_download(self):
        self.assertTrue(updater.is_newer('v0.6.1', '0.6.0'))
        self.assertFalse(updater.is_newer('v0.6.0', '0.6.0'))
        self.assertFalse(updater.is_newer('v0.5.9', '0.6.0'))

        payload = b'synthetic-installer-binary-content'
        good_sha = hashlib.sha256(payload).hexdigest()

        class FakeResp:
            def __init__(self, raw, text=''):
                self.headers = {'Content-Length': str(len(raw))}
                self._raw = raw
                self.text = text
                self.ok = True

            def __enter__(self): return self
            def __exit__(self, *a): return False
            def raise_for_status(self): pass
            def iter_content(self, chunk_size=1024):
                yield self._raw[:10]
                yield self._raw[10:]

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            sums_txt = f'{good_sha}  Chengyan-v0.6.1-setup-x64.exe\n'
            info = {
                'tag': 'v0.6.1',
                'asset_name': 'Chengyan-v0.6.1-setup-x64.exe',
                'asset_url': 'https://example.invalid/setup.exe',
                'sha256_url': 'https://example.invalid/SHA256SUMS.txt',
                'asset_size': len(payload),
            }
            with patch.object(updater, 'DATA', tpath), \
                    patch('linetutor.updater.requests.get', side_effect=[FakeResp(sums_txt.encode(), sums_txt), FakeResp(payload)]):
                out = updater.download_and_verify_update(info)
            self.assertEqual(out.read_bytes(), payload)

            bad_sums = ('0' * 64) + '  Chengyan-v0.6.1-setup-x64.exe\n'
            with patch.object(updater, 'DATA', tpath), \
                    patch('linetutor.updater.requests.get', side_effect=[FakeResp(bad_sums.encode(), bad_sums), FakeResp(payload)]):
                with self.assertRaises(RuntimeError):
                    updater.download_and_verify_update(info)

    def test_settings_dialog_jargon_guard_and_cloud_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            with patch.object(paths, 'DATA', tpath):
                d = SettingsDialog({
                    **settings_mod.DEFAULTS,
                    'cloud_enabled': True,
                    'cloud_provider': 'gemini',
                    'cloud_thinking_level': 'medium',
                })
                labels = ' '.join(w.text() for w in d.findChildren(QLabel))
                for jargon in ('token', 'Ollama', 'OCR', 'API', '嵌入', '上下文长度'):
                    self.assertNotIn(jargon, labels)
                d.cloud_key_edit.setText('temp-ui-key')
                d.accept()
                vals = d.values()
                self.assertTrue(vals['cloud_enabled'])
                self.assertEqual(vals['cloud_provider'], 'gemini')
                self.assertEqual(vals['cloud_thinking_level'], 'medium')
                self.assertEqual(secrets.get_cloud_api_key('gemini'), 'temp-ui-key')
                d.close()


class V062UXAndCancelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.windows = []
        self.patches = [
            patch('linetutor.settings.DATA', Path(self.temp.name)),
            patch('linetutor.chat_ui.Library', return_value=unittest.mock.MagicMock(courses=lambda: [])),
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

    def test_cancel_token_and_runaway_thinking_recovery(self):
        tok = transport.CancelToken()
        aborted = []
        tok.register(lambda: aborted.append(True))
        tok.set()
        self.assertEqual(aborted, [True])
        self.assertTrue(tok.is_set())

        # Ollama.stream breaks out when thinking exceeds MAX_THINK_SECONDS without output
        class FakeSlowResp:
            status_code = 200
            ok = True
            text = ''

            def __enter__(self): return self
            def __exit__(self, *a): return False
            def close(self): pass

            def iter_lines(self, chunk_size=1):
                for _ in range(5):
                    yield json.dumps({'message': {'thinking': 'still thinking...'}, 'done': False}).encode('utf-8')

        ol = transport.Ollama(settings_mod.DEFAULTS)
        ol.session.post = lambda *a, **kw: FakeSlowResp()
        with patch.object(transport, 'MAX_THINK_SECONDS', 0.0):
            txt, st = ol.stream([{'role': 'user', 'content': 'q'}], lambda _: None, think=True)
        self.assertEqual(txt, '')
        self.assertTrue(st['loop_stopped'])

        # Core recovery round turns think=False and produces clean final answer
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            with patch.object(lib, 'DATA', tpath), patch.object(paths, 'DATA', tpath):
                library = lib.Library(tpath / 'library.sqlite3')

                class FakeOllama:
                    settings = settings_mod.DEFAULTS
                    def __init__(self):
                        self.thinks = []
                    def models(self): return [settings_mod.DEFAULTS['model']]
                    def stream(self, messages, on_token, think=True, **kw):
                        self.thinks.append(think)
                        if len(self.thinks) == 1:
                            return '', {'loop_stopped': True, 'tool_calls': [], 'thinking': 'long'}
                        on_token('Answer is B')
                        return 'Answer is B', {'loop_stopped': False, 'tool_calls': []}

                fo = FakeOllama()
                tutor = core.Tutor({**settings_mod.DEFAULTS, 'web_search': False, 'agentic_rag': False}, library)
                tutor.ollama = fo
                res = tutor.answer('Which option?', None, lambda _: None, lambda _: None, mode='chat')
        self.assertEqual(fo.thinks, [True, False])
        self.assertEqual(res['answer'], 'Answer is B')

    def test_compact_zero_flicker_stale_turn_isolation_and_no_blue_accent(self):
        # Neutral slate accent (never saturated blue)
        pal_dark = ambient.derive_ambient_palette((20, 22, 28))
        pal_light = ambient.derive_ambient_palette((245, 245, 245))
        for pal in (pal_dark, pal_light):
            c = QColor(pal['accent'])
            self.assertLessEqual(abs(c.red() - c.blue()), 30)

        main = MainWindow(native=False)
        self.windows.append(main)
        main.settings['hover_controls'] = True
        main.settings['adaptive_bg'] = True
        main.ambient = pal_light
        main.show_compact()
        app.processEvents()

        # Enter without waiting 220ms hover-intent -> controls remain hidden
        main.enterEvent(QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(10, 10)))
        self.assertFalse(main._hovered)
        self.assertFalse(main.controls.isVisible())

        # Start question 1 (with existing history) and verify compact mode suppresses per-token UI thrashing
        main.history = [{'role': 'user', 'content': 'old q'}, {'role': 'assistant', 'content': 'old a'}]
        captured_carries = []

        class StubWorker:
            def __init__(self, fn, parent=None):
                self.task = fn
                self.cancel = transport.CancelToken()
                self.token = MagicSig()
                self.think = MagicSig()
                self.trace = MagicSig()
                self.status = MagicSig()
                self.result = MagicSig()
                self.failed = MagicSig()
                self.finished = MagicSig()
            def start(self): pass
            def isRunning(self): return False
            def deleteLater(self): pass

        class MagicSig:
            def __init__(self): self._cbs = []
            def connect(self, cb): self._cbs.append(cb)
            def emit(self, *a):
                for cb in list(self._cbs):
                    cb(*a)

        with patch('linetutor.app.Worker', StubWorker):
            main.run_question('', b'fake-png-1', compact=True)
            tid1 = main._turn_seq
            rec1 = main.records[-1]
            # Busy in compact mode: chrome stays hidden, status is calm whisper, tokens do not flicker answer widget
            self.assertFalse(main.controls.isVisible())
            self.assertTrue(main.answer.is_whisper)
            before_txt = main.answer.toPlainText()
            main.on_token('streaming token ', tid1)
            self.assertEqual(main.answer.toPlainText(), before_txt)
            self.assertEqual(rec1['partial'], 'streaming token ')

            # Stop immediately frees bar, cancels token, and discards turn 1
            main.stop()
            self.assertFalse(main.busy)
            self.assertNotEqual(main._turn_seq, tid1)

            # Start question 2 with fresh standalone screenshot
            main.run_question('', b'fake-png-2', compact=True)
            tid2 = main._turn_seq
            rec2 = main.records[-1]

            # Late completion signal from cancelled turn 1 MUST be ignored
            main.complete(rec1, {'answer': 'STALE Q1 ANSWER', 'display': 'STALE Q1 ANSWER', 'references': [], 'history': []}, tid1)
            self.assertNotEqual(main.result.get('answer'), 'STALE Q1 ANSWER')

            # Genuine turn 2 completion updates compact answer cleanly
            main.complete(rec2, {'answer': 'Option C', 'display': 'Option C', 'references': [], 'history': []}, tid2)
            self.assertEqual(main.answer.toPlainText(), 'Option C')
            self.assertFalse(main.answer.is_whisper)

        # Standalone compact screenshot in run_question must NOT inherit previous history
        with patch('linetutor.app.Tutor') as mock_tutor_cls:
            mock_tutor_cls.return_value.answer.side_effect = lambda q, img, *a, **kw: captured_carries.append(a[3]) or {
                'answer': 'B', 'display': 'B', 'references': [], 'history': []
            }
            main.history = [{'role': 'user', 'content': 'q1'}, {'role': 'assistant', 'content': 'a1'}]
            main.run_question('', b'standalone-shot', compact=True)
            # Execute the scheduled worker task synchronously to inspect carry
            task_fn = main.worker.task
            task_fn(main.worker)
            main.stop()
        self.assertEqual(captured_carries, [None])

    def test_zero_dimming_capture_crop_and_overlay(self):
        pix = QPixmap(200, 120)
        pix.setDevicePixelRatio(1.5)
        pix.fill(QColor('white'))
        img = capture.crop_pixmap_logical(pix, QRect(10, 20, 60, 30))
        self.assertIsNotNone(img)
        self.assertEqual(img.width(), 90)
        self.assertEqual(img.height(), 45)
        self.assertIsNone(capture.crop_pixmap_logical(pix, QRect(0, 0, 4, 4)))

        overlay = capture.RegionCaptureOverlay(screen=None, pixmap=pix)
        self.windows.append(overlay)
        overlay.resize(120, 80)
        overlay.show()
        app.processEvents()
        shot = overlay.grab().toImage()
        self.assertLessEqual(shot.pixelColor(60, 40).alpha(), 2)

    def test_chat_window_opens_with_cloud_route_traces_and_hides_taskbar_on_win32(self):
        main = MainWindow(native=False)
        self.windows.append(main)
        main.records = [
            {
                'question': '17 * 23 = ?',
                'image': None,
                'result': {
                    'kind': 'explain',
                    'answer': '391',
                    'display': '391',
                    'references': [],
                    'traces': [{'tool': 'cloud_route', 'query': '云端 Gemini', 'hits': 1}],
                    'stats': {},
                    'warnings': [],
                    'backend': 'cloud',
                    'backend_label': '云端 Gemini',
                },
            }
        ]
        main.show_chat(normal=True)
        app.processEvents()
        self.assertIsNotNone(main.chat)
        self.assertTrue(main.chat.isVisible())
        self.assertEqual(len(main.chat.cards), 1)
        pill_texts = [lbl.text() for lbl in main.chat.cards[0][1].findChildren(QLabel) if lbl.objectName() == 'tracePill']
        self.assertIn('云端 Gemini', pill_texts)
        if sys.platform == 'win32':
            self.assertTrue(bool(main.windowFlags() & Qt.WindowType.Tool))
            self.assertTrue(bool(main.chat.windowFlags() & Qt.WindowType.Tool))
            self.assertFalse(bool(main.chat.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))

    def test_v064_cipher_router_singleline_strip_and_compact_fast_path(self):
        # 1. Conceptual MCQ distractors containing "encrypt"/"decrypt" stay local
        mcq_dh = (
            'What is the main purpose of the Diffie-Hellman (DH) algorithm?\n'
            'To replace public key encryption with symmetric encryption\n'
            'To allow two parties to independently generate a shared secret\n'
            'To encrypt data using a shared key'
        )
        self.assertFalse(is_calculation_or_hard_query('', mcq_dh)[0])
        self.assertTrue(is_calculation_or_hard_query('Encrypt the plaintext "SEND HELP" using a transposition cipher')[0])

        # 2. SingleLineView strips redundant Correct Answer header lines so Line 0 shows actual answer
        view = SingleLineView(visible_lines=1)
        self.windows.append(view)
        view.resize(400, 30)
        view.setPlainText('**Correct Answer:**\n**To allow two parties to share a secret**')
        self.assertTrue(view.lines[0].startswith('To allow two parties'))
        view.setPlainText('Answer: B. Strong passwords')
        self.assertEqual(view.lines[0], 'B. Strong passwords')
        view.setPlainText('**Key Answer: It self-replicates and spreads autonomously**')
        self.assertTrue(view.lines[0].startswith('It self-replicates'))
        view.setPlainText('The correct answer is **Risk transfer**.')
        self.assertEqual(view.lines[0], 'Risk transfer.')

        # 3. Compact fast-path: non-calc KB-hit uses think=False, tools=None, num_predict=256, and OCR vision bypass
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            with patch.object(lib, 'DATA', tpath), patch.object(paths, 'DATA', tpath):
                library = lib.Library(tpath / 'library.sqlite3')
                note = tpath / 'hmac.txt'
                note.write_text('HMAC provides data integrity and origin authentication using a secret key.', encoding='utf-8')
                seen_calls = []

                class FastStubOllama:
                    settings = settings_mod.DEFAULTS
                    def models(self): return [settings_mod.DEFAULTS['model']]
                    def embed(self, texts): return np.asarray([[1.0, 0.0] for _ in texts], dtype=np.float32)
                    def stream(self, messages, on_token, tools=None, think=True, num_predict=-1, **kw):
                        seen_calls.append({
                            'tools': tools,
                            'think': think,
                            'num_predict': num_predict,
                            'has_images': bool(messages[-1].get('images')),
                        })
                        on_token('To provide data integrity and origin authentication using a secret key')
                        return 'To provide data integrity and origin authentication using a secret key', {'tool_calls': []}

                ol = FastStubOllama()
                library.import_file(note, 'NetSec', ol)
                tutor = core.Tutor({**settings_mod.DEFAULTS, 'course': 'NetSec', 'web_search': False}, library)
                tutor.ollama = ol

                # Clean text-only MCQ screenshot (>=80 chars OCR) -> omits images, think=False, tools=None, num_predict=256
                clean_ocr = (
                    'What is the main purpose of HMAC in network security?\n'
                    'A. Compress traffic\nB. Provide data integrity and origin authentication using a secret key'
                )
                with patch('linetutor.core.ocr_image', return_value=clean_ocr):
                    res_text = tutor.answer('', b'fake-png', lambda _: None, lambda _: None, mode='chat', compact=True)
                self.assertEqual(seen_calls[0]['think'], False)
                self.assertIsNone(seen_calls[0]['tools'])
                self.assertEqual(seen_calls[0]['num_predict'], 256)
                self.assertFalse(seen_calls[0]['has_images'])
                self.assertIn('origin authentication', res_text['answer'])

                # Diagram screenshot -> keeps image payload intact
                diagram_ocr = 'Based on the network diagram shown below, which router drops packet X from host A?'
                with patch('linetutor.core.ocr_image', return_value=diagram_ocr):
                    tutor.answer('', b'fake-png', lambda _: None, lambda _: None, mode='chat', compact=True)
                self.assertTrue(seen_calls[1]['has_images'])


if __name__ == '__main__':
    unittest.main()
