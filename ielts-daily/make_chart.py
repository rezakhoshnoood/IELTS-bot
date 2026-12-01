"""Generate a complete offline sample, chart and profile logo."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ielts_daily.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main(["preview", *sys.argv[1:]])
