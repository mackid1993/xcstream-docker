#!/usr/bin/env python3
"""Runs each provider's XCstream in a terminal of its own.

This is all that XCstream needs to run. The web page is a separate program that
connects here (over a socket file per provider) to show a terminal, so the page
can stop or restart without XCstream or anyone watching noticing. Every key
goes to XCstream unchanged; nothing on screen is altered.

From here to the page: the terminal's output, as it is. From the page: frames of
one byte (0 = keys, 1 = window size as JSON), a 4-byte length and the content."""
import fcntl, json, os, pty, queue, socket, struct, sys, termios, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from providers import PROVIDERS

RUNNER = "/usr/local/bin/xc-run"
HISTORY_MAX = 256 * 1024      # screen replay for a browser that connects later
CLIENT_BACKLOG_MAX = 4 << 20  # a viewer this far behind is dropped


class Viewer:
    """One browser. Output is queued and sent by its own thread; a viewer that
    falls too far behind is disconnected so it cannot hold anyone else up."""

    def __init__(self, sock):
        self.sock, self.q, self.backlog, self.dead = sock, queue.Queue(), 0, False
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
        while (data := self.q.get()) is not None:
            self.backlog -= len(data)
            try:
                self.sock.sendall(data)
            except OSError:
                break
        self.close()

    def close(self):
        if not self.dead:
            self.dead = True
            self.q.put(None)
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Terminal:
    def __init__(self, provider):
        self.p = provider
        self.size = (140, 40)
        self.lock = threading.Lock()
        self.clients = set()
        self.history = bytearray()
        self._spawn()
        threading.Thread(target=self._run, daemon=True).start()
        if os.path.exists(provider.socket):
            os.remove(provider.socket)
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(provider.socket)
        os.chmod(provider.socket, 0o600)
        self.server.listen(16)
        threading.Thread(target=self._accept, daemon=True).start()

    def _spawn(self):
        env = self.p.env()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.execve(RUNNER, [RUNNER], env)
            finally:
                os._exit(127)
        self.resize(*self.size)

    def _run(self):
        # xc-run only ends when the container stops. If it ever dies, start it
        # again by itself, so one provider never takes the others down.
        while True:
            self._read()
            _, status = os.waitpid(self.pid, 0)
            fd, self.fd = self.fd, -1   # keys typed from here on go nowhere
            os.close(fd)
            if self.p.wanted() == "stop":
                return
            print(f"[xcstream] {self.p.name}: terminal ended ({status}); starting it again", flush=True)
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

    def write(self, data):
        while data:
            try:
                data = data[os.write(self.fd, data):]
            except OSError:
                return

    def resize(self, cols, rows):
        cols, rows = max(20, min(int(cols), 500)), max(5, min(int(rows), 200))
        self.size = (cols, rows)
        try:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        except OSError:
            pass

    def _accept(self):
        while True:
            sock, _ = self.server.accept()
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        viewer = Viewer(sock)
        with self.lock:
            viewer.push(b"\x1b[0m" + bytes(self.history))
            self.clients.add(viewer)
        try:
            with sock.makefile("rb") as f:
                while len(head := f.read(5)) == 5:
                    kind, n = struct.unpack(">BI", head)
                    if n > 1 << 20:
                        break
                    body = f.read(n)
                    if kind == 0:
                        self.write(body)
                    elif kind == 1:
                        try:
                            size = json.loads(body)
                            self.resize(size["columns"], size["rows"])
                        except (ValueError, KeyError, TypeError):
                            pass
        except OSError:
            pass
        finally:
            with self.lock:
                self.clients.discard(viewer)
            viewer.close()
            sock.close()


if __name__ == "__main__":
    terminals = [Terminal(p) for p in PROVIDERS if not p.error]
    print("[xcstream] running: " + (", ".join(t.p.name for t in terminals) or "nothing"), flush=True)
    while True:
        time.sleep(3600)
