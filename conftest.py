"""Put the archived scripts on the path so their unit tests keep running."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "archive"))
