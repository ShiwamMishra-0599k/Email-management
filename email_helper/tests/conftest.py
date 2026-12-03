import os
import sys
from pathlib import Path

# Tests always run without AI, so they are free, fast and give the same answer every time.
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
