"""Packaged GUI entry and explicit, opt-in model installation."""
import ctypes
import json
import logging
import os
import sys
from .paths import ROOT, DATA


def diagnose(destination):
    import io
    from pathlib import Path
    from PIL import Image,ImageDraw,ImageFont
    import pymupdf
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import qVersion
    from .ocr import ocr_image
    from .transport import validate_loopback
    from .widgets import SingleLineView
    app=QApplication.instance() or QApplication([])
    view=SingleLineView(); view.resize(500,30); view.setPlainText('第一行\n第二行\n第三行')
    assert view.lines==['第一行','第二行','第三行']
    image=Image.new('RGB',(800,160),'white'); draw=ImageDraw.Draw(image)
    font=None
    for fp in ('C:/Windows/Fonts/arial.ttf','/System/Library/Fonts/Supplemental/Arial.ttf','/System/Library/Fonts/Helvetica.ttc','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        if Path(fp).is_file():
            try: font=ImageFont.truetype(fp,30); break
            except Exception: pass
    if font is None:
        try: font=ImageFont.load_default(size=30)
        except TypeError: font=ImageFont.load_default()
    draw.text((20,40),'3x + 5 = 20. Find x.',fill='black',font=font)
    buffer=io.BytesIO(); image.save(buffer,format='PNG')
    text=ocr_image(buffer.getvalue()); assert '20' in text
    with pymupdf.open() as pdf:
        page=pdf.new_page(); page.insert_text((50,60),'Local PDF check')
        assert 'Local PDF' in page.get_text(); assert page.get_pixmap().width>0
    try: validate_loopback('https://example.com')
    except ValueError: blocked=True
    else: blocked=False
    assert blocked
    from .library import Library
    documents=Library().documents()
    Path(destination).write_text(json.dumps({'ok':True,'frozen':bool(getattr(sys,'frozen',False)),
        'root':str(ROOT),'resolved_root':str(ROOT.resolve()),
        'documents':len(documents),'missing_originals':sum(not Path(row['path']).is_file() for row in documents),
        'qt':qVersion(),'ocr':text,'pdf':pymupdf.__version__,
        'single_line_rows':len(view.lines),'public_endpoint_blocked':blocked},ensure_ascii=False,indent=2),encoding='utf-8')


def run():
    try:
        os.chdir(ROOT)
        if '--diagnose' in sys.argv:
            diagnose(sys.argv[sys.argv.index('--diagnose')+1]); return 0
        if '--download-models' in sys.argv:
            if sys.stdout is None: sys.stdout=(DATA/'model-worker.log').open('a',encoding='utf-8')
            if sys.stderr is None: sys.stderr=sys.stdout
            from .download_models import install
            target_model=None
            if '--model' in sys.argv:
                idx=sys.argv.index('--model')
                if idx+1<len(sys.argv): target_model=sys.argv[idx+1]
            install(target_model); return 0
        from .service import ensure_service
        from .app import main
        # This starts a local process only. Model downloads never start implicitly.
        try: ensure_service()
        except RuntimeError: pass  # The interface remains available to show setup instructions.
        return main()
    except Exception as exc:
        logging.basicConfig(filename=DATA/'startup.log',level=logging.ERROR,encoding='utf-8')
        logging.exception('Startup failed')
        if '--diagnose' not in sys.argv and sys.platform=='win32':
            ctypes.windll.user32.MessageBoxW(0,'暂时无法打开应用，请稍后重试。','澄言',0x10)
        return 1


if __name__=='__main__': sys.exit(run())
