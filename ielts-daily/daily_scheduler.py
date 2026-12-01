"""Run listener and daily 09:00 Tehran scheduler in one always-on process."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ielts_daily.__main__ import main  # noqa: E402

if __name__ == "__main__":
    os.environ["DAILY_DELIVERY_MODE"] = "server"
    main(["listen", *sys.argv[1:]])
