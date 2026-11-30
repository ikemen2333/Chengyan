"""Explicit local RAG + vision integration probe; does not change the production backend."""
from pathlib import Path
import argparse
import json
import sys
import tempfile
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
import requests
from linetutor.core import Tutor
from linetutor import library as lib
from linetutor.settings import DEFAULTS
from linetutor.transport import Ollama
from verify_offline import synthetic_image


class ProbeTransport:
    def __init__(self,settings):
        self.settings=settings; self.session=requests.Session(); self.session.trust_env=False
        self.embedding=Ollama(DEFAULTS)
    def models(self):
        r=self.session.get('http://127.0.0.1:10101/inference/v1/models',timeout=10); r.raise_for_status()
        return [m['id'] for m in r.json()['data']]
    def embed(self,texts): return self.embedding.embed(texts)
    def stream(self,messages,on_token,cancel=None,schema=None,**options):
        converted=[]
        for message in messages:
            item={k:v for k,v in message.items() if k!='images'}
            if message.get('images'):
                item['content']=[{'type':'text','text':message['content']}]+[
                    {'type':'image_url','image_url':{'url':'data:image/png;base64,'+blob}} for blob in message['images']]
            converted.append(item)
        body={'model':self.settings['model'],'messages':converted,'reasoning_effort':'none','temperature':0,
              'max_tokens':options.get('num_predict',800),'stream':True,'stream_options':{'include_usage':True}}
        if schema: body['response_format']={'type':'json_schema','json_schema':{'name':'answer','strict':True,'schema':schema}}
        start=time.perf_counter(); parts=[]; first=None; usage={}
        with self.session.post('http://127.0.0.1:10101/inference/v1/chat/completions',json=body,stream=True,timeout=(5,180)) as r:
            if not r.ok: raise RuntimeError(f'Magnitude HTTP {r.status_code}: {r.text[:1000]}')
            for line in r.iter_lines(chunk_size=1):
                if not line.startswith(b'data:'): continue
                data=line[5:].strip()
                if data==b'[DONE]': continue
                event=json.loads(data)
                if event.get('error'): raise RuntimeError(str(event['error']))
                token=next(iter(event.get('choices',[])),{}).get('delta',{}).get('content','') or ''
                if token:
                    first=first or time.perf_counter(); parts.append(token); on_token(token)
                if event.get('usage'): usage=event['usage']
        return ''.join(parts),{'total_seconds':round(time.perf_counter()-start,3),
            'first_token_seconds':round(first-start,3) if first else None,'output_tokens':usage.get('completion_tokens'),
            'tokens_per_second':None,'truncated':False}


def main():
    p=argparse.ArgumentParser(); p.add_argument('--model',required=True)
    p.add_argument('--output',type=Path,default=Path('build/magnitude-rag-verification.json')); args=p.parse_args()
    with tempfile.TemporaryDirectory() as directory,patch.object(lib,'DATA',Path(directory)):
        library=lib.Library(Path(directory)/'library.db'); settings=DEFAULTS|{'model':args.model,'course':'Demo','strict_sources':True}
        transport=ProbeTransport(settings)
        note=Path(directory)/'demo.txt'
        note.write_text('In the fictional LineTutorDemo course, the campus badge color is teal. '
                        'The training course specifies every campus badge is teal.',encoding='utf-8')
        library.import_file(note,'Demo',transport)
        tutor=Tutor(settings,library); tutor.ollama=transport
        picture=synthetic_image('In LineTutorDemo, what color is the campus badge?',
                                'A. Red      B. Teal      C. Black      D. White')
        result=tutor.answer('Use the course material.',picture,lambda _:None,lambda _:None,mode='choice')
        assert result['answer']=='B',result['answer']
        assert result['references'],'Expected an actual local course citation'
        report={'ok':True,'model':args.model,'answer':result['answer'],'local_citations':len(result['references']),
                'stats':result['stats'],'data':'synthetic temporary course only',
                'scope':'Local API integration. Server separately launched with unreachable HTTP(S) proxy and HF_HUB_OFFLINE; not an OS firewall test.'}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__': main()
