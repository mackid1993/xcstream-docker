#!/usr/bin/env python3
"""XCstream web terminal.

Runs one XCstream per provider, each in its own pseudo-terminal (through
xc-run), and serves all of them on one port: the page, a small control API, a
websocket per terminal, and each provider's playlist, guide, streams and
dashboard under /<provider>/. Every key goes to XCstream unchanged; nothing on
screen is altered. XCstream itself is never modified.

A browser that stops reading (closed tab, dead network) is dropped instead of
being waited for, so a stuck viewer can never stall XCstream."""
import base64, contextlib, fcntl, hashlib, hmac, ipaddress, json, os, pty, queue, re, secrets, select, signal, socket, struct, sys, termios, threading, time
import http.client
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qsl, urlencode, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
DATA = os.environ.get("XC_DATA", "/data")
RUN = os.environ.get("XC_RUN", "/run/xc")
PROGRAM = os.environ.get("XC_INSTALL", "/data/program")
try:
    IMAGE = open(os.path.join(HERE, "VERSION")).read().strip() or "local"
except OSError:
    IMAGE = "local"
COUNT = int(os.environ.get("PROVIDERS", "1"))   # checked by xc-entrypoint
PORT = int(os.environ.get("WEB_PORT", "7681"))
LOGIN_ON = os.environ.get("WEB_LOGIN", "false").strip().lower() in ("1", "true", "yes", "on")
LOGIN_FILE = os.environ.get("WEB_LOGIN_FILE", "/data/web-login.json")
CHILD = os.environ.get("XC_RUNNER", "/usr/local/bin/xc-run")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png", ".ttf": "font/ttf"}
HISTORY_MAX = 256 * 1024      # screen replay for a browser that connects later
CLIENT_BACKLOG_MAX = 4 << 20  # a viewer this far behind is dropped
WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # RFC 6455


# ---------------------------------------------------------------- terminal
class Terminal:
    def __init__(self, argv, env, stopping):
        self.argv, self.env, self.stopping = argv, env, stopping
        self.size = (140, 40)
        self.lock = threading.Lock()
        self.clients = set()
        self.history = bytearray()
        self._spawn()
        threading.Thread(target=self._run, daemon=True).start()

    def _spawn(self):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.execve(self.argv[0], self.argv, self.env)
            finally:
                os._exit(127)
        self.resize(*self.size)

    def _run(self):
        # xc-run only ends when the container stops. If it ever dies, start it
        # again by itself, so one provider never takes the others down.
        while True:
            self._read()
            _, status = os.waitpid(self.pid, 0)
            os.close(self.fd)
            if self.stopping():
                return
            print(f"[xcweb] terminal session ended ({status}); starting it again", flush=True)
            time.sleep(2)
            self._spawn()

    def _read(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                data = b""
            if not data:
                break
            with self.lock:
                cut = data.rfind(b"\x1b[2J")          # full clear: older output is off screen
                if cut >= 0:
                    self.history = bytearray(b"\x1b[H" + data[cut:])
                else:
                    self.history += data
                    if len(self.history) > HISTORY_MAX:
                        drop = len(self.history) - HISTORY_MAX
                        nxt = self.history.find(b"\x1b", drop)  # start on a sequence boundary
                        del self.history[: nxt if nxt >= 0 else drop]
                for c in list(self.clients):
                    c.push(data)

    def attach(self, client):
        with self.lock:
            client.push(b"\x1b[0m" + bytes(self.history))
            self.clients.add(client)

    def detach(self, client):
        with self.lock:
            self.clients.discard(client)

    def write(self, data):
        while data:
            try:
                n = os.write(self.fd, data)
            except OSError:
                return
            data = data[n:]

    def resize(self, cols, rows):
        cols, rows = max(20, min(int(cols), 500)), max(5, min(int(rows), 200))
        self.size = (cols, rows)
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass


class Viewer:
    """One browser. Output is queued and sent by its own thread; a viewer that
    falls too far behind is disconnected so it cannot hold anyone else up."""

    def __init__(self, sock):
        self.sock = sock
        self.q = queue.Queue()
        self.backlog = 0
        self.dead = False
        self.send_lock = threading.Lock()
        threading.Thread(target=self._send, daemon=True).start()

    def push(self, data):
        if self.dead:
            return
        self.backlog += len(data)
        if self.backlog > CLIENT_BACKLOG_MAX:
            self.close()
            return
        self.q.put(data)

    def _send(self):
        while not self.dead:
            data = self.q.get()
            if data is None:
                break
            self.backlog -= len(data)
            try:
                self.frame(b"0" + data)
            except OSError:
                self.close()

    def frame(self, payload, op=2):
        n = len(payload)
        if n < 126:
            head = bytes([0x80 | op, n])
        elif n < 65536:
            head = bytes([0x80 | op, 126]) + struct.pack(">H", n)
        else:
            head = bytes([0x80 | op, 127]) + struct.pack(">Q", n)
        with self.send_lock:
            self.sock.sendall(head + payload)

    def close(self):
        if not self.dead:
            self.dead = True
            self.q.put(None)
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


# ---------------------------------------------------------------- websocket
def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError
        buf += chunk
    return buf


def ws_recv(sock):
    """Return (opcode, payload) for one complete message."""
    message, first_op = b"", None
    while True:
        b1, b2 = recv_exact(sock, 2)
        op, fin, ln = b1 & 0x0F, b1 & 0x80, b2 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", recv_exact(sock, 2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", recv_exact(sock, 8))[0]
        if ln > 1 << 20:
            raise ConnectionError
        mask = recv_exact(sock, 4) if b2 & 0x80 else b"\0\0\0\0"
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(recv_exact(sock, ln)))
        if op >= 8:                     # control frames may arrive between fragments
            return op, data
        if first_op is None:
            first_op = op
        message += data
        if fin:
            return first_op, message


# ---------------------------------------------------------------- providers
class Provider:
    """One XCstream: its settings, home folder, terminal and ports. Provider 1
    lives where a single-provider install always has; the others have a folder
    each under providers/. All of them run the same program."""

    def __init__(self, n):
        self.n = n
        base = os.path.join(DATA, "providers", str(n))
        self.dir = os.path.join(DATA, "XCstream") if n == 1 else base
        self.home = os.path.join(DATA, "home") if n == 1 else os.path.join(base, "home")
        self.cfg = os.path.join(self.dir, "XCstream.json")
        self.run = os.path.join(RUN, str(n))
        self.term = None
        self.quiet_since = None
        self.fixed = None

    def ports(self):
        """(streams, dashboard). Provider 1 uses what its Setup says. The others
        get ports of their own, 100 apart, settled when they start."""
        if self.fixed:
            return self.fixed
        d = {}
        try:
            d = json.load(open(PROVIDERS[0].cfg))
        except (OSError, ValueError):
            pass
        first = []
        for key, default in (("proxy_port", 5004), ("dashboard_port", 5005)):
            try:
                first.append(int(os.environ.get("XC_" + key.upper()) or d.get(key) or default))
            except (ValueError, TypeError, AttributeError):
                first.append(default)
        if self.n == 1:
            return tuple(first)
        mine = [5004 + 100 * (self.n - 1), 5005 + 100 * (self.n - 1)]
        return tuple(p + 1000 if set(mine) & set(first) else p for p in mine)

    def address(self):
        """Where this XCstream can be reached from inside the container."""
        try:
            host = str(json.load(open(self.cfg)).get("server_host") or "")
        except (OSError, ValueError, AttributeError):
            host = ""
        return "127.0.0.1" if host in ("", "0.0.0.0", "::", "localhost") else host

    def start(self):
        env = dict(os.environ, HOME=self.home, XC_CONFIG=self.cfg, XC_RUN=self.run, XC_PROVIDER=str(self.n))
        if self.n > 1:
            self.fixed = self.ports()
            env["XC_PROXY_PORT"], env["XC_DASHBOARD_PORT"] = map(str, self.fixed)
        self.term = Terminal([CHILD], env, lambda: self.wanted() == "stop")

    def wanted(self):
        try:
            return open(os.path.join(self.run, "want")).read().strip()
        except OSError:
            return "live"

    def procs(self):
        found = []
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            try:
                argv = open(f"/proc/{d}/cmdline", "rb").read().split(b"\0")
                state = open(f"/proc/{d}/stat").read().rsplit(")", 1)[1].split()[0]
            except OSError:
                continue
            argv = [a.decode("utf-8", "replace") for a in argv if a]
            if state != "Z" and argv and argv[0].startswith(PROGRAM + "/") and self.cfg in argv:
                found.append((int(d), argv))
        return found

    def mode(self):
        procs = self.procs()
        if any("--setup" in a for _, a in procs):
            return "setup"
        if not os.path.exists(self.cfg):
            return "initial"
        if procs and self.listening():
            self.quiet_since = None
            return "live"
        # Running without its ports open. That is normal while it loads its
        # source. It stays that way when XCstream can't use its saved settings
        # (a playlist that is gone, say) and has opened its own setup instead.
        if not procs:
            self.quiet_since = None
            return "starting"
        self.quiet_since = self.quiet_since or time.time()
        return "asking" if time.time() - self.quiet_since > 60 else "starting"

    def listening(self):
        port = f":{self.ports()[1]:04X}"
        for f in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                if any(r[1].endswith(port) and r[3] == "0A" for r in map(str.split, open(f)) if len(r) > 3):
                    return True
            except OSError:
                pass
        return False

    def redoing(self):
        """First-time setup is running again; its old settings are waiting in a backup."""
        return not os.path.exists(self.cfg) and os.path.exists(self.cfg + ".redo")

    def switch(self, mode):
        # Setup and first-time setup ignore SIGINT and have nothing to finish,
        # so only a running XCstream gets time for its own clean shutdown.
        patience = 10 if self.mode() == "live" else 2
        with open(os.path.join(self.run, "want.tmp"), "w") as f:
            f.write(mode + "\n")
        os.replace(os.path.join(self.run, "want.tmp"), os.path.join(self.run, "want"))
        procs = self.procs()
        for pid, _ in procs:
            try:
                os.kill(pid, signal.SIGINT)  # XCstream's own clean shutdown / Setup cancel
            except OSError:
                pass

        def escalate():
            for sig, wait in ((signal.SIGTERM, patience), (signal.SIGKILL, 5)):
                deadline = time.time() + wait
                while time.time() < deadline:
                    left = {p for p, _ in self.procs()} & {p for p, _ in procs}
                    if not left:
                        return
                    time.sleep(0.25)
                for pid in left:
                    try:
                        os.kill(pid, sig)
                    except OSError:
                        pass

        threading.Thread(target=escalate, daemon=True).start()


PROVIDERS = [Provider(n) for n in range(1, COUNT + 1)]


class Names:
    """What each provider is called, and the short name in its links. Kept in
    providers.json. A provider's earlier short names keep working, so renaming
    one doesn't break the players that already use its links."""

    FILE = os.path.join(DATA, "providers.json")
    RESERVED = {"api", "ws", "login"}
    lock = threading.Lock()
    spare_key = secrets.token_urlsafe(12)   # only if the file can't be used

    @classmethod
    def load(cls):
        try:
            d = json.load(open(cls.FILE))
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        saved = d.get("providers") if isinstance(d.get("providers"), dict) else {}
        out = {}
        for p in PROVIDERS:
            v = saved.get(str(p.n)) or {}
            out[p.n] = {"name": v.get("name") or f"Provider {p.n}", "slug": v.get("slug") or f"provider-{p.n}",
                        "old": v.get("old") or [], "named": bool(v.get("name"))}
        return d, saved, out

    @classmethod
    def _write(cls, d):
        if os.path.exists(cls.FILE):
            open(cls.FILE).close()   # never replace a file we can't read
        fd = os.open(cls.FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f, indent=2)
        os.replace(cls.FILE + ".tmp", cls.FILE)

    @classmethod
    def key(cls):
        """The secret in player links while WEB_LOGIN is on (players can't sign in)."""
        with cls.lock:
            d = cls.load()[0]
            if not d.get("key"):
                d["key"] = secrets.token_urlsafe(12)
                try:
                    cls._write(d)
                except OSError:
                    return cls.spare_key
            return d["key"]

    @classmethod
    def save(cls, names):
        """names: {number: name}. Returns an error message, or None."""
        with cls.lock:
            d, saved, now = cls.load()
            for n, name in names.items():
                name = " ".join(str(name).split())
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                if not name or len(name) > 40:
                    return "A name can be 1 to 40 characters."
                slug = slug or f"provider-{n}"   # a name without any a-z or 0-9
                if slug in cls.RESERVED:
                    return f"\u201c{name}\u201d is used by the page itself. Pick another name."
                old = [s for s in now[n]["old"] + [now[n]["slug"]] if s != slug]
                now[n] = {"name": name, "slug": slug, "old": old, "named": True}
            slugs = [v["slug"] for v in now.values()]
            if len(set(slugs)) < len(slugs):
                return "Two providers have the same name. Give each its own."
            for n in names:
                saved[str(n)] = {k: now[n][k] for k in ("name", "slug", "old")}
            d["providers"] = saved
            try:
                cls._write(d)
            except OSError:
                return "The names could not be saved. Check who owns providers.json in the data folder."
            return None

    @classmethod
    def find(cls, slug):
        now = cls.load()[2]
        for test in (lambda v: v["slug"] == slug, lambda v: slug in v["old"]):
            for p in PROVIDERS:
                if test(now[p.n]):
                    return p
        return None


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
        except (OSError, ValueError):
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
        tmp = LOGIN_FILE + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.replace(tmp, LOGIN_FILE)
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
    def token(cls, d):
        msg = f"{d['username']}|{int(time.time()) + cls.DAYS * 86400}"
        sig = hmac.new(base64.b64decode(d["secret"]), msg.encode(), hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(msg.encode()).decode() + "." + sig

    @classmethod
    def user(cls, cookie_header):
        d = cls.load()
        if not d or not cookie_header:
            return None
        try:
            c = SimpleCookie(cookie_header).get(cls.COOKIE)
            raw, sig = c.value.split(".", 1)
            msg = base64.urlsafe_b64decode(raw.encode()).decode()
            want = hmac.new(base64.b64decode(d["secret"]), msg.encode(), hashlib.sha256).hexdigest()
            name, exp = msg.rsplit("|", 1)
            if hmac.compare_digest(sig, want) and int(exp) > time.time() and name == d["username"]:
                return name
        except (AttributeError, ValueError, TypeError):
            pass
        return None

    @classmethod
    def throttled(cls, ip):
        now = time.time()
        with cls.fails_lock:
            recent = [t for t in cls.fails.get(ip, []) if now - t < 600]
            cls.fails[ip] = recent
            return len(recent) >= 10

    @classmethod
    def failed(cls, ip):
        with cls.fails_lock:
            cls.fails.setdefault(ip, []).append(time.time())
        time.sleep(1)


PUBLIC = {"/logo-dark.svg", "/icon.svg", "/api/health", "/login", "/login.html", "/api/login-state", "/api/login", "/api/login-setup", "/api/logout"}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def signed_in(self):
        return Login.user(self.headers.get("Cookie", "")) if LOGIN_ON else None

    def authed(self, path):
        if not LOGIN_ON or path in PUBLIC or self.signed_in():
            return True
        if self.command == "GET" and path in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/login")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send(401, json.dumps({"error": "sign in first"}))
        return False

    def send(self, code, body, ctype="application/json", cookie=None, extra=()):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra:
            self.send_header(k, v)
        if cookie is not None:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "") == "https" else ""
            age = Login.DAYS * 86400 if cookie else 0
            self.send_header("Set-Cookie", f"{Login.COOKIE}={cookie}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{secure}")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_body(self):
        # Always consume the body, even for a request we turn down: anything left
        # unread on a kept-alive connection would be parsed as the next request.
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
        if n > 65536:
            self.close_connection = True
            return b""
        return self.rfile.read(n) if n > 0 else b""

    def body(self, raw):
        if "application/json" not in self.headers.get("Content-Type", ""):
            return None  # only our own page's fetch() calls, never a cross-site form
        try:
            d = json.loads(raw or b"{}")
            return d if isinstance(d, dict) else None
        except ValueError:
            return None

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.headers_sent = False
        self.read_body()
        path = self.path.split("?", 1)[0]
        first, _, rest = path.lstrip("/").partition("/")
        if rest and first not in Names.RESERVED:
            p = Names.find(first)
            if p:
                return self.provider(p, "/" + rest)
        if not self.authed(path):
            return
        if path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            return self.websocket()
        if path == "/api/health":
            return self.send(200, json.dumps({"ok": True}))
        if path == "/api/state":
            names = Names.load()[2]
            return self.send(200, json.dumps({
                "key": Names.key() if LOGIN_ON else "", "image": IMAGE,
                "providers": [{"n": p.n, "name": names[p.n]["name"], "slug": names[p.n]["slug"],
                               "named": names[p.n]["named"], "mode": p.mode(), "redoing": p.redoing()} for p in PROVIDERS]}))
        if path == "/api/login-state":
            user = self.signed_in()
            return self.send(200, json.dumps({"enabled": LOGIN_ON, "configured": bool(LOGIN_ON and Login.exists()),
                                              "signed_in": bool(user), "username": user}))
        if path == "/":
            path = "/index.html"
        elif path == "/login":
            if not LOGIN_ON:
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            path = "/login.html"
        f = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not f.startswith(STATIC + os.sep) or not os.path.isfile(f):
            return self.send(404, "not found", "text/plain")
        with open(f, "rb") as fh:
            self.send(200, fh.read(), TYPES.get(os.path.splitext(f)[1], "application/octet-stream"))

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        raw = self.read_body()
        if not self.authed(path):
            return
        d = self.body(raw)
        if d is None:
            return self.send(400, json.dumps({"error": "bad request"}))
        if path == "/api/mode":
            mode = d.get("mode")
            if mode not in ("live", "setup", "initial"):
                return self.send(400, json.dumps({"error": "mode must be live, setup or initial"}))
            p = next((p for p in PROVIDERS if p.n == d.get("provider", 1)), None)
            if not p:
                return self.send(400, json.dumps({"error": "no such provider"}))
            p.switch(mode)
            return self.send(200, json.dumps({"ok": True}))
        if path == "/api/names":
            names = d.get("names")
            if not isinstance(names, dict) or not names or not set(names) <= {str(p.n) for p in PROVIDERS}:
                return self.send(400, json.dumps({"error": "bad request"}))
            err = Names.save({int(n): v for n, v in names.items()})
            return self.send(400 if err else 200, json.dumps({"error": err} if err else {"ok": True}))
        if not LOGIN_ON:
            return self.send(404, json.dumps({"error": "login is not enabled"}))
        ip = self.client_address[0]
        user, pw = str(d.get("username", "")).strip(), str(d.get("password", ""))
        if path == "/api/login":
            if Login.throttled(ip):
                return self.send(429, json.dumps({"error": "Too many attempts. Wait a few minutes."}))
            acct = Login.check(user, pw)
            if not acct:
                Login.failed(ip)
                return self.send(401, json.dumps({"error": "Wrong user name or password."}))
            return self.send(200, json.dumps({"ok": True}), cookie=Login.token(acct))
        if path == "/api/logout":
            return self.send(200, json.dumps({"ok": True}), cookie="")
        if path in ("/api/login-setup", "/api/login-change"):
            if not user or len(pw) < 8:
                return self.send(400, json.dumps({"error": "Enter a user name and a password of at least 8 characters."}))
            with Login.lock:
                if path == "/api/login-setup":
                    if Login.exists():
                        return self.send(409, json.dumps({"error": "A login already exists. Sign in instead."}))
                else:
                    if Login.throttled(ip):
                        return self.send(429, json.dumps({"error": "Too many attempts. Wait a few minutes."}))
                    cur = Login.load()
                    acct = None
                    if cur and Login.check(cur["username"], str(d.get("current_password", ""))):
                        acct = Login.save(user, pw)  # a new secret also signs out every other browser
                        for p in PROVIDERS:          # and closes the terminals they have open
                            for viewer in list(p.term.clients):
                                viewer.close()
                if path == "/api/login-setup":
                    acct = Login.save(user, pw)
            if not acct:
                Login.failed(ip)
                return self.send(401, json.dumps({"error": "Your current password is wrong."}))
            return self.send(200, json.dumps({"ok": True}), cookie=Login.token(acct))
        return self.send(404, json.dumps({"error": "not found"}))

    # ---- /<provider>/...: that XCstream's own playlist, guide, streams and dashboard
    def provider(self, p, path):
        query = parse_qsl(urlsplit(self.path).query, keep_blank_values=True)
        for_players = path in ("/playlist.m3u", "/epg.xml") or path.startswith("/watch/")   # all a key opens
        if LOGIN_ON and not self.signed_in():
            given = dict(query).get("key", "")
            if not for_players or not hmac.compare_digest(given.encode(), Names.key().encode()):
                if path == "/dashboard":
                    self.send_response(302)
                    self.send_header("Location", "/login")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                return self.send(401, json.dumps({"error": "sign in first"}))
        if LOGIN_ON:
            query = [(k, v) for k, v in query if k != "key"]
        streams, dash = p.ports()
        stream = path.startswith("/watch/")
        host = p.address()
        # XCstream tells players apart by address. Behind this relay they would
        # all be 127.0.0.1, so each gets its own loopback address instead.
        source = None
        try:
            ip = ipaddress.ip_address(self.client_address[0])
            if host == "127.0.0.1" and ip.version == 4:
                source = ("127." + str(ip).split(".", 1)[1], 0)
        except ValueError:
            pass
        raw = self.path.split("?", 1)[0].lstrip("/").partition("/")[2]  # keep the player's own escaping
        target = "/" + raw + ("?" + urlencode(query) if query else "")
        send = [(k, v) for k, v in self.headers.items() if k.lower() in (
            "user-agent", "accept", "range", "icy-metadata", "if-none-match", "if-modified-since")]
        try:
            if stream:
                self.stream((host, streams), source, target, send)
            else:
                self.fetch(p, http.client.HTTPConnection(host, dash, timeout=60, source_address=source), path, target, send)
        except (OSError, http.client.HTTPException):
            if not self.headers_sent:
                self.not_running(p, path)
            self.close_connection = True

    def stream(self, address, source, target, headers):
        """Pass a stream through byte for byte, XCstream's own answer included."""
        self.close_connection = True
        player = self.connection
        with socket.create_connection(address, timeout=10, source_address=source) as up:
            up.settimeout(None)
            lines = [f"{self.command} {target} HTTP/1.0", f"Host: {address[0]}:{address[1]}"] + [f"{k}: {v}" for k, v in headers]
            up.sendall("\r\n".join(lines + ["", ""]).encode("latin-1", "replace"))
            self.headers_sent = True
            # A stream can go quiet for a long time. Watch the player's side too,
            # so one that leaves during a quiet spell gives its tuner back at once.
            while True:
                ready = select.select([up, player], [], [])[0]
                if player in ready and not player.recv(4096):
                    return
                if up in ready:
                    chunk = up.recv(1 << 16)
                    if not chunk:
                        return
                    player.sendall(chunk)

    headers_sent = False

    def end_headers(self):
        super().end_headers()
        self.headers_sent = True

    def not_running(self, p, path):
        name = Names.load()[2][p.n]["name"].replace("&", "&amp;").replace("<", "&lt;")
        if path != "/dashboard":
            return self.send(503, f"XCstream is not running for {name} right now\n", "text/plain; charset=utf-8")
        self.send(503, "<!doctype html><html lang=en><meta charset=utf-8><meta http-equiv=refresh content=3>"
                  f"<title>{name}</title><style>html{{background:#0a0d0f}}body{{font:16px/1.5 system-ui,sans-serif;color:#dfe7ea;margin:15vh auto;max-width:30em;padding:0 20px}}"
                  "img{width:220px}</style><img src=/logo-dark.svg alt=XCstream>"
                  f"<p>The dashboard for <b>{name}</b> is off right now. XCstream only runs it while the Live screen is up, "
                  "so finish or leave Setup first. This page opens it by itself.</p></html>", "text/html; charset=utf-8")

    def fetch(self, p, up, path, target, headers):
        """The playlist, the guide and his dashboard."""
        with contextlib.closing(up):
            up.putrequest(self.command, target, skip_accept_encoding=True)
            for k, v in headers:
                up.putheader(k, v)
            up.endheaders()
            r = up.getresponse()
            if self.command == "GET" and r.status == 200 and path in ("/", "/dashboard", "/playlist.m3u"):
                body, slug = r.read(), Names.load()[2][p.n]["slug"]
                if path == "/playlist.m3u":
                    body = self.playlist(p, slug, body)
                else:  # his page asks for /api/...; from here that is /<provider>/api/...
                    body = re.sub(rb"""(["'`])/(?=api/)""", lambda m: m[1] + b"/" + slug.encode() + b"/", body)
                keep = ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy")
                return self.send(200, body, r.getheader("Content-Type"), extra=[(k, v) for k, v in r.getheaders() if k.lower() in keep])
            self.send_response(r.status)
            rewritten = r.status == 200 and path in ("/", "/dashboard", "/playlist.m3u")   # HEAD: our copy's size differs
            for k, v in r.getheaders():
                if k.lower() not in ("connection", "keep-alive", "transfer-encoding", "server", "date") \
                        and not (rewritten and k.lower() == "content-length"):
                    self.send_header(k, v)
            if rewritten or r.getheader("Content-Length") is None:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            while chunk := r.read(1 << 16):
                self.wfile.write(chunk)

    def playlist(self, p, slug, body):
        """Point the playlist's stream and guide links at this page's port, at
        whatever address the player used to get here."""
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or f"127.0.0.1:{PORT}"
        scheme = "https" if self.headers.get("X-Forwarded-Proto", "") == "https" else "http"
        base = f"{scheme}://{host}/{slug}".encode()
        key = f"?key={Names.key()}".encode() if LOGIN_ON else b""
        streams, dash = p.ports()
        body = re.sub(rb"(?m)^http://[^/\s]+:%d(/watch/\S+)" % streams, lambda m: base + m[1] + key, body)
        return re.sub(rb'http://[^/\s"]+:%d/epg\.xml' % dash, lambda m: base + b"/epg.xml" + key, body)

    def websocket(self):
        # A browser says which page is connecting. Only this one may.
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc not in (self.headers.get("Host"), self.headers.get("X-Forwarded-Host")):
            return self.send(403, json.dumps({"error": "not from this page"}))
        n = dict(parse_qsl(urlsplit(self.path).query)).get("provider", "1")
        term = next((p.term for p in PROVIDERS if str(p.n) == n), None)
        if not term:
            return self.send(404, json.dumps({"error": "no such provider"}))
        key = self.headers.get("Sec-WebSocket-Key", "").encode()
        accept = base64.b64encode(hashlib.sha1(key + WS_GUID).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        if "tty" in self.headers.get("Sec-WebSocket-Protocol", ""):
            self.send_header("Sec-WebSocket-Protocol", "tty")
        self.end_headers()
        self.wfile.flush()
        sock = self.connection
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        viewer = Viewer(sock)
        term.attach(viewer)
        try:
            while not viewer.dead:
                op, data = ws_recv(sock)
                if op == 8:
                    break
                if op == 9:
                    viewer.frame(data, 10)
                    continue
                if op not in (1, 2) or not data:
                    continue
                kind, body = data[:1], data[1:]
                if kind == b"0":
                    term.write(body)
                elif kind in (b"1", b"{"):
                    try:
                        size = json.loads(body if kind == b"1" else data)
                        term.resize(size["columns"], size["rows"])
                    except (ValueError, KeyError, TypeError):
                        pass
        except (ConnectionError, OSError):
            pass
        finally:
            term.detach(viewer)
            viewer.close()
            self.close_connection = True


def main():
    import faulthandler
    faulthandler.register(signal.SIGUSR1, all_threads=True)  # `kill -USR1` prints every thread's stack
    for p in PROVIDERS:
        p.start()
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"[xcweb] web page on port {PORT}, {COUNT} provider{'s' if COUNT > 1 else ''}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
