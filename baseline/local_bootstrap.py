"""Started with -I -S -B, before venv site or third-party imports."""
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from baseline.runtime_integrity import require_runtime,VENV
require_runtime()
site=VENV/'lib/python3.14/site-packages'
if site.is_symlink() or not site.is_dir():raise ValueError('unsafe site-packages')
sys.path.append(str(site))
from baseline.adapters.model_worker import main
main()
