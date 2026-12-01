#!/usr/bin/env python3
"""XCstream web terminal.

Runs XCstream's own terminal screens (through xc-run) in a pseudo-terminal and
serves them to browsers on one port: the page, a small control API and a
websocket carrying the terminal. Every key goes to XCstream unchanged; nothing
on screen is altered. XCstream itself is never modified.

A browser that stops reading (closed tab, dead network) is dropped instead of
being waited for, so a stuck viewer can never stall XCstream."""
import base64, fcntl, hashlib, hmac, json, os, pty, queue, signal, socket, struct, sys, termios, threading, time
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
CFG = os.environ.get("XC_CONFIG", "/data/XCstream/XCstream.json")
RUN = os.environ.get("XC_RUN", "/run/xc")
PORT = int(os.environ.get("WEB_PORT", "7681"))
LOGIN_ON = os.environ.get("WEB_LOGIN", "false").strip().lower() in ("1", "true", "yes", "on")
LOGIN_FILE = os.environ.get("WEB_LOGIN_FILE", "/data/web-login.json")
CHILD = os.environ.get("XC_RUNNER", "/usr/local/bin/xc-run")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css"}
HISTORY_MAX = 256 * 1024      # screen replay for a browser that connects later
CLIENT_BACKLOG_MAX = 4 << 20  # a viewer this far behind is dropped
WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # RFC 6455


# ---------------------------------------------------------------- terminal
class Terminal:
    def __init__(self, argv):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.execv(argv[0], argv)
            finally:
                os._exit(127)
        self.resize(140, 40)
        self.lock = threading.Lock()
        self.clients = set()
        self.history = bytearray()
        threading.Thread(target=self._read, daemon=True).start()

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
        _, status = os.waitpid(self.pid, 0)
        print(f"[xcweb] terminal session ended ({status})", flush=True)
        os._exit(0)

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
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


TERM = None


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


# ---------------------------------------------------------------- XCstream state
def xc_procs():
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
        if state != "Z" and argv and os.path.basename(argv[0]).lower().startswith("xcstream") and "--config" in argv:
            found.append((int(d), argv))
    return found


def dashboard_port():
    if os.environ.get("XC_DASHBOARD_PORT"):
        return int(os.environ["XC_DASHBOARD_PORT"])
    try:
        return int(json.load(open(CFG)).get("dashboard_port", 5005))
    except (OSError, ValueError, TypeError):
        return 5005


def state():
    procs = xc_procs()
    if any("--setup" in a for _, a in procs):
        mode = "setup"
    elif not os.path.exists(CFG):
        mode = "initial"
    elif procs:
        mode = "live"
    else:
        mode = "starting"
    return {"mode": mode, "dashboard_port": dashboard_port()}


def switch(mode):
    os.makedirs(RUN, exist_ok=True)
    with open(os.path.join(RUN, "want.tmp"), "w") as f:
        f.write(mode + "\n")
    os.replace(os.path.join(RUN, "want.tmp"), os.path.join(RUN, "want"))
    procs = xc_procs()
    for pid, _ in procs:
        try:
            os.kill(pid, signal.SIGINT)  # XCstream's own clean shutdown / Setup cancel
        except OSError:
            pass

    def escalate():
        for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
            deadline = time.time() + wait
            while time.time() < deadline:
                left = {p for p, _ in xc_procs()} & {p for p, _ in procs}
                if not left:
                    return
                time.sleep(0.25)
            for pid in left:
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass

    threading.Thread(target=escalate, daemon=True).start()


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


PUBLIC = {"/login", "/login.html", "/api/login-state", "/api/login", "/api/login-setup", "/api/logout"}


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

    def send(self, code, body, ctype="application/json", cookie=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "") == "https" else ""
            age = Login.DAYS * 86400 if cookie else 0
            self.send_header("Set-Cookie", f"{Login.COOKIE}={cookie}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{secure}")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        # Always consume the body, even for a request we turn down: anything left
        # unread on a kept-alive connection would be parsed as the next request.
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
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

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if not self.authed(path):
            return
        if path == "/ws" and self.headers.get("Upgrade", "").lower() == "websocket":
            return self.websocket()
        if path == "/api/state":
            return self.send(200, json.dumps(state()))
        if path == "/api/login-state":
            user = self.signed_in()
            return self.send(200, json.dumps({"enabled": LOGIN_ON, "configured": bool(LOGIN_ON and Login.load()),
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
            switch(mode)
            return self.send(200, json.dumps({"ok": True}))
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
                    if Login.load():
                        return self.send(409, json.dumps({"error": "A login already exists. Sign in instead."}))
                else:
                    if Login.throttled(ip):
                        return self.send(429, json.dumps({"error": "Too many attempts. Wait a few minutes."}))
                    cur = Login.load()
                    acct = None
                    if cur and Login.check(cur["username"], str(d.get("current_password", ""))):
                        acct = Login.save(user, pw)  # a new secret also signs out every other browser
                if path == "/api/login-setup":
                    acct = Login.save(user, pw)
            if not acct:
                Login.failed(ip)
                return self.send(401, json.dumps({"error": "Your current password is wrong."}))
            return self.send(200, json.dumps({"ok": True}), cookie=Login.token(acct))
        return self.send(404, json.dumps({"error": "not found"}))

    def websocket(self):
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
        TERM.attach(viewer)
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
                    TERM.write(body)
                elif kind in (b"1", b"{"):
                    try:
                        size = json.loads(body if kind == b"1" else data)
                        TERM.resize(size["columns"], size["rows"])
                    except (ValueError, KeyError, TypeError):
                        pass
        except (ConnectionError, OSError):
            pass
        finally:
            TERM.detach(viewer)
            viewer.close()
            self.close_connection = True


def main():
    global TERM
    import faulthandler
    faulthandler.register(signal.SIGUSR1, all_threads=True)  # `kill -USR1` prints every thread's stack
    TERM = Terminal([CHILD])
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"[xcweb] web terminal on port {PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
