"""Tenger Travel landing page — байршуулах платформд (aidolab г.м.) зориулсан Flask програм.

Платформ үүнийг өөрөө ингэж асаана:   gunicorn app:app
Компьютер дээр туршихад:             python landing/server.py   (http://localhost:3000)

Энд шинэ логик байхгүй: чат, маягтын бүх код landing/server.py-д байгаа,
энэ файл зөвхөн түүнийг Flask-аар нийтэд гаргана.

Түлхүүр: платформын Environment Variables хэсэгт OPENAI_API_KEY нэмнэ.

Админ самбар (ажилтнуудын):  /admin  — код нь dashboard/ хавтсанд.
  Environment Variables-д SUPABASE_URL, SUPABASE_SECRET_KEY, SECRET_KEY хэрэгтэй.
"""

import os

from flask import Flask, jsonify, request, send_from_directory

from landing import server as landing   # .env / орчны хувьсагчийг энд уншина

# public/ доторх файлууд (index.html, assets/...) шууд хаягаараа нээгдэнэ.
# Flask зөвхөн энэ хавтсаас файл өгнө — .env, код зэрэг гаднаас харагдахгүй.
app = Flask(__name__, static_folder=landing.PUBLIC, static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 20_000   # 20 KB-аас том хүсэлтийг хүлээж авахгүй


def client_ip():
    """Платформын прокси нэмсэн X-Forwarded-For-ын сүүлийн утга = жинхэнэ IP."""
    fwd = request.headers.get("X-Forwarded-For", "")
    if fwd.strip():
        return fwd.split(",")[-1].strip()
    return request.remote_addr or "?"


@app.get("/")
def home():
    return send_from_directory(landing.PUBLIC, "index.html", max_age=0)


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Асуултаа дахин бичээрэй."), 400
    if landing.too_many_chats(client_ip()):
        return jsonify(error="Та олон асуулт асуулаа. Хэдэн минут амраад дахин асуугаарай."), 429
    try:
        answer = landing.ask_openai(landing.clean_history(data.get("messages")))
    except landing.ChatError as e:
        return jsonify(error=str(e)), e.status
    return jsonify(reply=answer)


@app.post("/api/contact")
def contact():
    code = landing.save_contact(request.get_json(silent=True))
    return jsonify(ok=code == 200), code


@app.errorhandler(404)
def not_found(e):
    return "Хуудас олдсонгүй.", 404, {"Content-Type": "text/plain; charset=utf-8"}


@app.errorhandler(413)
def too_large(e):
    return jsonify(error="Мессеж хэт урт байна."), 413


@app.after_request
def no_store_api(resp):
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------
# Админ самбар → /admin  (код нь dashboard/app.py-д)
# Самбарт SUPABASE_URL, SUPABASE_SECRET_KEY хэрэгтэй. Байхгүй эсвэл алдаа гарвал
# landing page ажилласаар байна, /admin дээр л тайлбар гарна.
# ---------------------------------------------------------

def _admin_unavailable(reason):
    def wsgi(environ, start_response):
        body = ("Админ самбар түр ажиллахгүй байна. Серверийн лог-ийг шалгана уу.").encode("utf-8")
        start_response("503 Service Unavailable", [("Content-Type", "text/plain; charset=utf-8"),
                                                   ("Content-Length", str(len(body)))])
        return [body]
    print(f"[Админ] /admin асаагүй: {reason}", flush=True)
    return wsgi


try:
    from dashboard.app import app as admin_app
    if not os.environ.get("SECRET_KEY"):
        print("[Админ] АНХААР: SECRET_KEY алга — нэвтэрсэн хүмүүс санамсаргүй гарч болно. "
              "Environment Variables-д SECRET_KEY нэмнэ үү.", flush=True)
    admin = admin_app
except KeyError as e:                       # SUPABASE_URL / SUPABASE_SECRET_KEY алга
    admin = _admin_unavailable(f"Environment Variables-д {e.args[0]} алга байна.")
except Exception as e:                      # бусад алдаа (сан суугаагүй г.м.)
    admin = _admin_unavailable(f"{type(e).__name__}: {e}")

from werkzeug.middleware.dispatcher import DispatcherMiddleware   # noqa: E402
from werkzeug.middleware.proxy_fix import ProxyFix                # noqa: E402

# /admin/... хүсэлтийг самбар руу, бусдыг landing руу.
# ProxyFix: сервер платформын проксигийн (nginx) ард байгаа тул проксигийн дамжуулсан
# жинхэнэ хаяг (https) болон IP-г ашиглана — эс бөгөөс /admin → http:// руу шилжүүлдэг.
app.wsgi_app = ProxyFix(DispatcherMiddleware(app.wsgi_app, {"/admin": admin}),
                        x_for=1, x_proto=1, x_host=1)


print(f"Tenger Travel landing (gunicorn): AI туслах загвар {landing.OPENAI_MODEL}, түлхүүр "
      f"{'олдлоо' if os.environ.get('OPENAI_API_KEY') else 'АЛГА — Environment Variables-д OPENAI_API_KEY нэмнэ үү'}",
      flush=True)
