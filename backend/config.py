"""Loads .env secrets only. All other config lives in the settings DB table."""
import os
from dotenv import load_dotenv

load_dotenv()


def read_secret(name: str, default: str = "") -> str:
    """The secret `name` from the environment: the content of the file `<name>_FILE` names
    (a Docker or systemd secret, a file a secret manager writes), else the variable `name`.

    The file wins, because compose always sets some of the variables. A file that is named but
    cannot be read, or is empty, is an error and never a silent fall back to another credential.
    Neither the value nor the file's path is ever logged; callers report "configured" at most.
    Read on every call, so a rotated file is picked up where the caller asks each time (the LLM
    keys); the constants below are read once, at startup."""
    path = os.getenv(f"{name}_FILE", "").strip()
    if not path:
        return os.getenv(name, default)
    try:
        with open(path, encoding="utf-8") as fh:
            value = fh.read().strip()
    except (OSError, UnicodeDecodeError) as e:
        raise RuntimeError(f"The file named by {name}_FILE cannot be read ({type(e).__name__})") from None
    if not value:
        raise RuntimeError(f"The file named by {name}_FILE is empty")
    return value


TELEGRAM_BOT_TOKEN = read_secret("TELEGRAM_BOT_TOKEN")
GMAIL_CLIENT_ID = os.getenv("GMAIL_CLIENT_ID", "")
GMAIL_CLIENT_SECRET = read_secret("GMAIL_CLIENT_SECRET")
GMAIL_REFRESH_TOKEN = read_secret("GMAIL_REFRESH_TOKEN")
DATABASE_URL = read_secret("DATABASE_URL", "postgresql://jobnavigator:password@db:5432/jobnavigator")
# Empty default = no auth on first run; a shipped sentinel key would be a security hole and
# breaks the documented blank-key first sign-in.
INITIAL_API_KEY = read_secret("INITIAL_API_KEY")
