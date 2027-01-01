"""The web page: a Flask app, served by Gunicorn.

It shows XCstream's terminal, with buttons for Live, Setup, Initial Setup and Restart, and the links
for players. No playlist, guide or video passes through here.
Restarting it does not affect XCstream."""
import json, os, re, socket, struct, threading
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_from_directory
from flask_sock import Sock
from simple_websocket import ConnectionClosed

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ["XC_CONFIG"]
RUN = os.environ["XC_RUN"]
PORT = int(os.environ["PLAYLIST_PORT"])
try:
    IMAGE = open(os.path.join(HERE, "VERSION")).read().strip() or "local"
except OSError:
    IMAGE = "local"

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 65536
app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": 25, "max_message_size": 1 << 20}
sock = Sock(app)


@app.before_request
def gate():
    if request.path == "/ws":
        # A browser says which page is connecting. Only this one may.
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.headers.get("Host"):
            return jsonify(error="not from this page"), 403
    if request.method == "POST" and not request.is_json:
        return jsonify(error="bad request"), 400   # only our own page's fetch() calls, never a cross-site form


@app.after_request
def headers(r):
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    return r


@app.get("/")
@app.get("/<name>")
def page(name="index.html"):
    return send_from_directory(os.path.join(HERE, "static"), name)


@app.get("/api/health")
def health():
    return jsonify(ok=True)


# ---------------------------------------------------------------- XCstream
def settings(path):
    try:
        d = json.load(open(path, encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def word(d):
    """What players sign in with. XCstream makes it at its first start."""
    return str(d.get("player_password") or "")


def guide(d):
    """Whether it has one, as XCstream decides it."""
    source = d.get("epg_source") or "auto"
    if source in ("none", "xtream"):
        return source == "xtream"
    return bool(d.get("xmltv_path") or source == "auto" and d.get("xtream_epg_enabled"))


def providers():
    """Name and login of each. All are at one port, and the user name says which one a player gets."""
    main = settings(CONFIG)
    first = re.sub(r"[^a-z0-9]+", "-", str(main.get("provider_name") or "").lower()).strip("-")[:30] or "xcstream"   # as in xcstream/frontdoor.py
    while any(isinstance(p, dict) and p.get("folder") == first for p in main.get("providers") or []):
        first += "-1"
    first = main.get("player_user") or first   # one that was chosen in Setup
    found = [{"name": main.get("provider_name") or "Provider 1", "user": first, "password": os.environ.get("XC_PLAYER_PASSWORD") or word(main), "at": "", "guide": guide(main)}]
    for p in main.get("providers") or []:
        try:
            user = p["folder"] + ("-tv" if p["folder"] == "xcstream" else "")   # as in xcstream/frontdoor.py
            theirs = settings(os.path.join(os.path.dirname(CONFIG), "providers", p["folder"], "XCstream.json"))
            user = theirs.get("player_user") or user
            found.append({"name": p["name"], "user": user, "password": word(theirs), "at": "/p/" + user, "guide": guide(theirs)})
        except (TypeError, KeyError):   # edited by hand; XCstream says what is wrong with it
            pass
    return found


def listening(port):
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            for r in map(str.split, open(f)):
                if r[3] == "0A" and int(r[1].rsplit(":", 1)[1], 16) == port:
                    return True
        except OSError:
            pass
    return False


@app.get("/api/state")
def state():
    try:
        mode = open(os.path.join(RUN, "mode")).read()
    except OSError:
        mode = "live"
    if mode not in ("setup", "initial-setup"):
        mode = "initial" if not os.path.exists(CONFIG) else "live" if listening(PORT) else "starting"
    return jsonify(image=IMAGE, host=os.environ.get("XC_M3U_HOST", ""), mode=mode, port=PORT, providers=providers())


def terminal():
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(os.path.join(RUN, "terminal.sock"))
    except OSError:
        s.close()
        raise
    return s


def frame(kind, data):
    return struct.pack(">BI", kind, len(data)) + data


@app.post("/api/mode")
def mode():
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or d.get("mode") not in ("live", "setup", "initial-setup"):
        return jsonify(error="bad request"), 400
    try:
        with terminal() as s:
            s.sendall(frame(2, d["mode"].encode()))
    except OSError:
        return jsonify(error="XCstream's terminal is not running"), 503
    return jsonify(ok=True)


# Every open terminal holds one of Gunicorn's threads (500, see xc-entrypoint).
# Stop short of that, so the page and its health check always have some left.
room = threading.BoundedSemaphore(450)


@sock.route("/ws")
def screen(ws):
    if room.acquire(blocking=False):
        try:
            show(ws)
        finally:
            room.release()


def show(ws):
    try:
        term = terminal()
    except OSError:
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

    threading.Thread(target=output, daemon=True).start()
    try:
        while True:
            data = ws.receive()
            # A text message is the window's size, a binary one is keys.
            term.sendall(frame(1, data.encode()) if isinstance(data, str) else frame(0, data))
    except (OSError, ConnectionClosed):
        pass
    finally:
        try:
            term.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        term.close()
