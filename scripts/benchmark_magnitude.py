"""Explicit two-engine smoke benchmark; synthetic questions only, no private courses.

Start Magnitude and load the selected model before --engine magnitude. Never runs
automatically, never downloads models, and keeps the production app unchanged.
"""
import argparse
import base64
import json
from pathlib import Path
import sys
import time
import requests
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor.core import SYSTEM,SCHEMA,partial_answer
from verify_offline import synthetic_image


def main():
    p=argparse.ArgumentParser(); p.add_argument('--engine',choices=['ollama','magnitude'],required=True)
    p.add_argument('--model',required=True); p.add_argument('--output',type=Path,required=True)
    p.add_argument('--repeat',type=int,default=3); args=p.parse_args()
    session=requests.Session(); session.trust_env=False
    image=base64.b64encode(synthetic_image('Choose the correct answer: 2 + 2 = ?',
                                          'A. 3      B. 4      C. 5      D. 6')).decode()
    cases=[('choice','单选题：2+2=？A.3 B.4 C.5 D.6',None,'B',128),
           ('fill','填空题：15÷3=____。',None,'5',128),
           ('vision','解答截图中的选择题，只给选项字母。',image,'B',128),
           ('essay','用约200字解释为什么测试不能证明程序不存在任何错误。',None,None,400)]
    def run(name,question,picture,expected,limit):
        content='题目：'+question+'\n返回 kind、answer、confidence、evidence_ids。不要复述题干。'
        messages=[{'role':'system','content':SYSTEM},{'role':'user','content':content}]
        if args.engine=='ollama':
            if picture: messages[-1]['images']=[picture]
            url='http://127.0.0.1:11434/api/chat'
            body={'model':args.model,'messages':messages,'stream':True,'think':False,'format':SCHEMA,
                  'keep_alive':'20m','options':{'num_ctx':4096,'num_predict':limit,'temperature':0,
                    'presence_penalty':0,'repeat_penalty':1,'num_thread':6}}
        else:
            if picture: messages[-1]['content']=[{'type':'text','text':content},
                {'type':'image_url','image_url':{'url':'data:image/png;base64,'+picture}}]
            url='http://127.0.0.1:10101/inference/v1/chat/completions'
            body={'model':args.model,'messages':messages,'stream':True,'reasoning_effort':'none',
                  'temperature':0,'max_tokens':limit,'stream_options':{'include_usage':True},
                  'response_format':{'type':'json_schema','json_schema':{'name':'answer','strict':True,'schema':SCHEMA}}}
        start=time.perf_counter(); first=last=visible=None; raw=''; usage={}; native={}
        with session.post(url,json=body,stream=True,timeout=(5,180),allow_redirects=False) as r:
            if not r.ok: raise RuntimeError(f'{r.status_code}: {r.text[:1200]}')
            for line in r.iter_lines(chunk_size=1):
                if not line: continue
                if args.engine=='magnitude':
                    if not line.startswith(b'data:'): continue
                    data=line[5:].strip()
                    if data==b'[DONE]': continue
                    event=json.loads(data)
                    if event.get('error'): raise RuntimeError(str(event['error']))
                    token=next(iter(event.get('choices',[])),{}).get('delta',{}).get('content','') or ''
                    if event.get('usage'): usage=event['usage']
                else:
                    event=json.loads(line)
                    if event.get('error'): raise RuntimeError(str(event['error']))
                    token=event.get('message',{}).get('content','') or ''
                    if event.get('done'): native=event; usage={'completion_tokens':event.get('eval_count',0)}
                if token:
                    now=time.perf_counter(); first=first or now; last=now; raw+=token
                    if visible is None and partial_answer(raw): visible=now
        end=time.perf_counter(); result=json.loads(raw)
        count=usage.get('completion_tokens',0)
        stats={'case':name,'answer':result.get('answer'),'kind':result.get('kind'),
               'correct':result.get('answer')==expected if expected is not None else None,
               'total_seconds':round(end-start,3),'first_token_seconds':round(first-start,3) if first else None,
               'first_answer_seconds':round(visible-start,3) if visible else None,'completion_tokens':count,
               'observed_decode_tps':round(max(0,count-1)/(last-first),1) if count>1 and last and last>first else None,
               'usage':usage}
        if native.get('eval_duration'): stats['ollama_eval_tps']=round(native['eval_count']/(native['eval_duration']/1e9),1)
        return stats
    # Explicit warm-up, including vision. Warm-up measurements are excluded.
    for case in (cases[0],cases[2]): print('Warm-up',json.dumps(run(*case),ensure_ascii=False),flush=True)
    result={'engine':args.engine,'model':args.model,'context':4096,'thinking':False,'date':'2026-11-02',
            'note':'Synthetic smoke test, no accuracy inference. Same target tensors; Magnitude context metadata copy. Engine-default KV codecs differ.',
            'runs':[]}
    for repeat in range(args.repeat):
        for case in cases:
            stats=run(*case)|{'repeat':repeat+1}; result['runs'].append(stats)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(stats,ensure_ascii=False),flush=True)


if __name__=='__main__': main()
