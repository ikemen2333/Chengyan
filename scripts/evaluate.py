"""Evaluate a user-owned JSONL question set locally; never run automatically."""
from pathlib import Path
import argparse
from collections import defaultdict
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor.core import Tutor
from linetutor.settings import load_settings


def normalize(text): return ''.join(str(text).split()).rstrip('。.').casefold()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('dataset',type=Path); parser.add_argument('--output',type=Path,default=Path('build/evaluation.json'))
    parser.add_argument('--course',default='全部课程'); parser.add_argument('--strict',action='store_true')
    args=parser.parse_args()
    tutor=Tutor(load_settings()|{'course':args.course,'strict_sources':args.strict})
    rows=[]; buckets=defaultdict(lambda:{'count':0,'correct':0})
    for line in args.dataset.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip(): continue
        item=json.loads(line); image=None
        if item.get('image'): image=(args.dataset.parent/item['image']).read_bytes()
        result=tutor.answer(item.get('question',''),image,lambda _:None,lambda _:None,mode=item.get('mode','auto'))
        expected=item['expected']; expected=expected if isinstance(expected,list) else [expected]
        correct=normalize(result['answer']) in [normalize(v) for v in expected]
        bucket=buckets[result['confidence']]; bucket['count']+=1; bucket['correct']+=int(correct)
        rows.append({'id':item.get('id',len(rows)+1),'answer':result['answer'],'correct':correct,
                     'self_confidence':result['confidence'],'stats':result['stats']})
        print(f'{rows[-1]["id"]}: {"PASS" if correct else "FAIL"}',flush=True)
    report={'samples':len(rows),'correct':sum(r['correct'] for r in rows),'confidence_buckets':dict(buckets),
        'note':'Exact-match scoring; tiny or unrepresentative sets do not establish true accuracy. Self-confidence is uncalibrated.',
        'results':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'{report["correct"]}/{report["samples"]}; report: {args.output}')


if __name__=='__main__': main()
