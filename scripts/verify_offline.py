"""Opt-in real inference check using synthetic data and a socket-level egress guard."""
from pathlib import Path
import argparse
import io
import ipaddress
import json
import socket
import sys
import tempfile
import time
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor.core import Tutor
from linetutor import library as library_module
from linetutor.settings import load_settings
from PIL import Image,ImageDraw,ImageFont


def synthetic_image(question,options):
    image=Image.new('RGB',(1200,220),'white'); draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',28)
    draw.text((20,25),question,fill='black',font=font)
    draw.text((20,100),options,fill='black',font=font)
    out=io.BytesIO(); image.save(out,format='PNG'); return out.getvalue()


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--output',default='build/offline-verification.json')
    args=parser.parse_args(); original_connect=socket.socket.connect
    attempts=[]
    def guarded_connect(sock,address):
        if isinstance(address,tuple):
            host=address[0]
            try: allowed=ipaddress.ip_address(host).is_loopback
            except ValueError: allowed=host=='localhost'
            if not allowed:
                attempts.append(host); raise AssertionError('External connection denied in offline test')
        return original_connect(sock,address)
    report={'date':time.strftime('%Y-%m-%d'),'guard':'test-process socket.connect; loopback only',
            'scope':'Not an OS firewall test; model service is a separate local process.', 'tests':[]}
    with tempfile.TemporaryDirectory() as directory,patch.object(socket.socket,'connect',guarded_connect),patch.object(socket.socket,'connect_ex',side_effect=AssertionError('connect_ex denied')):
        with patch.object(library_module,'DATA',Path(directory)):
            settings=load_settings()|{'course':'全部课程','strict_sources':False,'prewarm':False}
            library=library_module.Library(Path(directory)/'library.sqlite3'); tutor=Tutor(settings,library)
            tutor.ollama.warmup()
            def check(name,question,image,mode,expected,route=None,source=False):
                result=tutor.answer(question,image,lambda _:None,lambda _:None,mode=mode)
                assert result['answer']==expected,(name,result['answer'])
                if route: assert result['stats']['recognition_route']==route
                if source: assert result['references'],'Expected local course citation'
                report['tests'].append({'name':name,'answer':result['answer'],'sources':len(result['references']),**result['stats']})
            check('text','填空题：6乘以7等于____。',None,'fill','42')
            image=synthetic_image('Choose the answer: 2 + 2 = ?','A. 3      B. 4      C. 5      D. 6')
            check('direct_vision','',image,'choice','B','native_vision')
            note=Path(directory)/'demo.txt'
            note.write_text('In the fictional LineTutorDemo course, the campus badge color is teal. '
                            'The training course specifies that every campus badge is teal.',encoding='utf-8')
            library.import_file(note,'Demo',tutor.ollama)
            tutor.settings['strict_sources']=True
            image=synthetic_image('In LineTutorDemo, what color is the campus badge?',
                                  'A. Red      B. Teal      C. Black      D. White')
            check('vision_with_course','Use the course material.',image,'choice','B','vision_with_retrieval_ocr',True)
    report['external_attempts']=attempts; report['ok']=not attempts
    assert report['ok']
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
