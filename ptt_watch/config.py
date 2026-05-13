import json
import os
import hashlib
import hmac
import secrets
from typing import Any, Dict


PTT_URL = "https://www.ptt.cc/bbs/Drama-Ticket/index.html"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(BASE_DIR, "state.json")
USER_RULES_PATH = os.path.join(BASE_DIR, "user_rules.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    "interval_minutes": 5,
    "public_base_url": "",
    "fetch_pages": 1,
    "exclude_pinned": True,
    "watcher_enabled": True,
    "admin_password_salt": "",
    "admin_password_hash": "",
    "keywords": [],
    "notify": {
        "enabled": False,
        "line": {
            "channel_access_token": "",
            "to_user_id": "",
            "channel_secret": "",
        },
    },
}
DEFAULT_STATE = {"seen_post_ids": []}


def load_json(path: str, default: Dict[str, Any]) -> Dict[str, Any]:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, data: Dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def init_files() -> None:
    if not os.path.exists(CONFIG_PATH):
        save_json(CONFIG_PATH, DEFAULT_CONFIG)
        print(f"Created default config: {CONFIG_PATH}")
    if not os.path.exists(STATE_PATH):
        save_json(STATE_PATH, DEFAULT_STATE)
        print(f"Created default state: {STATE_PATH}")
    if not os.path.exists(USER_RULES_PATH):
        save_json(USER_RULES_PATH, {"users": []})
        print(f"Created default user rules: {USER_RULES_PATH}")


def set_admin_password(password: str) -> None:
    password = password.strip()
    if not password:
        raise ValueError("admin password is required")

    config = load_json(CONFIG_PATH, DEFAULT_CONFIG)
    salt = secrets.token_hex(16)
    config["admin_password_salt"] = salt
    config["admin_password_hash"] = hash_admin_password(password, salt)
    save_json(CONFIG_PATH, config)


def is_admin_password_configured(config: Dict[str, Any]) -> bool:
    return bool(config.get("admin_password_salt", "") and config.get("admin_password_hash", ""))


def verify_admin_password(password: str, config: Dict[str, Any]) -> bool:
    salt = str(config.get("admin_password_salt", ""))
    expected = str(config.get("admin_password_hash", ""))
    if not salt or not expected:
        return False
    actual = hash_admin_password(password.strip(), salt)
    return hmac.compare_digest(actual, expected)


def hash_admin_password(password: str, salt: str) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return digest.hex()
