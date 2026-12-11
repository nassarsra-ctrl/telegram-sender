import asyncio
import os
import tempfile
import secrets
import shutil
from pathlib import Path
from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl import functions
from telethon.tl.functions.messages import ImportChatInviteRequest
from fastapi import FastAPI, UploadFile, File, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
import uvicorn
from dotenv import load_dotenv

load_dotenv()
API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

app = FastAPI(title="Telegram Admin")

SESSIONS_DIR = Path("sessions")
SESSIONS_DIR.mkdir(exist_ok=True)

sessions_tokens = {}

def get_sessions():
    return sorted([f.stem for f in SESSIONS_DIR.glob("*.session") if not f.name.endswith(".session-journal")])

def check_auth(request: Request):
    token = request.cookies.get("auth_token")
    return token in sessions_tokens

LOGIN_HTML = """
<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Admin Login</title>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family: system-ui, -apple-system, sans-serif; background:#0a0a12; min-height:100vh; display:flex; align-items:center; justify-content:center; color:#fff; padding:20px; }
.box { background:#161622; border-radius:24px; padding:40px 32px; width:100%; max-width:380px; text-align:center; border:1px solid #222; }
h1 { font-size:26px; margin-bottom:8px; }
p { color:#888; margin-bottom:28px; }
input { width:100%; padding:14px; border-radius:14px; border:1px solid #2a2a3a; background:#0e0e16; color:#fff; font-size:16px; margin:8px 0; }
button { width:100%; padding:14px; background:#2d8cff; border:none; border-radius:14px; color:#fff; font-weight:600; font-size:16px; margin-top:12px; cursor:pointer; }
.error { color:#ff5555; margin-top:12px; }
</style>
</head>
<body>
<div class="box">
  <h1>⚡ Admin</h1>
  <p>Login</p>
  <form method="post" action="/login">
    <input type="password" name="password" placeholder="Passwort" required>
    <button type="submit">Einloggen</button>
  </form>
  ERROR_PLACEHOLDER
</div>
</body>
</html>
"""

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Admin Panel</title>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family: system-ui, -apple-system, sans-serif; background:#0e0e14; color:#eee; min-height:100vh; }
.header { background: linear-gradient(135deg, #1a1a2e, #16213e); padding:16px; display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #2a2a3e; position:sticky; top:0; z-index:100; }
.header h1 { font-size:18px; font-weight:700; }
.logout { background:#ef4444; color:#fff; padding:6px 12px; border-radius:10px; text-decoration:none; font-size:13px; font-weight:600; }
.status { background:#161622; padding:12px 16px; border-bottom:1px solid #1e1e28; }
.badge { padding:6px 12px; border-radius:20px; font-weight:600; font-size:13px; background:#065f46; color:#6ee7b7; display:inline-block; }
.container { max-width:520px; margin:0 auto; padding:12px; }
.card { background:#1a1a24; border-radius:16px; padding:16px; margin-bottom:12px; border:1px solid #2a2a3a; }
.card h3 { font-size:16px; margin-bottom:12px; color:#60a5fa; }
input, textarea { width:100%; padding:12px; border-radius:12px; border:1px solid #333; background:#0e0e16; color:#fff; font-size:14px; margin:6px 0; }
textarea { min-height:80px; resize:vertical; }
button { width:100%; padding:12px; background:#3b82f6; border:none; border-radius:12px; color:#fff; font-weight:600; font-size:14px; cursor:pointer; margin-top:8px; }
button.secondary { background:#374151; }
button.danger { background:#ef4444; }
button.success { background:#10b981; }
.accounts { display:flex; flex-wrap:wrap; gap:6px; margin:8px 0; }
.chip { background:#252536; padding:6px 10px; border-radius:20px; font-size:13px; display:flex; align-items:center; gap:6px; }
.chip input { width:auto; margin:0; }
.log { background:#0e0e16; border-radius:12px; padding:12px; max-height:250px; overflow-y:auto; font-size:12px; font-family:monospace; }
.log .success { color:#4ade80; }
.log .error { color:#f87171; }
.log .info { color:#60a5fa; }
.session-item { display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid #2a2a3a; }
.session-item button { width:auto; padding:6px 10px; font-size:12px; }
</style>
</head>
<body>
<div class="header">
  <h1>⚡ Admin Panel</h1>
  <a href="/logout" class="logout">Logout</a>
</div>
<div class="status">
  <div class="badge" id="accountCount">0 Accounts</div>
</div>
<div class="container">

  <div class="card">
    <h3>👤 Konten</h3>
    <div id="sessionList"></div>
    <form id="uploadForm" style="margin-top:12px;">
      <input type="file" id="sessionFile" accept=".session">
      <button type="submit">Session hochladen</button>
    </form>
  </div>

  <div class="card">
    <h3>📤 An alle Chats senden</h3>
    <button type="button" class="secondary" onclick="toggleAccounts('sendAllAccounts')">Accounts anzeigen</button>
    <div class="accounts" id="sendAllAccounts" style="display:none; margin-top:8px;"></div>
    <textarea id="sendAllText" placeholder="Nachricht..."></textarea>
    <input type="file" id="sendAllFile" accept="image/*,video/*">
    <input type="text" id="sendAllEmoji" placeholder="Emoji (optional)">
    <button onclick="sendAll()">Senden</button>
  </div>

  <div class="card">
    <h3>✏️ Bio ändern</h3>
    <button type="button" class="secondary" onclick="toggleAccounts('bioAccounts')">Accounts anzeigen</button>
    <div class="accounts" id="bioAccounts" style="display:none; margin-top:8px;"></div>
    <input type="text" id="bioText" placeholder="Neue Bio">
    <button onclick="changeBio()">Bio ändern</button>
  </div>

  <div class="card">
    <h3>➕ Gruppe beitreten</h3>
    <button type="button" class="secondary" onclick="toggleAccounts('joinAccounts')">Accounts anzeigen</button>
    <div class="accounts" id="joinAccounts" style="display:none; margin-top:8px;"></div>
    <input type="text" id="joinLink" placeholder="Invite-Link oder @username">
    <button class="success" onclick="joinGroup()">Joinen</button>
  </div>

  <div class="card">
    <h3>📋 Log</h3>
    <div class="log" id="log">Bereit...</div>
  </div>

</div>
<script>
function toggleAccounts(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = (el.style.display === 'none' || el.style.display === '') ? 'flex' : 'none';
}
function log(msg, type='info') {
  const el = document.getElementById('log');
  el.innerHTML = `<div class="${type}">${new Date().toLocaleTimeString()} - ${msg}</div>` + el.innerHTML;
}
async function loadSessions() {
  const res = await fetch('/sessions');
  const data = await res.json();
  const sessions = data.sessions || [];
  document.getElementById('accountCount').textContent = sessions.length + ' Accounts';
  const list = document.getElementById('sessionList');
  list.innerHTML = sessions.map(s => `<div class="session-item"><span>${s}</span><button class="danger" onclick="deleteSession('${s}')">Löschen</button></div>`).join('') || '<p style="color:#666;">Keine</p>';
  const chips = sessions.map(s => `<label class="chip"><input type="checkbox" value="${s}" checked> ${s}</label>`).join('');
  ['sendAllAccounts','joinAccounts','bioAccounts'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = chips || '<span style="color:#666;">Keine</span>';
  });
}
async function deleteSession(name) {
  if (!confirm('Löschen?')) return;
  const res = await fetch('/session/delete', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name})});
  const data = await res.json();
  if (data.ok) { log(name + ' gelöscht', 'success'); loadSessions(); }
  else log(data.error || 'Fehler', 'error');
}
document.getElementById('uploadForm').onsubmit = async (e) => {
  e.preventDefault();
  const file = document.getElementById('sessionFile').files[0];
  if (!file) return alert('Datei auswählen');
  const form = new FormData();
  form.append('file', file);
  log('Lade hoch...', 'info');
  const res = await fetch('/session/upload', {method:'POST', body:form});
  const data = await res.json();
  if (data.ok) { log('Hochgeladen: ' + data.name, 'success'); document.getElementById('sessionFile').value = ''; loadSessions(); }
  else log(data.error || 'Fehler', 'error');
};
function getChecked(id) {
  return [...document.querySelectorAll(`#${id} input:checked`)].map(i => i.value);
}
async function sendAll() {
  const accounts = getChecked('sendAllAccounts');
  const text = document.getElementById('sendAllText').value;
  const emoji = document.getElementById('sendAllEmoji').value;
  const file = document.getElementById('sendAllFile').files[0];
  if (!accounts.length) return alert('Accounts auswählen');
  const form = new FormData();
  accounts.forEach(a => form.append('accounts', a));
  form.append('text', text);
  form.append('emoji', emoji);
  if (file) form.append('file', file);
  log('Sende mit ' + accounts.length + ' Accounts...', 'info');
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 180000);
    const res = await fetch('/send', {method:'POST', body:form, signal: controller.signal});
    clearTimeout(timeout);
    const data = await res.json();
    (data.results || []).forEach(r => log(r.message, r.ok ? 'success' : 'error'));
  } catch(e) {
    if (e.name === 'AbortError') log('Timeout', 'error');
    else log('Fehler: ' + e.message, 'error');
  }
}
async function changeBio() {
  const accounts = getChecked('bioAccounts');
  const bio = document.getElementById('bioText').value.trim();
  if (!accounts.length) return alert('Accounts auswählen');
  if (!bio) return alert('Bio eingeben');
  log('Ändere Bio bei ' + accounts.length + ' Accounts...', 'info');
  try {
    const res = await fetch('/bio', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({accounts, bio})});
    const data = await res.json();
    (data.results || []).forEach(r => log(r.message, r.ok ? 'success' : 'error'));
  } catch(e) {
    log('Fehler: ' + e.message, 'error');
  }
}
async function joinGroup() {
  const accounts = getChecked('joinAccounts');
  const link = document.getElementById('joinLink').value.trim();
  if (!accounts.length) return alert('Accounts auswählen');
  if (!link) return alert('Link eingeben');
  log('Joine mit ' + accounts.length + ' Accounts...', 'info');
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 120000);
    const res = await fetch('/join', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({accounts, link}), signal: controller.signal});
    clearTimeout(timeout);
    const data = await res.json();
    (data.results || []).forEach(r => log(r.message, r.ok ? 'success' : 'error'));
  } catch(e) {
    if (e.name === 'AbortError') log('Timeout', 'error');
    else log('Fehler: ' + e.message, 'error');
  }
}
loadSessions();
</script>
</body>
</html>
"""

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    if not check_auth(request):
        return RedirectResponse("/login")
    return HTMLResponse(DASHBOARD_HTML)

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = ""):
    if check_auth(request):
        return RedirectResponse("/")
    html = LOGIN_HTML.replace("ERROR_PLACEHOLDER", f'<div class="error">{error}</div>' if error else "")
    return HTMLResponse(html)

@app.post("/login")
async def login(password: str = Form(...)):
    if password == ADMIN_PASSWORD:
        token = secrets.token_urlsafe(32)
        sessions_tokens[token] = True
        response = RedirectResponse("/", status_code=303)
        response.set_cookie("auth_token", token, httponly=True, max_age=86400*7)
        return response
    return RedirectResponse("/login?error=Falsches Passwort", status_code=303)

@app.get("/logout")
async def logout(request: Request):
    token = request.cookies.get("auth_token")
    if token in sessions_tokens:
        sessions_tokens.pop(token, None)
    response = RedirectResponse("/login")
    response.delete_cookie("auth_token")
    return response

@app.get("/sessions")
async def sessions(request: Request):
    if not check_auth(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return {"sessions": get_sessions()}

@app.post("/session/upload")
async def upload_session(request: Request, file: UploadFile = File(...)):
    if not check_auth(request):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    if not file.filename.endswith(".session"):
        return {"ok": False, "error": "Nur .session Dateien"}
    name = Path(file.filename).stem
    dest = SESSIONS_DIR / f"{name}.session"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"ok": True, "name": name}

@app.post("/session/delete-all")
async def delete_all_sessions(request: Request):
    if not check_auth(request):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    count = 0
    for f in SESSIONS_DIR.glob("*.session"):
        if not f.name.endswith(".session-journal"):
            f.unlink()
            count += 1
    return {"ok": True, "count": count}

@app.post("/session/delete")
async def delete_session(request: Request):
    if not check_auth(request):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    data = await request.json()
    name = data.get("name", "")
    path = SESSIONS_DIR / f"{name}.session"
    if path.exists():
        path.unlink()
        return {"ok": True}
    return {"ok": False, "error": "Nicht gefunden"}

@app.post("/send")
async def send(request: Request):
    if not check_auth(request):
        return JSONResponse({"results": [{"ok": False, "message": "unauthorized"}]}, status_code=401)
    form = await request.form()
    accounts = form.getlist("accounts")
    text = form.get("text", "")
    emoji = form.get("emoji", "")
    file = form.get("file")
    temp_path = None
    if file and hasattr(file, 'filename') and file.filename:
        temp_path = tempfile.mktemp(suffix=Path(file.filename).suffix)
        with open(temp_path, "wb") as f:
            f.write(await file.read())
    results = []
    full_text = (emoji + " " + text).strip() if emoji else text
    for session_name in accounts:
        try:
            client = TelegramClient(str(SESSIONS_DIR / session_name), API_ID, API_HASH)
            await client.start()
            me = await client.get_me()
            name = me.first_name or session_name
            async for dialog in client.iter_dialogs():
                try:
                    if temp_path:
                        is_video = temp_path.lower().endswith(('.mp4', '.mov', '.avi', '.mkv', '.webm'))
                        await client.send_file(dialog.id, temp_path, caption=full_text or None, supports_streaming=is_video, force_document=False)
                    elif full_text:
                        await client.send_message(dialog.id, full_text)
                    results.append({"ok": True, "message": f"[{name}] → {dialog.name}"})
                except Exception as e:
                    results.append({"ok": False, "message": f"[{name}] → {dialog.name}: {str(e)[:40]}"})
            await client.disconnect()
            await asyncio.sleep(1)
        except Exception as e:
            results.append({"ok": False, "message": f"[{session_name}] {str(e)[:50]}"})
    if temp_path and os.path.exists(temp_path):
        os.remove(temp_path)
    return {"results": results}

@app.post("/bio")
async def change_bio(request: Request):
    if not check_auth(request):
        return JSONResponse({"results": [{"ok": False, "message": "unauthorized"}]}, status_code=401)
    data = await request.json()
    accounts = data.get("accounts", [])
    bio = data.get("bio", "").strip()
    if not accounts:
        return {"results": [{"ok": False, "message": "Keine Accounts"}]}
    if not bio:
        return {"results": [{"ok": False, "message": "Keine Bio"}]}
    results = []
    for session_name in accounts:
        try:
            client = TelegramClient(str(SESSIONS_DIR / session_name), API_ID, API_HASH)
            await client.start()
            me = await client.get_me()
            name = me.first_name or session_name
            await client(functions.account.UpdateProfileRequest(about=bio))
            results.append({"ok": True, "message": f"[{name}] Bio geändert"})
            await client.disconnect()
        except Exception as e:
            results.append({"ok": False, "message": f"[{session_name}] {str(e)[:50]}"})
    return {"results": results}

@app.post("/join")
async def join_group(request: Request):
    if not check_auth(request):
        return JSONResponse({"results": [{"ok": False, "message": "unauthorized"}]}, status_code=401)
    data = await request.json()
    accounts = data.get("accounts", [])
    link = data.get("link", "").strip()
    if not accounts:
        return {"results": [{"ok": False, "message": "Keine Accounts"}]}
    if not link:
        return {"results": [{"ok": False, "message": "Kein Link"}]}
    results = []
    for session_name in accounts:
        try:
            client = TelegramClient(str(SESSIONS_DIR / session_name), API_ID, API_HASH)
            await client.start()
            me = await client.get_me()
            name = me.first_name or session_name
            if "/+" in link or "joinchat" in link or link.startswith("+"):
                hash_part = link.split("/")[-1].replace("+", "")
                await client(ImportChatInviteRequest(hash_part))
            else:
                clean = link.replace("https://t.me/", "").replace("@", "").strip()
                await client(JoinChannelRequest(clean))
            results.append({"ok": True, "message": f"[{name}] beigetreten"})
            await client.disconnect()
        except Exception as e:
            results.append({"ok": False, "message": f"[{session_name}] {str(e)[:50]}"})
    return {"results": results}

if __name__ == "__main__":
    print("Starte auf http://0.0.0.0:8000")
    print(f"Passwort: {ADMIN_PASSWORD}")
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
