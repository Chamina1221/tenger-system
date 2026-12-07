"""Tenger Travel landing page — байршуулах платформд (aidolab г.м.) зориулсан.

Платформ үүнийг өөрөө ингэж асаана:   gunicorn app:app
Компьютер дээр туршихад:             python landing/server.py   (http://localhost:3000)

Энд шинэ логик байхгүй: чат, маягтын бүх код landing/server.py-д байгаа,
энэ файл зөвхөн түүнийг gunicorn ойлгодог (WSGI) хэлбэрт оруулна.
Нэмэлт сан шаардлагагүй — зөвхөн Python-ы суурь сангууд.

Түлхүүр: платформын Environment Variables хэсэгт OPENAI_API_KEY нэмнэ.

Самбар (ажилтнуудын) dashboard/ хавтсанд тусдаа байгаа.
"""

import json
import mimetypes
import os

from landing import server as landing   # .env / орчны хувьсагчийг энд уншина

PUBLIC = os.path.realpath(landing.PUBLIC)
MAX_BODY = 20_000

mimetypes.add_type("image/svg+xml", ".svg")


def _respond(start_response, status, body=b"", content_type="text/plain; charset=utf-8", extra=()):
    headers = [("Content-Type", content_type), ("Content-Length", str(len(body))), *extra]
    start_response(status, headers)
    return [body]


def _json(start_response, obj, code=200):
    status = {200: "200 OK", 400: "400 Bad Request", 413: "413 Payload Too Large",
              429: "429 Too Many Requests", 500: "500 Internal Server Error",
              502: "502 Bad Gateway", 503: "503 Service Unavailable"}.get(code, f"{code} Error")
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return _respond(start_response, status, body, "application/json; charset=utf-8",
                    [("Cache-Control", "no-store")])


def _read_json(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return None
    if length <= 0 or length > MAX_BODY:
        return None
    try:
        return json.loads(environ["wsgi.input"].read(length))
    except ValueError:
        return None


def _client_ip(environ):
    """Платформын прокси нэмсэн X-Forwarded-For-ын сүүлийн утга = жинхэнэ IP."""
    fwd = environ.get("HTTP_X_FORWARDED_FOR", "")
    if fwd.strip():
        return fwd.split(",")[-1].strip()
    return environ.get("REMOTE_ADDR", "?")


def _static(environ, start_response, path):
    """public/ доторх файлыг буцаана. Хавтасны жагсаалт, гадагш гарах замыг хаана."""
    if path.endswith("/"):
        path += "index.html"
    full = os.path.realpath(os.path.join(PUBLIC, path.lstrip("/")))
    if not full.startswith(PUBLIC + os.sep) or not os.path.isfile(full):
        return _respond(start_response, "404 Not Found", "Хуудас олдсонгүй.".encode("utf-8"))
    with open(full, "rb") as f:
        body = f.read()
    ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("image/svg+xml", "application/javascript"):
        ctype += "; charset=utf-8"
    cache = "no-cache" if full.endswith(".html") else "public, max-age=3600"
    if environ["REQUEST_METHOD"] == "HEAD":
        start_response("200 OK", [("Content-Type", ctype), ("Content-Length", str(len(body))),
                                  ("Cache-Control", cache)])
        return [b""]
    return _respond(start_response, "200 OK", body, ctype, [("Cache-Control", cache)])


def app(environ, start_response):
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO") or "/"

    if method == "POST" and path == "/api/chat":
        data = _read_json(environ)
        if not isinstance(data, dict):
            return _json(start_response, {"error": "Асуултаа дахин бичээрэй."}, 400)
        if landing.too_many_chats(_client_ip(environ)):
            return _json(start_response, {"error": "Та олон асуулт асуулаа. Хэдэн минут амраад дахин асуугаарай."}, 429)
        try:
            answer = landing.ask_openai(landing.clean_history(data.get("messages")))
        except landing.ChatError as e:
            return _json(start_response, {"error": str(e)}, e.status)
        return _json(start_response, {"reply": answer})

    if method == "POST" and path == "/api/contact":
        code = landing.save_contact(_read_json(environ))
        return _json(start_response, {"ok": code == 200}, code)

    if method in ("GET", "HEAD"):
        return _static(environ, start_response, path)

    return _respond(start_response, "405 Method Not Allowed", b"", extra=[("Allow", "GET, HEAD, POST")])


print(f"Tenger Travel landing (gunicorn): AI туслах загвар {landing.OPENAI_MODEL}, түлхүүр "
      f"{'олдлоо' if os.environ.get('OPENAI_API_KEY') else 'АЛГА — Environment Variables-д OPENAI_API_KEY нэмнэ үү'}")
