"""The web page: a Flask app, served by Gunicorn.

It shows each provider's terminal, switches XCstream between its Live screen and
Setup, and lists the links for players. The links go to XCstream's own ports; no
playlist, guide or video ever passes through here. Restarting this page does not
affect XCstream."""
import base64, hashlib, hmac, json, os, socket, struct, threading, time
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, request, send_from_directory
from flask_sock import Sock
from simple_websocket import ConnectionClosed

import providers
from providers import DATA, HOST_IP, PROVIDERS

HERE = os.path.dirname(os.path.abspath(__file__))
LOGIN_ON = os.environ.get("WEB_LOGIN", "false").strip().lower() in ("1", "true", "yes", "on")
LOGIN_FILE = os.path.join(DATA, "web-login.json")
PUBLIC = {"/logo-dark.svg", "/icon.svg", "/api/health", "/login", "/api/login-state", "/api/login", "/api/login-setup", "/api/logout"}
try:
    IMAGE = open(os.path.join(HERE, "VERSION")).read().strip() or "local"
except OSError:
    IMAGE = "local"

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 65536
app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": 25, "max_message_size": 1 << 20}
sock = Sock(app)


# ---------------------------------------------------------------- optional login
class Login:
    """Optional sign-in for the web page (WEB_LOGIN=true). One account, created
    on the first visit. The password is stored as a salted scrypt hash in
    LOGIN_FILE (mode 600); sessions are signed cookies that last 30 days.
    Delete LOGIN_FILE to forget the account and create a new one."""

    COOKIE = "xcstream_session"
    DAYS = 30
    lock = threading.Lock()        # account file
    fails_lock = threading.Lock()  # failed-attempt counter
    fails = {}

    @staticmethod
    def load():
        try:
            d = json.load(open(LOGIN_FILE))
            return d if d.get("username") and d.get("hash") and d.get("secret") else None
        except (OSError, ValueError, AttributeError):
            return None

    @staticmethod
    def exists():
        """An account was made, even if its file can't be read just now. A new
        one can only be created once that file is gone."""
        return os.path.lexists(LOGIN_FILE)

    @staticmethod
    def _hash(password, salt):
        return hashlib.scrypt(password.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32)

    @classmethod
    def save(cls, username, password):
        salt = os.urandom(16)
        d = {"username": username, "salt": base64.b64encode(salt).decode(),
             "hash": base64.b64encode(cls._hash(password, salt)).decode(),
             "kdf": "scrypt n=16384 r=8 p=1", "secret": base64.b64encode(os.urandom(32)).decode()}
        fd = os.open(LOGIN_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(LOGIN_FILE + ".tmp", LOGIN_FILE)
        return d

    @classmethod
    def check(cls, username, password):
        d = cls.load()
        if not d:
            return None
        good = cls._hash(password, base64.b64decode(d["salt"]))
        ok_user = hmac.compare_digest(username.encode(), d["username"].encode())
        ok_pw = hmac.compare_digest(good, base64.b64decode(d["hash"]))
        return d if ok_user and ok_pw else None

    @classmethod
    def _sign(cls, d, msg):
        return hmac.new(base64.b64decode(d["secret"]), msg.encode(), hashlib.sha256).hexdigest()

    @classmethod
    def user(cls):
        d = cls.load()
        try:
            raw, sig = request.cookies[cls.COOKIE].split(".", 1)
            msg = base64.urlsafe_b64decode(raw.encode()).decode()
            name, exp = msg.rsplit("|", 1)
            if d and hmac.compare_digest(sig, cls._sign(d, msg)) and int(exp) > time.time() and name == d["username"]:
                return name
        except (KeyError, ValueError, TypeError):
            pass
        return None

    @classmethod
    def signed_in(cls, d):
        msg = f"{d['username']}|{int(time.time()) + cls.DAYS * 86400}"
        r = jsonify(ok=True)
        r.set_cookie(cls.COOKIE, base64.urlsafe_b64encode(msg.encode()).decode() + "." + cls._sign(d, msg),
                     max_age=cls.DAYS * 86400, httponly=True, samesite="Strict",
                     secure=request.headers.get("X-Forwarded-Proto", "") == "https")
        return r

    @classmethod
    def throttled(cls):
        now = time.time()
        with cls.fails_lock:
            recent = [t for t in cls.fails.get(request.remote_addr, []) if now - t < 600]
            cls.fails[request.remote_addr] = recent
            return len(recent) >= 10

    @classmethod
    def failed(cls, message):
        with cls.fails_lock:
            cls.fails.setdefault(request.remote_addr, []).append(time.time())
        time.sleep(1)
        return jsonify(error=message), 401


@app.before_request
def gate():
    if LOGIN_ON and request.path not in PUBLIC and not Login.user():
        return redirect("/login") if request.path == "/" else (jsonify(error="sign in first"), 401)
    if request.path == "/ws":
        # A browser says which page is connecting. Only this one may.
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc not in (request.headers.get("Host"), request.headers.get("X-Forwarded-Host")):
            return jsonify(error="not from this page"), 403
    if request.method == "POST" and not request.is_json:
        return jsonify(error="bad request"), 400   # only our own page's fetch() calls, never a cross-site form


@app.after_request
def headers(r):
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    return r


def body():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


# ---------------------------------------------------------------- pages
@app.get("/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")


@app.get("/login")
def login_page():
    return send_from_directory(os.path.join(HERE, "static"), "login.html") if LOGIN_ON else redirect("/")


@app.get("/<name>")
def static_file(name):
    return send_from_directory(os.path.join(HERE, "static"), name)


# ---------------------------------------------------------------- XCstream
@app.get("/api/health")
def health():
    return jsonify(ok=True)


@app.get("/api/state")
def state():
    procs, open_ports = providers.running(), providers.listening()
    return jsonify(image=IMAGE, host=HOST_IP, providers=[
        {"n": p.n, "name": p.name, "mode": p.mode(procs, open_ports), "redoing": p.redoing(),
         "port": p.ports()[1], "error": p.error} for p in PROVIDERS])


@app.post("/api/mode")
def mode():
    d = body()
    p = next((p for p in PROVIDERS if p.n == d.get("provider") and not p.error), None)
    if not p or d.get("mode") not in ("live", "setup", "initial"):
        return jsonify(error="bad request"), 400
    p.switch(d["mode"])
    return jsonify(ok=True)


viewers = set()


@sock.route("/ws")
def terminal(ws):
    p = next((p for p in PROVIDERS if str(p.n) == request.args.get("provider") and not p.error), None)
    if not p:
        return
    term = socket.socket(socket.AF_UNIX)
    try:
        term.connect(p.socket)
    except OSError:
        term.close()
        return

    def output():
        try:
            while data := term.recv(65536):
                ws.send(data)
        except (OSError, ConnectionClosed):
            pass
        try:
            ws.close()
        except (OSError, ConnectionClosed):
            pass

    viewers.add(ws)
    threading.Thread(target=output, daemon=True).start()
    try:
        while True:
            data = ws.receive()
            # A text message is the window's size, a binary one is keys.
            kind, data = (1, data.encode()) if isinstance(data, str) else (0, data)
            term.sendall(struct.pack(">BI", kind, len(data)) + data)
    except (OSError, ConnectionClosed):
        pass
    finally:
        viewers.discard(ws)
        try:
            term.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        term.close()


# ---------------------------------------------------------------- login
@app.get("/api/login-state")
def login_state():
    user = Login.user() if LOGIN_ON else None
    return jsonify(enabled=LOGIN_ON, configured=LOGIN_ON and Login.exists(), signed_in=bool(user), username=user)


@app.post("/api/login")
def login():
    d = body()
    if not LOGIN_ON:
        return jsonify(error="login is not enabled"), 404
    if Login.throttled():
        return jsonify(error="Too many attempts. Wait a few minutes."), 429
    acct = Login.check(str(d.get("username", "")).strip(), str(d.get("password", "")))
    return Login.signed_in(acct) if acct else Login.failed("Wrong user name or password.")


@app.post("/api/logout")
def logout():
    r = jsonify(ok=True)
    r.delete_cookie(Login.COOKIE, httponly=True, samesite="Strict")
    return r


@app.post("/api/login-setup")
@app.post("/api/login-change")
def login_save():
    d = body()
    user, pw = str(d.get("username", "")).strip(), str(d.get("password", ""))
    if not LOGIN_ON:
        return jsonify(error="login is not enabled"), 404
    if not user or len(pw) < 8:
        return jsonify(error="Enter a user name and a password of at least 8 characters."), 400
    with Login.lock:
        if request.path == "/api/login-setup":
            if Login.exists():
                return jsonify(error="A login already exists. Sign in instead."), 409
            return Login.signed_in(Login.save(user, pw))
        if Login.throttled():
            return jsonify(error="Too many attempts. Wait a few minutes."), 429
        cur = Login.load()
        if cur and Login.check(cur["username"], str(d.get("current_password", ""))):
            acct = Login.save(user, pw)      # a new secret also signs out every other browser
            for ws in list(viewers):         # and closes the terminals they have open
                try:
                    ws.close()
                except (OSError, ConnectionClosed):
                    pass
            return Login.signed_in(acct)
    return Login.failed("Your current password is wrong.")
