import base64
import hashlib
import hmac
import json
import secrets
from typing import Callable, Dict, List, Optional

import requests

from .config import (
    CONFIG_PATH,
    USER_RULES_PATH,
    is_admin_password_configured,
    load_json,
    save_json,
    verify_admin_password,
)


LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"
HELP_TEXT = (
    "可用指令：\n"
    "管理關鍵字\n"
    "查詢關鍵字\n"
    "新增關鍵字 <關鍵字>\n"
    "刪除關鍵字 <關鍵字>\n"
    "修改關鍵字 <舊關鍵字> <新關鍵字>"
)
ADMIN_HELP_TEXT = (
    "管理指令：\n"
    "立即執行 <管理密碼>\n"
    "清空紀錄 <管理密碼>\n"
    "清空並執行 <管理密碼>"
)


#指定人
def load_user_rule(user_id=None):
    data = load_json(USER_RULES_PATH, {"users": []})

    users = data.get("users", [])

    if user_id is None:
        return users

    return next((u for u in users if u["user_id"] == user_id), None)
    
#所有人
def load_user_rules() -> List[Dict]:
    data = load_json(USER_RULES_PATH, {"users": []})
    users = data.get("users", [])
    if not isinstance(users, list):
        return []

    normalized_users = []
    for user in users:
        if not isinstance(user, dict):
            continue
        name = str(user.get("name", "")).strip()
        user_id = str(user.get("user_id", "")).strip()
        keywords = user.get("keywords", [])
        if not isinstance(keywords, list):
            keywords = []
        keywords = [k.strip() for k in keywords if isinstance(k, str) and k.strip()]
        manage_token = str(user.get("manage_token", "")).strip()
        if not name:
            continue
        normalized_users.append(
            {"name": name, "user_id": user_id, "keywords": keywords, "manage_token": manage_token}
        )
    return normalized_users


def save_user_rules(users: List[Dict]) -> None:
    save_json(USER_RULES_PATH, {"users": users})


def new_manage_token() -> str:
    return secrets.token_urlsafe(24)


def normalize_user(user: Dict) -> Dict:
    name = str(user.get("name", "")).strip()
    user_id = str(user.get("user_id", "")).strip()
    keywords = user.get("keywords", [])
    if not isinstance(keywords, list):
        keywords = []
    keywords = [k.strip() for k in keywords if isinstance(k, str) and k.strip()]
    manage_token = str(user.get("manage_token", "")).strip()
    return {
        "name": name,
        "user_id": user_id,
        "keywords": keywords,
        "manage_token": manage_token,
    }


def ensure_user_rule(user_id: str, display_name: str = "") -> Dict:
    user_id = user_id.strip()
    if not user_id:
        return {}

    users = load_user_rules()
    for user in users:
        if user.get("user_id", "").strip() == user_id:
            changed = False
            if display_name and not user.get("name", "").strip():
                user["name"] = display_name.strip()
                changed = True
            if not user.get("manage_token", "").strip():
                user["manage_token"] = new_manage_token()
                changed = True
            if changed:
                save_user_rules(users)
            return user

    safe_name = display_name.strip() if display_name.strip() else f"user_{user_id[-6:]}"
    new_user = {"name": safe_name, "user_id": user_id, "keywords": [], "manage_token": new_manage_token()}
    users.append(new_user)
    save_user_rules(users)
    return new_user


def sync_user_rules_with_line_users() -> None:
    users = load_user_rules()
    changed = False

    for user in users:
        if not user.get("manage_token", "").strip():
            user["manage_token"] = new_manage_token()
            changed = True

    if changed:
        save_user_rules(users)


def find_user_by_manage_token(token: str) -> Optional[Dict]:
    token = token.strip()
    if not token:
        return None
    for user in load_user_rules():
        if user.get("manage_token", "").strip() == token:
            return normalize_user(user)
    return None

def find_token_by_userId(userId: str) -> Optional[Dict]:
    userId = userId.strip()
    if not userId:
        return None
    for user in load_user_rules():
        if user.get("user_id", "").strip() == userId:
            return normalize_user(user)
    return None

def save_keywords_by_manage_token(token: str, keywords: List[str]) -> Optional[Dict]:
    token = token.strip()
    users = load_user_rules()
    cleaned = []
    for keyword in keywords:
        keyword = keyword.strip()
        if keyword and keyword not in cleaned:
            cleaned.append(keyword)

    for user in users:
        if user.get("manage_token", "").strip() == token:
            user["keywords"] = cleaned
            save_user_rules(users)
            return normalize_user(user)
    return None



def reply_via_line_bot(reply_token: str, text: str, token: str) -> bool:
    if not reply_token or not token:
        return False

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    payload = {"replyToken": reply_token, "messages": [{"type": "text", "text": text}]}
    try:
        resp = requests.post(LINE_REPLY_URL, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        return True
    except requests.RequestException as exc:
        print(f"[WARN] LINE reply failed: {exc}")
        return False


def notify_via_line_to_user(title: str, message: str, token: str, user_id: str) -> bool:
    if not token or not user_id:
        return False

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    text = f"{title}\n{message}"
    payload = {"to": user_id, "messages": [{"type": "text", "text": text}]}
    try:
        resp = requests.post(LINE_PUSH_URL, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        return True
    except requests.RequestException as exc:
        print(f"[WARN] LINE notify failed for user_id={user_id}: {exc}")
        return False




def send_to_matched_users(title: str, message: str, token: str, users: List[Dict]) -> None:
    for user in users:
        user_id = user.get("user_id", "").strip()
        user_name = user.get("name", "").strip()
        if not user_id:
            print(f"[WARN] Skip notify for {user_name}: missing user_id in user_rules.json")
            continue
        notify_via_line_to_user(title, message, token, user_id)


def handle_user_keyword_command(user_id: str, message_text: str) -> str:
    ensure_user_rule(user_id)
    users = load_user_rules()
    target: Optional[Dict] = None
    for user in users:
        if user.get("user_id", "").strip() == user_id:
            target = user
            break

    if target is None:
        return "User setup failed. Please try again later."

    text = message_text.strip()
    parts = text.split()
    if not parts or text.lower() in ("help", "commands", "說明"):
        return HELP_TEXT

    command = parts[0].lower()
    subject = parts[1].lower() if len(parts) > 1 else ""

    if text.lower() in ("list keywords", "查詢關鍵字", "關鍵字"):
        keywords = target.get("keywords", [])
        if not keywords:
            return "目前還沒有設定關鍵字。"
        lines = [f"{idx}. {kw}" for idx, kw in enumerate(keywords, start=1)]
        return "你的關鍵字：\n" + "\n".join(lines)

    is_add = (len(parts) >= 3 and command == "add" and subject == "keyword") or (
        len(parts) >= 2 and parts[0] == "新增關鍵字"
    )
    if is_add:
        keyword = " ".join(parts[2:]).strip() if command == "add" else " ".join(parts[1:]).strip()
        if not keyword:
            return "用法：新增關鍵字 <關鍵字>"
        keywords = target.get("keywords", [])
        if keyword in keywords:
            return f"關鍵字已存在：{keyword}"
        keywords.append(keyword)
        target["keywords"] = keywords
        save_user_rules(users)
        return f"已新增關鍵字：{keyword}"

    is_remove = (len(parts) >= 3 and command == "remove" and subject == "keyword") or (
        len(parts) >= 2 and parts[0] in ("刪除關鍵字", "移除關鍵字")
    )
    if is_remove:
        keyword = " ".join(parts[2:]).strip() if command == "remove" else " ".join(parts[1:]).strip()
        if not keyword:
            return "用法：刪除關鍵字 <關鍵字>"
        keywords = target.get("keywords", [])
        if keyword not in keywords:
            return f"找不到關鍵字：{keyword}"
        keywords.remove(keyword)
        target["keywords"] = keywords
        save_user_rules(users)
        return f"已刪除關鍵字：{keyword}"

    is_replace = (len(parts) >= 4 and command == "replace" and subject == "keyword") or (
        len(parts) >= 3 and parts[0] == "修改關鍵字"
    )
    if is_replace:
        old_keyword = parts[2].strip() if command == "replace" else parts[1].strip()
        new_keyword = " ".join(parts[3:]).strip() if command == "replace" else " ".join(parts[2:]).strip()
        if not old_keyword or not new_keyword:
            return "用法：修改關鍵字 <舊關鍵字> <新關鍵字>"
        keywords = target.get("keywords", [])
        if old_keyword not in keywords:
            return f"找不到關鍵字：{old_keyword}"
        if new_keyword in keywords:
            return f"關鍵字已存在：{new_keyword}"
        idx = keywords.index(old_keyword)
        keywords[idx] = new_keyword
        target["keywords"] = keywords
        save_user_rules(users)
        return f"已修改關鍵字：{old_keyword} -> {new_keyword}"

    return HELP_TEXT


def verify_line_signature(raw_body: bytes, signature: str, channel_secret: str) -> bool:
    expected = base64.b64encode(
        hmac.new(channel_secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    ).decode("utf-8")
    return hmac.compare_digest(expected, signature)


def handle_admin_command(
    text: str,
    run_now: Optional[Callable[[], None]] = None,
    clear_state: Optional[Callable[[], None]] = None,
) -> Optional[str]:
    parts = text.strip().split()
    if not parts:
        return None

    action = parts[0]
    if action in ("管理說明", "系統管理"):
        return ADMIN_HELP_TEXT

    if action not in ("立即執行", "清空紀錄", "清空並執行"):
        return None

    config = load_json(CONFIG_PATH, {})
    if not is_admin_password_configured(config):
        return "尚未設定管理密碼，請先在主機執行 set-admin-password。"

    if len(parts) < 2:
        return f"請輸入管理密碼。\n{ADMIN_HELP_TEXT}"

    password = parts[1]
    if not verify_admin_password(password, config):
        return "管理密碼錯誤。"

    if action == "立即執行":
        if run_now is None:
            return "目前無法立即執行，請確認服務已用 FastAPI 啟動。"
        run_now()
        return "已立即執行一次監控。"

    if action == "清空紀錄":
        if clear_state is None:
            return "目前無法清空紀錄，請確認服務已用 FastAPI 啟動。"
        clear_state()
        return "已清空 state.json 的已讀紀錄。"

    if action == "清空並執行":
        if clear_state is None or run_now is None:
            return "目前無法執行管理動作，請確認服務已用 FastAPI 啟動。"
        clear_state()
        run_now()
        return "已清空紀錄，並立即執行一次監控。"

    return None
