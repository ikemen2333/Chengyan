from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
from linetutor.windows_entry import run
if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(run())
