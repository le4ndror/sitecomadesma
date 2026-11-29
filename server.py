"""Serve the local COMADESMA site and its single-administrator news API."""
import argparse
import base64
import binascii
from contextlib import contextmanager
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import hmac
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
from time import monotonic, time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
MAX_IMAGE = 5 * 1024 * 1024
SESSION_TTL = 8 * 60 * 60
COOKIE = "comadesma_session"
STATIC = {
    "/": ("index.html", "text/html; charset=UTF-8"),
    "/index.html": ("index.html", "text/html; charset=UTF-8"),
    "/admin.html": ("admin.html", "text/html; charset=UTF-8"),
    "/styles.css": ("styles.css", "text/css; charset=UTF-8"),
    **{f"/{name}.js": (f"{name}.js", "text/javascript; charset=UTF-8") for name in ("admin", "news", "banner")},
    "/assets/logocomadesma.png": ("assets/logocomadesma.png", "image/png"),
    "/assets/banercoma.jpeg": ("assets/banercoma.jpeg", "image/jpeg"),
}


class RequestError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


@contextmanager
def database(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with database(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS admin (id INTEGER PRIMARY KEY CHECK(id = 1), salt BLOB NOT NULL, hash BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS news (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                description TEXT NOT NULL, image BLOB NOT NULL, mime TEXT NOT NULL, published TEXT NOT NULL);
        """)


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def set_password(path, password):
    if not 12 <= len(password) <= 128:
        raise ValueError("A senha precisa ter entre 12 e 128 caracteres.")
    salt = secrets.token_bytes(16)
    with database(path) as db:
        db.execute("INSERT OR REPLACE INTO admin VALUES (1, ?, ?)", (salt, password_hash(password, salt)))
        db.execute("DELETE FROM sessions")


def news_fields(data, require_image):
    def text(key, limit):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise RequestError(400, "Informe um título e uma descrição dentro dos limites do formulário.")
        return value.strip()

    title, description = text("title", 140), text("description", 5000)
    encoded = data.get("image")
    if encoded is None and not require_image:
        return title, description, None, None
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_IMAGE + 2) // 3):
        raise RequestError(400, "Escolha uma imagem de até 5 MB.")
    try:
        image = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise RequestError(400, "Não foi possível ler a imagem.") from None
    if len(image) > MAX_IMAGE:
        raise RequestError(400, "A imagem excede 5 MB.")
    if image.startswith(b"\x89PNG\r\n\x1a\n") and image[12:16] == b"IHDR" and image.endswith(b"IEND\xaeB`\x82"):
        mime = "image/png"
    elif image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9"):
        mime = "image/jpeg"
    elif image.startswith(b"RIFF") and image[8:12] == b"WEBP" and image[12:16] in (b"VP8 ", b"VP8L", b"VP8X"):
        mime = "image/webp"
    else:
        raise RequestError(400, "Use uma imagem JPG, PNG ou WebP.")
    return title, description, image, mime


class App(ThreadingHTTPServer):
    def __init__(self, address, db, secure):
        super().__init__(address, Handler)
        self.db, self.secure = db, secure
        self.failed = {}
        self.login_lock = Lock()


class Handler(BaseHTTPRequestHandler):
    def respond(self, code, body=b"", mime="application/json; charset=UTF-8", cookie=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, code, data, cookie=None):
        self.respond(code, json.dumps(data, ensure_ascii=False).encode(), cookie=cookie)

    def read_json(self, limit):
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Formato de envio inválido.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= limit:
                raise RequestError(413, "O envio ultrapassa o tamanho permitido.")
            data = json.loads(self.rfile.read(length))
            if isinstance(data, dict):
                return data
        except (ValueError, RecursionError):
            pass
        raise RequestError(400, "Dados inválidos.")

    def session_token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
            token = cookie.value if cookie else ""
        except CookieError:
            return None
        return hashlib.sha256(token.encode()).hexdigest() if re.fullmatch(r"[\w-]{43}", token, re.ASCII) else None

    def cookie(self, value, age):
        return f"{COOKIE}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict" + ("; Secure" if self.server.secure else "")

    def login(self, db):
        data = self.read_json(2048)
        password = data.get("password")
        row = db.execute("SELECT salt, hash FROM admin WHERE id = 1").fetchone()
        if row is None:
            raise RequestError(503, "Primeiro configure a senha no terminal com python3 server.py set-password.")
        key, now = self.client_address[0], monotonic()
        with self.server.login_lock:
            attempts = self.server.failed
            for ip, (since, count) in list(attempts.items()):
                if now - since >= 300:
                    attempts.pop(ip, None)
            since, count = attempts.get(key, (now, 0))
            if count >= 10:
                raise RequestError(429, "Muitas tentativas. Aguarde cinco minutos e tente novamente.")
            valid = isinstance(password, str) and 0 < len(password) <= 128 and hmac.compare_digest(password_hash(password, row["salt"]), row["hash"])
            if data.get("username") != "root" or not valid:
                attempts[key] = (since, count + 1)
                raise RequestError(401, "Usuário ou senha incorretos.")
            attempts.pop(key, None)
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM sessions WHERE expires <= ? OR token = ?", (int(time()), self.session_token()))
        db.execute("INSERT INTO sessions VALUES (?, ?)", (hashlib.sha256(token.encode()).hexdigest(), int(time()) + SESSION_TTL))
        db.commit()
        self.send_json(200, {"authenticated": True}, self.cookie(token, SESSION_TTL))

    def route(self):
        path = urlsplit(self.path).path
        method = "GET" if self.command == "HEAD" else self.command
        if method == "GET" and path in STATIC:
            name, mime = STATIC[path]
            return self.respond(200, (HERE / name).read_bytes(), mime)
        if method != "GET" and self.headers.get("X-Comadesma-Request") != "1":
            raise RequestError(403, "Solicitação não autorizada.")
        if not path.startswith("/api/"):
            raise RequestError(404, "Página não encontrada.")
        image_route = re.fullmatch(r"/api/news/([1-9][0-9]{0,17})/image", path)
        item_route = re.fullmatch(r"/api/news/([1-9][0-9]{0,17})", path)
        with database(self.server.db) as db:
            if method == "GET" and path == "/api/news":
                rows = db.execute("SELECT id, title, description, published FROM news ORDER BY id DESC")
                return self.send_json(200, [dict(row, image=f"/api/news/{row['id']}/image") for row in rows])
            if method == "GET" and image_route:
                row = db.execute("SELECT image, mime FROM news WHERE id = ?", (int(image_route[1]),)).fetchone()
                if row:
                    return self.respond(200, row["image"], row["mime"])
                raise RequestError(404, "Imagem não encontrada.")
            if method == "POST" and path == "/api/login":
                return self.login(db)
            token = self.session_token()
            active = token is not None and db.execute("SELECT 1 FROM sessions WHERE token = ? AND expires > ?", (token, int(time()))).fetchone() is not None
            if method == "GET" and path == "/api/session":
                return self.send_json(200, {"authenticated": active})
            if method == "POST" and path == "/api/logout":
                db.execute("DELETE FROM sessions WHERE token = ?", (token,))
                db.commit()
                return self.send_json(200, {"authenticated": False}, self.cookie("", 0))
            if (method == "POST" and path == "/api/news") or (item_route and method in ("PUT", "DELETE")):
                if not active:
                    raise RequestError(401, "Entre no painel para gerenciar notícias.")
                if method == "DELETE":
                    result = db.execute("DELETE FROM news WHERE id = ?", (int(item_route[1]),))
                else:
                    title, description, image, mime = news_fields(self.read_json((MAX_IMAGE * 4 // 3) + 65536), method == "POST")
                    if method == "POST":
                        published = datetime.now(timezone.utc).isoformat(timespec="seconds")
                        result = db.execute("INSERT INTO news (title, description, image, mime, published) VALUES (?, ?, ?, ?, ?)", (title, description, image, mime, published))
                    elif image is None:
                        result = db.execute("UPDATE news SET title = ?, description = ? WHERE id = ?", (title, description, int(item_route[1])))
                    else:
                        result = db.execute("UPDATE news SET title = ?, description = ?, image = ?, mime = ? WHERE id = ?", (title, description, image, mime, int(item_route[1])))
                if not result.rowcount:
                    raise RequestError(404, "Notícia não encontrada.")
                db.commit()
                return self.send_json(201 if method == "POST" else 200, {"ok": True})
        raise RequestError(404, "Página não encontrada.")

    def handle_request(self):
        try:
            self.route()
        except RequestError as exc:
            self.send_json(exc.code, {"error": exc.message})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.log_error("%s", exc)
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Não foi possível concluir a solicitação."})

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = handle_request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "set-password"), nargs="?", default="run")
    parser.add_argument("--db", type=Path, default=HERE / "data" / "comadesma.sqlite3")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    parser.add_argument("--secure-cookie", action="store_true", help="Somente para acesso por HTTPS via proxy local.")
    args = parser.parse_args()
    initialize(args.db)
    if args.command == "set-password":
        password = getpass("Nova senha do usuário root: ")
        if password != getpass("Confirme a senha: "):
            parser.exit(1, "As senhas não coincidem.\n")
        try:
            set_password(args.db, password)
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")
        print("Senha definida. Sessões anteriores encerradas.")
        return
    host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    with App((host, args.port), args.db, args.secure_cookie) as server:
        print(f"Site disponível em http://{host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass



if __name__ == "__main__":
    main()
