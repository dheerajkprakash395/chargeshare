"""Application entry point.

Run locally:
    python app.py

Or with the Flask CLI:
    flask --app app run --debug
"""
from chargeshare import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
