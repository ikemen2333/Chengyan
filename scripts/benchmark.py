"""Explicit local A/B benchmark; never run by the application automatically."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor import library as library_module
from linetutor.core import Tutor
from linetutor.settings import load_settings,save_settings
from linetutor.paths import ROOT,DATA
from linetutor.service import ensure_service


def restart_owned_service():
    import psutil
    file=DATA/'service.pid'
    if file.exists():
        try:
            p=psutil.Process(int(file.read_text()))
            if Path(p.exe()).resolve()==(ROOT/'runtime/ollama/ollama.exe').resolve(): p.terminate(); p.wait(15)
        except psutil.NoSuchProcess: pass
    ensure_service()


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',default='build/benchmark.json')
    parser.add_argument('--cache',nargs='+',default=['f16','q8_0'],choices=['f16','q8_0']); args=parser.parse_args()
    original=load_settings(); result={'date':time.strftime('%Y-%m-%d'),'model':original['model'],
        'context':original['context'],'notes':'Small smoke-test set; not a course accuracy estimate. Confidence is uncalibrated.','runs':[]}
    try:
        for cache in args.cache:
            settings=original|{'kv_cache':cache,'prewarm':False,'strict_sources':False,'max_tokens':400}
            save_settings(settings); restart_owned_service()
            with tempfile.TemporaryDirectory() as directory:
                library=library_module.Library(Path(directory)/'library.db')
                tutor=Tutor(settings,library)
                start=time.perf_counter(); tutor.ollama.warmup(); warmup=time.perf_counter()-start
                from PIL import Image,ImageDraw,ImageFont
                import io
                image=Image.new('RGB',(900,240),'white'); draw=ImageDraw.Draw(image)
                font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',30)
                draw.text((25,25),'Choose the correct answer: 2 + 2 = ?',font=font,fill='black')
                draw.text((25,100),'A. 3    B. 4    C. 5    D. 6',font=font,fill='black')
                blob=io.BytesIO(); image.save(blob,format='PNG')
                tests=[('text_choice','单选题：2+2=？A.3 B.4 C.5 D.6',None,'choice','B'),
                       ('text_fill','填空题：15 ÷ 3 = ____。',None,'fill','5'),
                       ('vision_choice','',blob.getvalue(),'choice','B'),
                       ('essay','用80字解释为什么测试不能证明程序不存在任何错误。',None,'essay',None)]
                run={'cache':cache,'warmup_seconds':round(warmup,3),'tests':[]}
                for name,question,image,mode,expected in tests:
                    answer=tutor.answer(question,image,lambda _:None,lambda _:None,mode=mode)
                    text=answer['answer'].strip().strip('$')
                    item={'name':name,'answer':answer['answer'],'correct':text==expected if expected else None,**answer['stats']}
                    run['tests'].append(item); print(json.dumps({'cache':cache,**item},ensure_ascii=False),flush=True)
                run['gpu']=subprocess.check_output(['nvidia-smi','--query-gpu=memory.used,memory.free','--format=csv,noheader'],text=True).strip()
                result['runs'].append(run)
                Path(args.output).parent.mkdir(parents=True,exist_ok=True)
                Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        save_settings(original); restart_owned_service()


if __name__=='__main__': main()
