"""The web page: a Flask app, served by Gunicorn.

It shows each provider's terminal, switches XCstream between its Live screen and
Setup, and lists the links for players. No playlist, guide or video passes through
here. The page is on its own port and, through front.py, on every provider's, so
everything it loads is under /xc/, which XCstream doesn't use. Restarting it does
not affect XCstream."""
import os, socket, struct, threading
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_from_directory
from flask_sock import Sock
from simple_websocket import ConnectionClosed

import providers
from providers import HOST_IP, PROVIDERS

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    IMAGE = open(os.path.join(HERE, "VERSION")).read().strip() or "local"
except OSError:
    IMAGE = "local"

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 65536
app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": 25, "max_message_size": 1 << 20}
sock = Sock(app)


def without_prefix(wsgi):
    def call(environ, start):
        if environ["PATH_INFO"].startswith("/xc/"):
            environ["PATH_INFO"] = environ["PATH_INFO"][3:]
        return wsgi(environ, start)
    return call


app.wsgi_app = without_prefix(app.wsgi_app)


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


def body():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


# ---------------------------------------------------------------- pages
@app.get("/")
@app.get("/dashboard")
@app.get("/dashboard/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")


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
    return jsonify(image=IMAGE, host=HOST_IP, front=providers.FRONT, providers=[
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


# Every open terminal holds one of Gunicorn's threads (500, see xc-entrypoint).
# Stop short of that, so the page and its health check always have some left.
room = threading.BoundedSemaphore(450)


@sock.route("/ws")
def terminal(ws):
    if room.acquire(blocking=False):
        try:
            show(ws)
        finally:
            room.release()


def show(ws):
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
        try:
            term.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        term.close()
