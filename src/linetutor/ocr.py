"""Fast local OCR, used for retrieval only when a course library needs a query."""
from collections import OrderedDict
import hashlib
import io
import threading
from PIL import Image, ImageOps

_engine=None
_lock=threading.Lock()
_cache=OrderedDict()


def warmup_ocr():
    """Initialize CPU sessions before the first course-backed screenshot arrives."""
    from PIL import ImageDraw
    image=Image.new('RGB',(320,80),'white')
    ImageDraw.Draw(image).text((15,20),'Local OCR ready',fill='black')
    out=io.BytesIO(); image.save(out,format='PNG'); ocr_image(out.getvalue())


def image_bytes(data,max_edge=1536):
    with Image.open(io.BytesIO(data)) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        image.thumbnail((max_edge,max_edge))
        out=io.BytesIO(); image.save(out,format='PNG',compress_level=2)
    return out.getvalue()


def ocr_image(data):
    global _engine
    if isinstance(data,(str,bytes)) and isinstance(data,str):
        from pathlib import Path
        data=Path(data).read_bytes()
    key=hashlib.sha256(data).hexdigest()
    with _lock:
        if key in _cache:
            _cache.move_to_end(key); return _cache[key]
        if _engine is None:
            from pathlib import Path
            import tempfile
            import yaml
            import rapidocr_onnxruntime
            from rapidocr_onnxruntime import RapidOCR
            config=yaml.safe_load((Path(rapidocr_onnxruntime.__file__).parent/'config.yaml').read_text(encoding='utf-8'))
            # In 1.4.4, keyword thread overrides are overwritten by the default
            # global config. Supply a complete config to control all three sessions.
            for section in ('Global','Det','Cls','Rec'):
                config[section].update(intra_op_num_threads=4,inter_op_num_threads=1)
            # A minimum-side limit massively upscales wide, short screenshots.
            config['Det'].update(limit_side_len=960,limit_type='max')
            with tempfile.TemporaryDirectory(prefix='linetutor-ocr-') as directory:
                path=Path(directory)/'config.yaml'
                path.write_text(yaml.safe_dump(config),encoding='utf-8')
                _engine=RapidOCR(config_path=str(path))
        result,_=_engine(data)
        text='\n'.join(str(line[1]) for line in (result or []))
        _cache[key]=text
        while len(_cache)>4: _cache.popitem(last=False)
        return text
