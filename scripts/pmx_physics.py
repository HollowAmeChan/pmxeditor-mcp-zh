"""Launch the local PMX fitting CLI while preserving the caller's working directory."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pmx_physics.__main__ import main

if __name__=="__main__":
    raise SystemExit(main())
