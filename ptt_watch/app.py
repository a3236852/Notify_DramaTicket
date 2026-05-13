import argparse
import time
from datetime import datetime
from typing import Dict

from .config import CONFIG_PATH, PTT_URL, STATE_PATH, init_files, load_json, save_json, set_admin_password
from .line import (
    load_user_rules,
    send_to_matched_users,
    save_user_rules,
    sync_user_rules_with_line_users,
    load_user_rule,
    notify_via_line_to_user
)
from .ptt import fetch_posts, keyword_match


def run_nonStop(config: Dict, state: Dict) -> Dict:
    fetch_pages = int(config.get("fetch_pages", 1) or 1)                #頁數
    exclude_pinned = bool(config.get("exclude_pinned", True))           #排除公告
    posts = fetch_posts(fetch_pages=fetch_pages, exclude_pinned=exclude_pinned)     #抓取PTT資料

    seen_ids = set(state.get("seen_post_ids", []))
    keywords = config.get("keywords", [])
    notify = config.get("notify", {})
    line = notify.get("line", {})
    token = line.get("channel_access_token", "").strip()
    sync_user_rules_with_line_users() #Token抓取

    user_rules = load_user_rules() 
    new_hits = []

    for post in posts:
        if post["id"] in seen_ids:      #到上次比對的地方直接結束
            break
        seen_ids.add(post["id"])

        is_global_hit = keyword_match(post["title"], keywords)
        matched_users = [
            user
            for user in user_rules
            if user.get("keywords", []) and keyword_match(post["title"], user.get("keywords", []))
        ]
        if is_global_hit or matched_users:
            new_hits.append(
                {
                    "post": post,
                    "is_global_hit": is_global_hit,
                    "matched_users": matched_users,
                }
            )

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if new_hits:
        print(f"[{timestamp}] New matches: {len(new_hits)}")
    else:
        print(f"[{timestamp}] No new matches.")

    for hit in new_hits:
        post = hit["post"]
        text = f"{post['title']}\n{post['url']}"
        print(text)
        if hit["matched_users"]:
            names = [u.get("name", "") for u in hit["matched_users"] if u.get("name", "")]
            print(f"Matched users: {', '.join(names)}")
        print("-" * 50)

        if notify.get("enabled", False) and token:
            send_to_matched_users("PTT Drama-Ticket", text, token, hit["matched_users"])
        elif notify.get("enabled", False):
            print("[WARN] notify enabled but LINE channel_access_token is empty.")

    state["seen_post_ids"] = list(seen_ids)[-5000:] 
    return state



def run_once(config: Dict,userId : str) -> None:
    fetch_pages = int(config.get("fetch_pages", 1) or 1)                #頁數
    exclude_pinned = bool(config.get("exclude_pinned", True))           #排除公告
    posts = fetch_posts(fetch_pages=fetch_pages, exclude_pinned=exclude_pinned)     #抓取PTT資料

    keywords = config.get("keywords", [])
    notify = config.get("notify", {})
    line = notify.get("line", {})
    token = line.get("channel_access_token", "").strip()
    sync_user_rules_with_line_users() 

    user_rule = load_user_rule(userId) 
    new_hits = []

    for post in posts:
        title = post["title"]
        is_global_hit = keyword_match(post["title"], keywords)
        matched_users = []


        if user_rule and keyword_match(title, user_rule["keywords"]):
            matched_users.append(user_rule)

        if is_global_hit or matched_users:
            new_hits.append({
                "post": post,
                "is_global_hit": is_global_hit,
                "matched_users": matched_users,
            })

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if new_hits:
        print(f"[{timestamp}] New matches: {len(new_hits)}")
    else:
        print(f"[{timestamp}] No new matches.")
        if notify.get("enabled", False) and token:
            notify_via_line_to_user(
                "PTT Drama-Ticket",
                "無新比對資料",
                token,
                user_rule["user_id"]
            )

    for hit in new_hits:
        post = hit["post"]
        text = f"{post['title']}\n{post['url']}"
        print(text)
        if hit["matched_users"]:
            names = [
                u.get("name", "")
                for u in hit["matched_users"]
                if u.get("name", "")
            ]

            print(f"Matched users: {', '.join(names)}")

        print("-" * 50)

        if notify.get("enabled", False) and token:
            send_to_matched_users(
                "PTT Drama-Ticket",
                text,
                token,
                hit["matched_users"]
            )



def cmd_run() -> None:
    init_files()            #沒資料預設檔案
    config = load_json(CONFIG_PATH, {})
    state = load_json(STATE_PATH, {"seen_post_ids": []})

    interval = float(config.get("interval_minutes", 2))
    if interval <= 0:
        raise ValueError("interval_minutes must be > 0")

    print(f"Watching: {PTT_URL}")
    print(f"Polling interval: {interval} minutes")
    print(f"Keywords: {config.get('keywords', [])}")

    while True:
        try:
            state = run_nonStop(config, state)
            save_json(STATE_PATH, state)
        except Exception as exc:
            print(f"[ERROR] {exc}")
        time.sleep(interval * 60)  #設定多久重新執行一次


def cmd_keywords(action: str, keyword: str = "", new_keyword: str = "") -> None:
    init_files()
    config = load_json(CONFIG_PATH, {})
    keywords = config.get("keywords", [])

    if action == "list":
        print("Current keywords:")
        for i, kw in enumerate(keywords, start=1):
            print(f"{i}. {kw}")
        return

    if action == "replace":
        if not keyword.strip() or not new_keyword.strip():
            raise ValueError("replace requires old and new keyword")
        if keyword not in keywords:
            print(f"Keyword not found: {keyword}")
            return
        if new_keyword in keywords:
            print(f"Keyword already exists: {new_keyword}")
            return
        idx = keywords.index(keyword)
        keywords[idx] = new_keyword
        config["keywords"] = keywords
        save_json(CONFIG_PATH, config)
        print(f"Replaced keyword: {keyword} -> {new_keyword}")
        return

    if not keyword.strip():
        raise ValueError("keyword text is required for add/remove")

    if action == "add":
        if keyword in keywords:
            print(f"Keyword already exists: {keyword}")
        else:
            keywords.append(keyword)
            config["keywords"] = keywords
            save_json(CONFIG_PATH, config)
            print(f"Added keyword: {keyword}")
    elif action == "remove":
        if keyword not in keywords:
            print(f"Keyword not found: {keyword}")
        else:
            keywords.remove(keyword)
            config["keywords"] = keywords
            save_json(CONFIG_PATH, config)
            print(f"Removed keyword: {keyword}")


def cmd_set_interval(minutes: float) -> None:
    if minutes <= 0:
        raise ValueError("interval must be > 0")
    init_files()
    config = load_json(CONFIG_PATH, {})
    config["interval_minutes"] = minutes
    save_json(CONFIG_PATH, config)
    print(f"Set interval to {minutes} minutes.")


def cmd_enable_notify(enabled: bool) -> None:
    init_files()
    config = load_json(CONFIG_PATH, {})
    notify = config.setdefault("notify", {})
    notify["enabled"] = enabled
    config["notify"] = notify
    save_json(CONFIG_PATH, config)
    print(f"Notify enabled: {enabled}")


def cmd_set_line(channel_access_token: str, to_user_id: str = "") -> None:
    if not channel_access_token.strip():
        raise ValueError("channel_access_token is required")
    init_files()
    config = load_json(CONFIG_PATH, {})
    notify = config.setdefault("notify", {})
    line = notify.setdefault("line", {})
    line["channel_access_token"] = channel_access_token.strip()
    line["to_user_id"] = to_user_id.strip() if to_user_id else ""
    notify["line"] = line
    config["notify"] = notify
    save_json(CONFIG_PATH, config)
    print("LINE Bot settings updated.")


def cmd_set_line_secret(channel_secret: str) -> None:
    if not channel_secret.strip():
        raise ValueError("channel_secret is required")
    init_files()
    config = load_json(CONFIG_PATH, {})
    notify = config.setdefault("notify", {})
    line = notify.setdefault("line", {})
    line["channel_secret"] = channel_secret.strip()
    notify["line"] = line
    config["notify"] = notify
    save_json(CONFIG_PATH, config)
    print("LINE channel_secret updated.")


def cmd_set_public_url(public_base_url: str) -> None:
    init_files()
    config = load_json(CONFIG_PATH, {})
    config["public_base_url"] = public_base_url.strip().rstrip("/")
    save_json(CONFIG_PATH, config)
    print(f"Set public_base_url to: {config['public_base_url']}")


def cmd_set_admin_password(password: str) -> None:
    init_files()
    set_admin_password(password)
    print("Admin password updated.")



def cmd_user_rules(action: str, name: str = "", value: str = "") -> None:
    init_files()
    sync_user_rules_with_line_users()
    users = load_user_rules()

    if action == "list":
        if not users:
            print("No user rules yet.")
            return
        print("Current user rules:")
        for idx, user in enumerate(users, start=1):
            n = user.get("name", "")
            uid = user.get("user_id", "")
            kws = user.get("keywords", [])
            print(f"{idx}. name={n}, user_id={uid or '(empty)'}, keywords={kws}")
        return

    if not name.strip():
        raise ValueError("name is required")

    target = None
    for user in users:
        if user.get("name", "") == name:
            target = user
            break

    if action == "add":
        if target is not None:
            print(f"user already exists: {name}")
            return
        users.append({"name": name, "user_id": "", "keywords": []})
        save_user_rules(users)
        print(f"Added user rule: {name}")
        return

    if target is None:
        print(f"user not found: {name}")
        return

    if action == "remove":
        users = [u for u in users if u.get("name", "") != name]
        save_user_rules(users)
        print(f"Removed user rule: {name}")
        return

    if not value.strip():
        raise ValueError("value is required for this action")

    if action == "set-userid":
        target["user_id"] = value.strip()
        save_user_rules(users)
        print(f"Updated user_id for {name}")
        return

    if action == "add-keyword":
        kws = target.get("keywords", [])
        if value in kws:
            print(f"keyword already exists for {name}: {value}")
            return
        kws.append(value)
        target["keywords"] = kws
        save_user_rules(users)
        print(f"Added keyword for {name}: {value}")
        return

    if action == "remove-keyword":
        kws = target.get("keywords", [])
        if value not in kws:
            print(f"keyword not found for {name}: {value}")
            return
        kws.remove(value)
        target["keywords"] = kws
        save_user_rules(users)
        print(f"Removed keyword for {name}: {value}")


def cmd_serve(host: str, port: int) -> None:
    import uvicorn

    uvicorn.run("ptt_watcher:app", host=host, port=port, reload=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PTT Drama-Ticket watcher")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="start polling loop")

    p_kw = sub.add_parser("keywords", help="manage keywords")
    p_kw.add_argument("action", choices=["list", "add", "remove", "replace"])
    p_kw.add_argument("keyword", nargs="?", default="")
    p_kw.add_argument("new_keyword", nargs="?", default="")

    p_interval = sub.add_parser("set-interval", help="set polling interval (>0)")
    p_interval.add_argument("minutes", type=float)

    p_notify = sub.add_parser("notify", help="enable/disable LINE notification")
    p_notify.add_argument("state", choices=["on", "off"])

    p_line = sub.add_parser("set-line", help="set LINE channel_access_token and to_user_id")
    p_line.add_argument("channel_access_token")
    p_line.add_argument("to_user_id", nargs="?", default="")

    p_secret = sub.add_parser("set-line-secret", help="set LINE channel_secret for webhook verify")
    p_secret.add_argument("channel_secret")

    p_public_url = sub.add_parser("set-public-url", help="set public base URL for LINE keyword page")
    p_public_url.add_argument("public_base_url")

    p_admin_password = sub.add_parser("set-admin-password", help="set password for LINE admin commands")
    p_admin_password.add_argument("password")

    p_webhook = sub.add_parser("webhook", help="run FastAPI webhook server")
    p_webhook.add_argument("port", nargs="?", type=int, default=8000)

    p_serve = sub.add_parser("serve", help="run FastAPI server")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8000)

    sub.add_parser("test-line", help="send a LINE test message")

    p_user_rules = sub.add_parser("user-rules", help="manage per-user keyword rules")
    p_user_rules.add_argument(
        "action",
        choices=["list", "add", "remove", "set-userid", "add-keyword", "remove-keyword"],
    )
    p_user_rules.add_argument("name", nargs="?", default="")
    p_user_rules.add_argument("value", nargs="?", default="")

    return parser


def main() -> None:
    parser = build_parser()         #制定參數規則
    args = parser.parse_args()      #檢查參數是否存在

    if args.command == "run":
        cmd_run()
    elif args.command == "keywords":
        cmd_keywords(args.action, args.keyword, args.new_keyword)
    elif args.command == "set-interval":
        cmd_set_interval(args.minutes)
    elif args.command == "notify":
        cmd_enable_notify(args.state == "on")
    elif args.command == "set-line":
        cmd_set_line(args.channel_access_token, args.to_user_id)
    elif args.command == "set-line-secret":
        cmd_set_line_secret(args.channel_secret)
    elif args.command == "set-public-url":
        cmd_set_public_url(args.public_base_url)
    elif args.command == "set-admin-password":
        cmd_set_admin_password(args.password)
    elif args.command == "webhook":
        cmd_serve("0.0.0.0", args.port)
    elif args.command == "serve":
        cmd_serve(args.host, args.port)
    elif args.command == "user-rules":
        cmd_user_rules(args.action, args.name, args.value)
