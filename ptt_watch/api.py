import asyncio
import html
import json
from typing import Dict, List
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.responses import FileResponse

from .app import run_once,run_nonStop

from .config import (
    CONFIG_PATH,
    DEFAULT_STATE,
    STATE_PATH,
    init_files,
    is_admin_password_configured,
    load_json,
    save_json,
    verify_admin_password,
)
from .line import (
    find_user_by_manage_token,
    save_keywords_by_manage_token,
    verify_line_signature,
    find_token_by_userId,
    ensure_user_rule,
)

from fastapi.staticfiles import StaticFiles

app = FastAPI(title="PTT Watcher")
watcher_task: asyncio.Task | None = None
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.on_event("startup")
async def startup() -> None:
    global watcher_task
    init_files()
    config = load_json(CONFIG_PATH, {})
    if config.get("watcher_enabled", True):
        watcher_task = asyncio.create_task(watch_loop())


@app.on_event("shutdown")
async def shutdown() -> None:
    if watcher_task:
        watcher_task.cancel()


async def watch_loop() -> None:
    while True:
        config = load_json(CONFIG_PATH, {})
        state = load_json(STATE_PATH, {"seen_post_ids": []})
        interval = float(config.get("interval_minutes", 5))
        if interval <= 0:
            interval = 5
        try:
            state = await asyncio.to_thread(run_nonStop, config, state)
            save_json(STATE_PATH, state)
        except Exception as exc:
            print(f"[ERROR] background watcher failed: {exc}")
        await asyncio.sleep(interval * 60)

#正常否
@app.get("/health")  
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/watch/run-once")
async def run_watch_once(request: Request) -> Dict[str, str]:
    await require_admin_password(request)
    await asyncio.to_thread(run_watch_once_sync)
    return {"status": "ok"}


@app.post("/watch/clear-state")
async def clear_state(request: Request) -> Dict[str, str]:
    await require_admin_password(request)
    clear_state_sync()
    return {"status": "ok"}


@app.post("/line/webhook")
async def line_webhook(request: Request) -> Response:
    raw_body = await request.body()
    config = load_json(CONFIG_PATH, {})
    line = config.get("notify", {}).get("line", {})
    channel_secret = line.get("channel_secret", "").strip()
    signature = request.headers.get("X-Line-Signature", "")

    if channel_secret and not verify_line_signature(raw_body, signature, channel_secret):
        raise HTTPException(status_code=401, detail="Invalid LINE signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    #前端傳入
    body = json.loads(raw_body)
    print(body)
    event = body["events"][0]
    user_id = event["source"]["userId"]
    print(user_id)
    msg = event.get("message", {})
    print(f"ignore message type: {msg.get('type')}")


    text = msg.get("text", "").strip()
    if text == "重新執行":
      run_once(config,user_id)    #重新跑一次

    return Response("OK", media_type="text/plain")

#網頁打進來
@app.get("/dashboard")
def dashboard():
    return FileResponse("templates/dashboard.html")

#進入關鍵字新增修改刪除
@app.get("/manage/{token}/keywords", response_class=HTMLResponse)
def keyword_page(token: str) -> str:
    user = find_user_by_manage_token(token)
    if user is None:
        raise HTTPException(status_code=404, detail="Invalid management link")
    return render_keyword_page(token, user)

@app.get("/api/liff-login")
def liff_login(user_id: str,user_name: str):

    user = find_token_by_userId(user_id)

    if user is None:
       ensure_user_rule(user_id,user_name)  #新增第一筆資料
       user = find_token_by_userId(user_id)
       
    token = user.get("manage_token")

    return {
        "redirect": f"/manage/{token}/keywords"
    }

@app.post("/manage/{token}/keywords")
async def update_keywords(token: str, request: Request) -> RedirectResponse:
    user = find_user_by_manage_token(token)
    if user is None:
        raise HTTPException(status_code=404, detail="Invalid management link")

    raw_form = (await request.body()).decode("utf-8")
    form = parse_qs(raw_form, keep_blank_values=True)
    action = first(form, "action")
    keywords = user.get("keywords", [])

    if action == "add":
        keyword = first(form, "keyword").strip()
        if keyword and keyword not in keywords:
            keywords.append(keyword)
    elif action == "delete":
        index = to_int(first(form, "index"), -1)
        if 0 <= index < len(keywords):
            keywords.pop(index)
    elif action == "update":
        index = to_int(first(form, "index"), -1)
        keyword = first(form, "keyword").strip()
        if 0 <= index < len(keywords) and keyword:
            keywords[index] = keyword

    config = load_json(CONFIG_PATH, {})

    save_keywords_by_manage_token(token, keywords)
    return RedirectResponse(url=f"/manage/{token}/keywords", status_code=303)


@app.get("/api/manage/{token}/keywords")
def list_keywords(token: str) -> JSONResponse:
    user = find_user_by_manage_token(token)
    if user is None:
        raise HTTPException(status_code=404, detail="Invalid management link")
    return JSONResponse({"name": user.get("name", ""), "keywords": user.get("keywords", [])})


@app.post("/admin/public-base-url")
async def set_public_base_url(request: Request) -> Dict[str, str]:
    raw_form = (await request.body()).decode("utf-8")
    form = parse_qs(raw_form, keep_blank_values=True)
    require_admin_password_value(first(form, "admin_password") or request.headers.get("X-Admin-Password", ""))
    public_base_url = first(form, "public_base_url").strip().rstrip("/")
    config = load_json(CONFIG_PATH, {})
    config["public_base_url"] = public_base_url
    save_json(CONFIG_PATH, config)
    return {"public_base_url": public_base_url}


def first(form: Dict[str, List[str]], key: str, default: str = "") -> str:
    values = form.get(key)
    if not values:
        return default
    return values[0]


def to_int(value: str, default: int) -> int:
    try:
        return int(value)
    except ValueError:
        return default


async def require_admin_password(request: Request) -> None:
    password = request.headers.get("X-Admin-Password", "")
    if not password:
        raw_form = (await request.body()).decode("utf-8")
        form = parse_qs(raw_form, keep_blank_values=True)
        password = first(form, "admin_password")
    require_admin_password_value(password)


def require_admin_password_value(password: str) -> None:
    config = load_json(CONFIG_PATH, {})
    if not is_admin_password_configured(config):
        raise HTTPException(status_code=403, detail="Admin password is not configured")
    if not verify_admin_password(password, config):
        raise HTTPException(status_code=401, detail="Invalid admin password")



def render_keyword_page(token: str, user: Dict) -> str:
    name = html.escape(user.get("name", ""))
    keywords = user.get("keywords", [])

    rows = "\n".join(
        render_keyword_row(idx, keyword)
        for idx, keyword in enumerate(keywords)
    )

    empty = """
    <div class="empty-card">
      請輸入需通知的關鍵字
    </div>
    """ if not keywords else rows

    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>關鍵字管理</title>

<style>
* {{
  box-sizing: border-box;
}}

body {{
  margin: 0;
  background: #f4f6f8;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  color: #1f2937;
}}

main {{
  width: min(760px, calc(100% - 32px));
  margin: 40px auto;
}}

h1 {{
  font-size: 28px;
  margin: 0;
}}

.subtle {{
  color: #6b7280;
  margin-top: 6px;
  margin-bottom: 24px;
}}

.section {{
  margin-bottom: 26px;
}}

.section-title {{
  font-size: 18px;
  font-weight: 700;
  margin-bottom: 12px;
}}

/* ====== card ====== */
.panel {{
  background: white;
  border-radius: 14px;
  padding: 18px;
  box-shadow: 0 2px 10px rgba(0,0,0,0.05);
}}

/* ====== add form ====== */
.add-form {{
  display: flex;
  gap: 10px;
}}

input {{
  height: 42px;
  border: 1px solid #d1d5db;
  border-radius: 10px;
  padding: 0 12px;
  font-size: 15px;
  width: 100%;
  outline: none;
}}

button {{
  border: none;
  border-radius: 10px;
  height: 42px;
  padding: 0 16px;
  cursor: pointer;
  font-size: 14px;
  transition: 0.15s;
}}

button:hover {{
  transform: translateY(-1px);
}}

/* ====== buttons ====== */
.primary {{
  background: #2563eb;
  color: white;
}}

.secondary {{
  background: #e5e7eb;
  color: #111827;
}}

.danger {{
  background: #fee2e2;
  color: #b91c1c;
}}

/* ====== list ====== */
.keyword-list {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}

/* ====== keyword card（重點）====== */

.keyword-form {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}}

/* 左邊（編號 + input） */
.keyword-left {{
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
}}

/* input 變小重點 */
.keyword-input {{
  flex: 0.6;   /* 🔥 原本是 1，現在縮小 */
  max-width: 260px;
  height: 36px;
}}

/* 右邊按鈕 */
.keyword-actions {{
  display: flex;
  gap: 8px;
  align-items: center;
}}

.keyword-item {{
  background: white;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  padding: 14px;
  box-shadow: 0 1px 6px rgba(0,0,0,0.04);
}}

.keyword-header {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}}

.keyword-title {{
  font-weight: 700;
  color: #374151;
}}

/* edit row */
.keyword-form {{
  display: flex;
  gap: 10px;
}}

.keyword-input {{
  flex: 1;
}}

/* actions */
.delete-btn {{
  background: #fff1f2;
  color: #be123c;
  height: 34px;
  padding: 0 10px;
  border-radius: 8px;
  font-size: 13px;
}}

.save-btn {{
  background: #2563eb;
  color: white;
}}

/* empty */
.empty-card {{
  padding: 22px;
  text-align: center;
  color: #6b7280;
  border: 1px dashed #cbd5e1;
  border-radius: 12px;
  background: #fafafa;
}}

@media (max-width: 520px) {{
  .add-form,
  .keyword-form {{
    flex-direction: column;
  }}

  button {{
    width: 100%;
  }}
}}
</style>

</head>

<body>

<main>

  <h1>關鍵字管理</h1>
  <p class="subtle">{name}</p>

  <!-- 新增區 -->
  <section class="section">
    <div class="section-title">新增關鍵字</div>

    <div class="panel">
      <form class="add-form" method="post" action="/manage/{html.escape(token)}/keywords">
        <input type="hidden" name="action" value="add">

        <input name="keyword" placeholder="例如：五月天" autocomplete="off">

        <button class="primary" type="submit">新增</button>
      </form>
    </div>
  </section>

  <!-- 列表區 -->
  <section class="section">
    <div class="section-title">已追蹤關鍵字</div>

    <div class="keyword-list">
      {empty}
    </div>
  </section>

</main>

</body>
</html>
"""

def render_keyword_row(index: int, keyword: str) -> str:
    safe_keyword = html.escape(keyword)

    return f"""
    <div class="keyword-item">

      <form class="keyword-form" method="post">

        <div class="keyword-left">
          <div class="keyword-title">#{index + 1}</div>

          <input type="hidden" name="action" value="update">
          <input type="hidden" name="index" value="{index}">

          <input class="keyword-input" name="keyword" value="{safe_keyword}">
        </div>

        <div class="keyword-actions">

          <button class="save-btn" type="submit">
            儲存
          </button>
      </form>

      <form method="post">
          <input type="hidden" name="action" value="delete">
          <input type="hidden" name="index" value="{index}">

          <button class="delete-btn" type="submit">
            刪除
          </button>
      </form>

        </div>

    </div>
    """

def clear_state_sync() -> None:
    save_json(STATE_PATH, DEFAULT_STATE)


def run_watch_once_sync() -> None:
    config = load_json(CONFIG_PATH, {})
    state = load_json(STATE_PATH, {"seen_post_ids": []})
    state = run_nonStop(config, state)
    save_json(STATE_PATH, state)
