"""
scripts/start_dev.py — convenience script to start the backend in dev mode.
Run from the project root: python scripts/start_dev.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
BACKEND = ROOT / "backend"


def main():
    print("🚀 Starting NexaCloud backend in development mode…")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--reload",
            "--host", "0.0.0.0",
            "--port", "8000",
        ],
        cwd=BACKEND,
        check=True,
    )


if __name__ == "__main__":
    main()
