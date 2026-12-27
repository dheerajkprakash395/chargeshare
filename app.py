"""Application entry point.

Run locally:
    python app.py

Or with the Flask CLI:
    flask --app app run --debug

On Vercel this file is the function entrypoint. Vercel's Python runtime loads
it by absolute path from /var/task without necessarily putting that folder on
sys.path, so add the project root explicitly before importing the package.
"""
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from chargeshare import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
