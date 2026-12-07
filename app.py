"""Tenger Travel landing page — байршуулах платформд (aidolab г.м.) зориулсан Flask програм.

Платформ үүнийг өөрөө ингэж асаана:   gunicorn app:app
Компьютер дээр туршихад:             python landing/server.py   (http://localhost:3000)

Энд шинэ логик байхгүй: чат, маягтын бүх код landing/server.py-д байгаа,
энэ файл зөвхөн түүнийг Flask-аар нийтэд гаргана.

Түлхүүр: платформын Environment Variables хэсэгт OPENAI_API_KEY нэмнэ.

Самбар (ажилтнуудын) dashboard/ хавтсанд тусдаа байгаа — энэ хаягаар харагдахгүй.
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


print(f"Tenger Travel landing (gunicorn): AI туслах загвар {landing.OPENAI_MODEL}, түлхүүр "
      f"{'олдлоо' if os.environ.get('OPENAI_API_KEY') else 'АЛГА — Environment Variables-д OPENAI_API_KEY нэмнэ үү'}",
      flush=True)
