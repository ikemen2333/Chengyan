import base64
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor import core,library as lib
from linetutor.settings import DEFAULTS
from linetutor.transport import validate_loopback,Ollama,Cancelled
import numpy as np


class FakeModel:
    settings=DEFAULTS
    def models(self): return [DEFAULTS['model']]
    def embed(self,texts): return np.asarray([[1.,0.,0.] for _ in texts],dtype=np.float32)
    def stream(self,messages,on_token,*args,**kwargs):
        self.messages=messages; self.options=kwargs
        raw=json.dumps({'kind':'choice','answer':'B','confidence':'high','evidence_ids':[]})
        for token in (raw[:20],raw[20:35],raw[35:]): on_token(token)
        return raw,{'tokens_per_second':40,'total_seconds':1}


class OfflineCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.path=Path(self.temp.name)
        self.patch=patch.object(lib,'DATA',self.path); self.patch.start()
        self.library=lib.Library(self.path/'library.sqlite3')
    def tearDown(self): self.patch.stop(); self.temp.cleanup()
    def test_public_inference_endpoints_are_rejected(self):
        for url in ('https://api.deepseek.com','https://example.com','http://192.168.1.2:11434','http://user:password@localhost','http://127.0.0.1/?url=https://example.com'):
            with self.assertRaises(ValueError): validate_loopback(url)
        self.assertEqual(validate_loopback('http://127.0.0.1:11434/'),'http://127.0.0.1:11434')
        self.assertFalse(Ollama().session.trust_env)
    def test_vision_skips_ocr_without_course(self):
        tutor=core.Tutor(DEFAULTS,self.library); fake=FakeModel(); tutor.ollama=fake
        with patch.object(core,'ocr_image',side_effect=AssertionError('OCR should not run')):
            result=tutor.answer('',b'fake image bytes',lambda _:None,lambda _:None,mode='choice')
        self.assertEqual(result['answer'],'B'); self.assertIn('自评信心',result['display'])
        self.assertEqual(result['stats']['ocr_seconds'],0)
        self.assertEqual(fake.messages[-1]['images'],[base64.b64encode(b'fake image bytes').decode()])
        self.assertIs(fake.options['schema'],core.SCHEMA)
    def test_strict_course_mode_abstains_without_model_generation(self):
        tutor=core.Tutor(DEFAULTS|{'strict_sources':True},self.library); fake=FakeModel(); tutor.ollama=fake
        result=tutor.answer('Unknown course fact?',None,lambda _:None,lambda _:None)
        self.assertEqual(result['confidence'],'low'); self.assertIn('依据不足',result['answer'])
        self.assertFalse(hasattr(fake,'messages'))
    def test_choice_does_not_leak_option_explanations(self):
        result=core.normalize_result({'kind':'choice','answer':'B，因为 A 错误，C 错误，D 错误','confidence':'high'})
        self.assertEqual(result['confidence'],'low'); self.assertNotIn('因为',result['answer'])
        self.assertEqual(core.normalize_result({'kind':'choice','answer':'A,C','confidence':'high'})['answer'],'A,C')
    def test_strict_course_requires_a_valid_citation(self):
        note=self.path/'notes.txt'; note.write_text('The campus badge color is teal.',encoding='utf-8')
        fake=FakeModel(); self.library.import_file(note,'Test',fake)
        tutor=core.Tutor(DEFAULTS|{'strict_sources':True},self.library); tutor.ollama=fake
        result=tutor.answer('What color is the campus badge?',None,lambda _:None,lambda _:None)
        self.assertTrue(hasattr(fake,'messages'))
        self.assertEqual(result['confidence'],'low'); self.assertIn('依据不足',result['answer'])
    def test_partial_json_unicode_and_escaped_quotes(self):
        raw=json.dumps({'kind':'essay','answer':'中文 "quoted"\n正文'},ensure_ascii=False)
        self.assertEqual(core.partial_answer(raw),'中文 "quoted"\n正文')
        self.assertFalse(core.partial_answer('{"kind":"choice",'))
    def test_index_idempotence_and_keyword_fallback(self):
        class Broken(FakeModel):
            def embed(self,texts): raise RuntimeError('Embedding unavailable')
        note=self.path/'notes.txt'; note.write_text('Sample variance uses squared deviations. 样本方差使用 n-1。',encoding='utf-8')
        result=self.library.import_file(note,'Statistics',Broken()); self.assertTrue(result['warning'])
        self.library.import_file(note,'Statistics',Broken()); self.assertEqual(len(self.library.documents()),1)
        found,_=self.library.search('sample variance',Broken(),'Statistics'); self.assertEqual(found[0]['name'],'notes.txt')
        found,_=self.library.search('sample variance',Broken(),'Other course'); self.assertEqual(found,[])
    def test_cancel_does_not_write_partial_index(self):
        note=self.path/'cancel.txt'; note.write_text('Some course data.'); event=threading.Event(); event.set()
        with self.assertRaises(Cancelled): self.library.import_file(note,'Test',FakeModel(),cancel=event)
        self.assertEqual(self.library.documents(),[])
    def test_docx_and_pptx_location_labels(self):
        from docx import Document
        from pptx import Presentation
        doc=Document(); doc.add_paragraph('Course definition'); path=self.path/'test.docx'; doc.save(path)
        self.assertEqual(list(lib.extract_pages(path))[0][0],'段落 1')
        prs=Presentation(); slide=prs.slides.add_slide(prs.slide_layouts[1]); slide.shapes.title.text='Definition'
        path=self.path/'test.pptx'; prs.save(path); self.assertEqual(list(lib.extract_pages(path))[0][0],1)


if __name__=='__main__': unittest.main()
