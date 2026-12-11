"""Энгийн самбар: users хүснэгтэд байгаа хүн нэвтэрч, ноорог постуудыг харна."""

import json
import os
import re
import secrets
import tempfile
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import wraps

import bcrypt
import requests
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for

# dashboard/.env эсвэл төслийн үндсэн хавтасны .env (аль нь байгааг нь)
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SECRET_KEY"]

app = Flask(__name__)
# Сервер дээр SECRET_KEY-г заавал орчны хувьсагчид өгнө: сервер хэд хэдэн процесс зэрэг
# ажиллуулдаг тул бүгд ижил түлхүүртэй байх ёстой, эс бөгөөс нэвтэрсэн хүн санамсаргүй гарна.
# Компьютер дээр байхгүй бол санамсаргүй түлхүүр (самбар дахин асахад бүгд дахин нэвтэрнэ).
SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
app.secret_key = SECRET_KEY or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_NAME="tt_admin",
                  # SECRET_KEY өгсөн = сервер дээр (https) → күүкиг зөвхөн https-ээр илгээнэ
                  SESSION_COOKIE_SECURE=bool(SECRET_KEY),
                  MAX_CONTENT_LENGTH=5 * 1024 * 1024)  # оруулах файл 5 MB-аас ихгүй


def client_ip():
    """Хэрэглэгчийн жинхэнэ IP. Сервер дээр хүсэлт прокси дамжиж ирдэг тул
    X-Forwarded-For-ын хамгийн сүүлийн утгыг (прокси өөрөө нэмсэн) авна."""
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd.strip():
        return fwd.split(",")[-1].strip()
    return request.remote_addr or "?"

EMAIL_RE = re.compile(r"^[^@\s'\"<>;]+@[^@\s'\"<>;]+\.[a-z]{2,}$")
DIGITS_RE = re.compile(r"^[0-9]+$")

# Нууц үг таах оролдлогоос хамгаалах: 10 минутад 5-аас олон буруу оролдлого хийвэл түр хаана
MAX_ATTEMPTS, WINDOW_SEC = 5, 600
failed_logins = defaultdict(deque)


def too_many_attempts(key):
    q = failed_logins[key]
    while q and q[0] < time.time() - WINDOW_SEC:
        q.popleft()
    return len(q) >= MAX_ATTEMPTS


# Хоосон хэрэглэгчид ч гэсэн нууц үг шалгах хугацаа ижил байлгах (хэн бүртгэлтэйг таахаас сэргийлнэ)
DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt())


def supabase_request(method, table, params=None, data=None, prefer=None):
    """Supabase руу хүсэлт илгээнэ. Өөрчилсөн/нэмсэн/устгасан мөрүүдийг буцаана."""
    headers = {"apikey": SUPABASE_KEY, "Prefer": ",".join(filter(None, ["return=representation", prefer]))}
    if not SUPABASE_KEY.startswith("sb_"):  # хуучин төрлийн түлхүүр
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    r = requests.request(method, f"{SUPABASE_URL}/rest/v1/{table}", headers=headers,
                         params=params, json=data, timeout=10)
    r.raise_for_status()
    return r.json() if r.content else []


def supabase_get(table, params):
    return supabase_request("GET", table, params)


def supabase_patch(table, params, data):
    return supabase_request("PATCH", table, params, data)


def csrf_token():
    """Маягт бүрт нууц тэмдэг — өөр сайтаас товч дарагдахаас хамгаална."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "email" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()[:200]
        password = request.form.get("password", "")[:200]
        ip = client_ip()
        if too_many_attempts(ip):
            error = "Олон удаа буруу оролдсон тул 10 минут хүлээгээд дахин оролдоно уу."
            return render_template("login.html", error=error), 429
        # Хэлбэр нь буруу имэйлээр Supabase руу хандахгүй
        valid = bool(EMAIL_RE.match(email))
        rows = supabase_get("users", {"select": "email,password_hash", "email": f"eq.{email}"}) if valid else []
        stored = rows[0]["password_hash"].encode() if rows else DUMMY_HASH
        ok = bcrypt.checkpw(password.encode(), stored)
        if rows and ok:
            failed_logins.pop(ip, None)
            session.clear()
            session["email"] = rows[0]["email"]
            return redirect(url_for("drafts"))
        failed_logins[ip].append(time.time())
        error = "И-мэйл эсвэл нууц үг буруу байна."
    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


DRAFT_COLS = "id,title,body,platform,status,created_at"
PLAN_COLS = "content_id,publish_date,format,visual_idea"


def plan_columns_ready():
    """Төлөвлөгөөний шинэ баганууд Supabase дээр нэмэгдсэн эсэх."""
    try:
        supabase_get("content_drafts", {"select": PLAN_COLS, "limit": "1"})
        return True
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 400:
            return False
        raise


@app.route("/")
@login_required
def drafts():
    ready = plan_columns_ready()
    if ready:
        rows = supabase_get("content_drafts", {"select": f"{DRAFT_COLS},{PLAN_COLS}",
                                               "order": "publish_date.asc.nullslast,created_at.desc"})
    else:
        rows = supabase_get("content_drafts", {"select": DRAFT_COLS, "order": "created_at.desc"})
    return render_template("drafts.html", drafts=rows, plan_ready=ready)


# ---------------------------------------------------------
# Контент төлөвлөгөө (Excel) оруулах
# ---------------------------------------------------------

# Excel-ийн баганын нэр → хүснэгтийн багана (англи, монгол аль алиныг таньна)
PLAN_HEADERS = {
    "content_id": "content_id", "дугаар": "content_id", "id": "content_id",
    "publish_date": "publish_date", "огноо": "publish_date", "date": "publish_date",
    "platform": "platform", "платформ": "platform",
    "format": "format", "хэлбэр": "format",
    "topic": "title", "сэдэв": "title",
    "objective_key_message": "body", "key_message": "body", "гол санаа": "body",
    "visual_concept": "visual_idea", "зургийн санаа": "visual_idea",
}
PLAN_LABELS = {"content_id": "Дугаар", "publish_date": "Огноо", "platform": "Платформ", "format": "Хэлбэр",
               "title": "Сэдэв", "body": "Гол санаа", "visual_idea": "Зургийн санаа"}
PLAN_MAXLEN = {"content_id": 60, "platform": 100, "format": 60, "title": 300, "body": 5000, "visual_idea": 10000}
MAX_PLAN_ROWS = 1000
PENDING_TTL = 30 * 60


def parse_date(v):
    if v is None or v == "":
        return None
    if hasattr(v, "date") and callable(v.date):   # datetime
        return v.date().isoformat()
    if hasattr(v, "isoformat"):                    # date
        return v.isoformat()
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%Y.%m.%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(s)


def parse_plan(file):
    """Excel-ийг уншина. (мөрүүд, алдаанууд, файл доторх давхардал)-ыг буцаана."""
    import openpyxl
    from zipfile import BadZipFile
    try:
        wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
    except (BadZipFile, KeyError, OSError, ValueError):
        return None, ["Файлыг уншиж чадсангүй. .xlsx өргөтгөлтэй Excel файл сонгоно уу."], 0

    # «content_id / Дугаар» болон «topic / Сэдэв» баганатай хуудсыг хайна
    for ws in wb.worksheets:
        rows_iter = ws.iter_rows(values_only=True)
        header_row = 0
        for header in rows_iter:
            header_row += 1
            names = [str(h).strip().lower() if h is not None else "" for h in header]
            cols = {PLAN_HEADERS[n]: i for i, n in enumerate(names) if n in PLAN_HEADERS}
            if "content_id" in cols and "title" in cols:
                break
        else:
            continue
        break
    else:
        wb.close()
        return None, ["Excel-ээс «content_id» (Дугаар) болон «topic» (Сэдэв) баганыг олсонгүй."], 0

    rows, errors, seen, dup_in_file = [], [], set(), 0
    for n, raw in enumerate(rows_iter, start=header_row + 1):   # n = Excel дээрх мөрийн дугаар
        if n - header_row > MAX_PLAN_ROWS:
            errors.append(f"Нэг удаад {MAX_PLAN_ROWS}-аас олон мөр оруулах боломжгүй.")
            break
        if not raw or all(v is None or str(v).strip() == "" for v in raw):
            continue
        get = lambda key: raw[cols[key]] if key in cols and cols[key] < len(raw) else None
        row = {}
        for key in ("content_id", "platform", "format", "title", "body", "visual_idea"):
            v = get(key)
            row[key] = str(v).strip() if v is not None and str(v).strip() else None
        try:
            row["publish_date"] = parse_date(get("publish_date"))
        except ValueError as e:
            errors.append(f"{n}-р мөр: огноо «{e}» буруу байна.")
            continue
        if not row["content_id"] or not row["title"]:
            errors.append(f"{n}-р мөр: дугаар эсвэл сэдэв хоосон байна.")
            continue
        too_long = [PLAN_LABELS[k] for k, m in PLAN_MAXLEN.items() if row[k] and len(row[k]) > m]
        if too_long:
            errors.append(f"{n}-р мөр: {', '.join(too_long)} хэт урт байна.")
            continue
        if row["content_id"] in seen:
            dup_in_file += 1
            continue
        seen.add(row["content_id"])
        row["status"] = "draft"
        rows.append(row)
    wb.close()
    return rows, errors, dup_in_file


def existing_content_ids():
    rows = supabase_get("content_drafts", {"select": "content_id", "content_id": "not.is.null"})
    return {r["content_id"] for r in rows}


# Батлахыг хүлээж буй оруулалтыг түр файлд хадгална. Сервер дээр хэд хэдэн процесс
# ажилладаг тул санах ойд (dict) хадгалвал «Батлах» өөр процесс дээр очиход олдохгүй.
PENDING_DIR = os.path.join(tempfile.gettempdir(), "tenger-imports")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def _pending_path(token):
    return os.path.join(PENDING_DIR, f"{token}.json")


def purge_pending():
    if not os.path.isdir(PENDING_DIR):
        return
    now = time.time()
    for name in os.listdir(PENDING_DIR):
        path = os.path.join(PENDING_DIR, name)
        try:
            if now - os.path.getmtime(path) > PENDING_TTL:
                os.remove(path)
        except OSError:
            pass


def pending_put(token, data):
    os.makedirs(PENDING_DIR, exist_ok=True)
    tmp = _pending_path(token) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _pending_path(token))


def pending_take(token):
    """Оруулалтыг авч устгана. Хоёр удаа дарсан ч зөвхөн нэг нь авна."""
    if not TOKEN_RE.match(token or ""):
        return None
    claimed = _pending_path(token) + f".{os.getpid()}.taken"
    try:
        os.replace(_pending_path(token), claimed)   # нэг л процесс амжина
    except OSError:
        return None
    try:
        if time.time() - os.path.getmtime(claimed) > PENDING_TTL:
            return None
        with open(claimed, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
    finally:
        try:
            os.remove(claimed)
        except OSError:
            pass


@app.route("/drafts/import", methods=["GET", "POST"])
@login_required
def import_plan():
    if not plan_columns_ready():
        return render_template("import.html", plan_ready=False)
    if request.method == "GET":
        return render_template("import.html", plan_ready=True)

    file = request.files.get("file")
    error = None
    if not check_csrf():
        error = "Хуудсаа дахин ачаалаад оролдоно уу."
    elif not file or not file.filename:
        error = "Excel файлаа сонгоно уу."
    elif not file.filename.lower().endswith(".xlsx"):
        error = "Зөвхөн .xlsx өргөтгөлтэй Excel файл оруулах боломжтой."
    if error:
        return render_template("import.html", plan_ready=True, error=error)

    rows, errors, dup_in_file = parse_plan(file.stream)
    if rows is None:
        return render_template("import.html", plan_ready=True, error=errors[0])

    existing = existing_content_ids()
    new_rows = [r for r in rows if r["content_id"] not in existing]
    already = [r for r in rows if r["content_id"] in existing]

    purge_pending()
    token = secrets.token_urlsafe(16)
    pending_put(token, {"email": session["email"], "rows": new_rows})
    return render_template("import_preview.html", token=token, filename=file.filename,
                           new_rows=new_rows, already=already, errors=errors, dup_in_file=dup_in_file)


@app.route("/drafts/import/confirm", methods=["POST"])
@login_required
def import_plan_confirm():
    token = request.form.get("token", "")
    pending = pending_take(token) if check_csrf() else None
    if not pending or pending.get("email") != session["email"]:
        flash("Оруулалтын хугацаа дууссан байна. Файлаа дахин сонгоно уу.", "error")
        return redirect(url_for("import_plan"))

    # Энэ хооронд өөр хүн оруулсан байж магадгүй тул дахин шалгана
    existing = existing_content_ids()
    rows = [r for r in pending["rows"] if r["content_id"] not in existing]
    added = []
    if rows:
        added = supabase_request("POST", "content_drafts", params={"on_conflict": "content_id"},
                                 data=rows, prefer="resolution=ignore-duplicates")
    skipped = len(pending["rows"]) - len(added)
    msg = f"{len(added)} пост «Хүлээгдэж буй» төлөвтэй нэмэгдлээ."
    if skipped:
        msg += f" {skipped} пост аль хэдийн байсан тул алгаслаа."
    flash(msg, "success" if added else "error")
    return redirect(url_for("drafts"))


DRAFT_ACTIONS = {"approve": ("ready", "Пост батлагдлаа."), "reject": ("rejected", "Пост татгалзагдлаа.")}


@app.route("/drafts/<uuid:draft_id>/status", methods=["POST"])
@login_required
def change_draft_status(draft_id):
    action = request.form.get("action")
    if request.form.get("csrf") != session.get("csrf") or action not in DRAFT_ACTIONS:
        flash("Үйлдэл амжилтгүй боллоо. Хуудсаа дахин ачаалаад оролдоно уу.", "error")
        return redirect(url_for("drafts"))

    new_status, message = DRAFT_ACTIONS[action]
    # Зөвхөн «Хүлээгдэж буй» постыг солино (хоёр хүн зэрэг дарвал давхар солигдохгүй)
    changed = supabase_patch(
        "content_drafts",
        {"id": f"eq.{draft_id}", "status": "eq.draft"},
        {"status": new_status, "updated_at": datetime.now(timezone.utc).isoformat()},
    )
    if changed:
        flash(message, "success")
    else:
        flash("Энэ постын төлөв аль хэдийн өөрчлөгдсөн байна.", "error")
    return redirect(url_for("drafts") + f"#draft-{draft_id}")


@app.route("/bookings")
@login_required
def bookings():
    rows = supabase_get("bookings", {
        "select": "customer_name,phone,email,service,booking_date,booking_time,status,note",
        "order": "booking_date.asc,booking_time.asc",
    })
    return render_template("bookings.html", bookings=rows)


@app.route("/facebook")
@login_required
def facebook():
    return render_template("coming_soon.html", page_name="Фэйсбүүк")


@app.route("/chat")
@login_required
def chat():
    return render_template("coming_soon.html", page_name="Чат")


# ---------------------------------------------------------
# Аялал, Ажилтан — нэмэх, засах, устгах, хайх
# Талбар бүрийн тайлбар: (нэр, гарчиг, төрөл, заавал эсэх, нэмэлт)
# ---------------------------------------------------------

TOUR_STATUS = {"active": "Идэвхтэй", "full": "Дүүрсэн", "closed": "Хаагдсан"}
STAFF_STATUS = {"active": "Ажиллаж буй", "leave": "Чөлөөтэй", "left": "Гарсан"}

CRUD = {
    "tours": {
        "title": "Аяллууд", "one": "аялал", "eyebrow": "Аялал",
        "sub": "Санал болгож буй бүх аялал. Шинээр нэмэх, засах, устгах боломжтой.",
        "order": "start_date.asc.nullslast,name.asc",
        "search": ["name", "destination", "description"],
        "search_hint": "Аяллын нэр, очих газраар хайх",
        "fields": [
            {"name": "name", "label": "Аяллын нэр", "type": "text", "required": True},
            {"name": "destination", "label": "Очих газар", "type": "text", "required": True},
            {"name": "start_date", "label": "Эхлэх огноо", "type": "date"},
            {"name": "duration_days", "label": "Хугацаа (өдөр)", "type": "int", "required": True, "min": 1, "max": 365},
            {"name": "price", "label": "Үнэ (₮)", "type": "money", "min": 0, "max": 2_000_000_000},
            {"name": "seats", "label": "Суудлын тоо", "type": "int", "min": 0, "max": 10_000},
            {"name": "status", "label": "Төлөв", "type": "select", "required": True, "options": TOUR_STATUS},
            {"name": "description", "label": "Тайлбар", "type": "textarea"},
        ],
        "columns": ["name", "destination", "start_date", "duration_days", "price", "seats", "status"],
    },
    "staff": {
        "title": "Ажилтнууд", "one": "ажилтан", "eyebrow": "Ажилтан",
        "sub": "Манай багийн бүх гишүүд. Шинээр нэмэх, засах, устгах боломжтой.",
        "order": "full_name.asc",
        "search": ["full_name", "position", "phone", "email"],
        "search_hint": "Нэр, албан тушаал, утас, и-мэйлээр хайх",
        "fields": [
            {"name": "full_name", "label": "Овог нэр", "type": "text", "required": True},
            {"name": "position", "label": "Албан тушаал", "type": "text", "required": True},
            {"name": "phone", "label": "Утас", "type": "text", "maxlen": 30},
            {"name": "email", "label": "И-мэйл", "type": "email"},
            {"name": "hired_date", "label": "Ажилд орсон огноо", "type": "date"},
            {"name": "status", "label": "Төлөв", "type": "select", "required": True, "options": STAFF_STATUS},
        ],
        "columns": ["full_name", "position", "phone", "email", "hired_date", "status"],
    },
}
TABLES = "any(tours,staff)"


def max_len(f):
    return f.get("maxlen", 2000 if f["type"] == "textarea" else 200)


app.jinja_env.globals["max_len"] = max_len


def check_csrf():
    return request.form.get("csrf") == session.get("csrf")


def read_form(cfg):
    """Маягтаас утгуудыг уншиж шалгана. (утгууд, алдаанууд)-ыг буцаана."""
    values, errors = {}, {}
    for f in cfg["fields"]:
        raw = request.form.get(f["name"], "").strip()
        values[f["name"]] = raw
        if not raw:
            if f.get("required"):
                errors[f["name"]] = "Энэ талбарыг бөглөнө үү."
            continue
        if f["type"] in ("int", "money"):
            digits = raw.replace(" ", "").replace(",", "").replace("₮", "")
            if not DIGITS_RE.match(digits):
                errors[f["name"]] = "Зөвхөн эерэг бүхэл тоо бичнэ үү."
            elif int(digits) < f.get("min", 0):
                errors[f["name"]] = f"{f['min']}-ээс багагүй тоо бичнэ үү."
            elif int(digits) > f.get("max", 2_000_000_000):
                errors[f["name"]] = f"{f.get('max', 2_000_000_000):,}-ээс ихгүй тоо бичнэ үү.".replace(",", " ")
        elif len(raw) > max_len(f):
            errors[f["name"]] = f"Хэт урт байна. {max_len(f)} тэмдэгтээс ихгүй бичнэ үү."
        elif f["type"] == "date":
            try:
                datetime.strptime(raw, "%Y-%m-%d")
            except ValueError:
                errors[f["name"]] = "Огноог зөв оруулна уу."
        elif f["type"] == "email" and not EMAIL_RE.match(raw.lower()):
            errors[f["name"]] = "И-мэйл хаягаа зөв бичнэ үү."
        elif f["type"] == "select" and raw not in f["options"]:
            errors[f["name"]] = "Жагсаалтаас сонгоно уу."
    return values, errors


def to_db(cfg, values):
    """Маягтын утгыг Supabase-д хадгалах хэлбэрт оруулна (хоосныг null болгоно)."""
    data = {}
    for f in cfg["fields"]:
        v = values[f["name"]]
        if not v:
            data[f["name"]] = None
        elif f["type"] in ("int", "money"):
            data[f["name"]] = int(v.replace(" ", "").replace(",", "").replace("₮", ""))
        else:
            data[f["name"]] = v
    return data


def search_filter(cfg, q):
    """Хайлтын үгийг аюулгүй болгоод Supabase-ийн «эсвэл» шүүлтүүр үүсгэнэ."""
    q = "".join(ch for ch in q if ch not in '*%"\\(),\';=<>')[:80].strip()
    if not q:
        return None
    return "(" + ",".join(f'{col}.ilike."*{q}*"' for col in cfg["search"]) + ")"


def get_row(table, row_id):
    rows = supabase_get(table, {"select": "*", "id": f"eq.{row_id}"})
    if not rows:
        flash("Ийм мөр олдсонгүй. Өөр хүн устгасан байж магадгүй.", "error")
    return rows[0] if rows else None


@app.route(f"/<{TABLES}:table>")
@login_required
def crud_list(table):
    cfg = CRUD[table]
    q = request.args.get("q", "").strip()
    params = {"select": "*", "order": cfg["order"]}
    flt = search_filter(cfg, q)
    if flt:
        params["or"] = flt
    rows = supabase_get(table, params)
    return render_template("crud_list.html", table=table, cfg=cfg, rows=rows, q=q)


@app.route(f"/<{TABLES}:table>/new", methods=["GET", "POST"])
@app.route(f"/<{TABLES}:table>/<uuid:row_id>/edit", methods=["GET", "POST"])
@login_required
def crud_form(table, row_id=None):
    cfg = CRUD[table]
    errors = {}
    if request.method == "POST":
        values, errors = read_form(cfg)
        if not check_csrf():
            errors["_"] = "Хуудсаа дахин ачаалаад оролдоно уу."
        if not errors:
            data = to_db(cfg, values)
            if row_id:
                data["updated_at"] = datetime.now(timezone.utc).isoformat()
                saved = supabase_patch(table, {"id": f"eq.{row_id}"}, data)
                flash("Мэдээлэл хадгалагдлаа." if saved else "Ийм мөр олдсонгүй.", "success" if saved else "error")
            else:
                supabase_request("POST", table, data=data)
                flash(f"Шинэ {cfg['one']} нэмэгдлээ.", "success")
            return redirect(url_for("crud_list", table=table))
    elif row_id:
        row = get_row(table, row_id)
        if not row:
            return redirect(url_for("crud_list", table=table))
        values = {f["name"]: "" if row.get(f["name"]) is None else str(row[f["name"]]) for f in cfg["fields"]}
    else:
        values = {f["name"]: "" for f in cfg["fields"]}
        values["status"] = "active"
    return render_template("crud_form.html", table=table, cfg=cfg, values=values, errors=errors, row_id=row_id)


@app.route(f"/<{TABLES}:table>/<uuid:row_id>/delete", methods=["GET", "POST"])
@login_required
def crud_delete(table, row_id):
    cfg = CRUD[table]
    if request.method == "POST":
        if not check_csrf():
            flash("Устгаж чадсангүй. Хуудсаа дахин ачаалаад оролдоно уу.", "error")
        elif supabase_request("DELETE", table, {"id": f"eq.{row_id}"}):
            flash(f"{cfg['one'].capitalize()} устгагдлаа.", "success")
        else:
            flash("Ийм мөр олдсонгүй. Өөр хүн устгасан байж магадгүй.", "error")
        return redirect(url_for("crud_list", table=table))
    row = get_row(table, row_id)
    if not row:
        return redirect(url_for("crud_list", table=table))
    return render_template("crud_delete.html", table=table, cfg=cfg, row=row)


def error_page(kind, code):
    """Нэвтэрсэн бол цэстэй, нэвтрээгүй бол энгийн алдааны хуудас."""
    return render_template("error.html" if "email" in session else "error_public.html", kind=kind), code


@app.errorhandler(requests.RequestException)
def supabase_error(e):
    """Supabase алдаа өгвөл (эсвэл холбогдож чадахгүй бол) ойлгомжтой хуудас харуулна."""
    resp = getattr(e, "response", None)
    status = getattr(resp, "status_code", None)
    # Шалтгааныг серверийн лог руу бичнэ (зочдод харагдахгүй, түлхүүр орохгүй)
    detail = resp.text[:300] if resp is not None else f"{type(e).__name__}: {e}"
    print(f"[Админ] Supabase алдаа {status or ''} {request.path}: {detail}", flush=True)
    kind ={404: "missing", 403: "blocked"}.get(status, "supabase")
    return error_page(kind, 500)


@app.errorhandler(404)
def not_found(e):
    return error_page("not_found", 404)


@app.errorhandler(413)
def too_large(e):
    return render_template("import.html", plan_ready=True,
                           error="Файл хэт том байна. 5 MB-аас бага файл сонгоно уу."), 413


@app.errorhandler(405)
def not_allowed(e):
    return error_page("not_found", 405)


@app.errorhandler(500)
def server_error(e):
    return error_page("supabase", 500)


@app.template_filter("money")
def money_filter(v):
    return "—" if v in (None, "") else f"{int(v):,}".replace(",", " ") + " ₮"


if __name__ == "__main__":
    # Зөвхөн компьютер дээр туршихад. Сервер дээр gunicorn ашиглана:  gunicorn app:app
    app.run(host="127.0.0.1", port=5050, debug=False)
