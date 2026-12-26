"""Start the community editor: python run.py"""

import os

from dotenv import load_dotenv

load_dotenv()

from config import Config  # noqa: E402  (must follow load_dotenv)
from editor import create_app  # noqa: E402

app = create_app(Config)

if __name__ == "__main__":
    # The editor has no sign-in, so it only listens on this computer.
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5055")), debug=os.getenv("FLASK_DEBUG") == "1")
