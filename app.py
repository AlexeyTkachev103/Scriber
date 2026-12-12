"""Run Scriber locally or serve it with Gunicorn as app:app."""
import os

from scriber import create_app
from scriber.settings import load_settings

load_settings()
app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8782")), debug=False)
