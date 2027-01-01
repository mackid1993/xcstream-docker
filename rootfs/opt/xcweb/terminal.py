"""Runs XCstream in a terminal, and shows that terminal to the web page.

This is all that XCstream needs to run. The page is a separate program that connects
here over a socket file, so it can stop or restart without XCstream or anyone watching
noticing. Every key goes to XCstream unchanged; nothing on screen is altered.

From here to the page: the terminal's output, as it is. From the page: frames of one
byte (0 = keys, 1 = window size as JSON, 2 = "live", "setup" or "initial-setup"), a 4-byte length and
the content."""
import fcntl, json, os, queue, re, signal, socket, struct, subprocess, sys, termios, threading

PROGRAM = os.environ["XC_BIN"]
CONFIG = os.environ["XC_CONFIG"]
RUN = os.environ["XC_RUN"]
HISTORY_MAX = 256 * 1024      # screen replay for a browser that connects later
BACKLOG_MAX = 4 << 20         # a viewer this far behind is dropped
PATIENCE = 12                 # seconds to end in: several providers can take 9
CLEAR = "\x1b[?1049l\x1b[?25h\x1b[?7h\x1b[r\x1b[0m\x1b[2J\x1b[H"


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
        if self.backlog > BACKLOG_MAX:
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
    def __init__(self):
        self.fd, self.inside = os.openpty()   # kept for good, so what is typed or drawn never has nowhere to go
        self.plain = termios.tcgetattr(self.inside)
        self.plain[3] &= ~termios.ECHO        # the live screen would show keys that are typed while it starts
        self.resize(140, 40)
        self.lock = threading.Lock()          # viewers and history
        self.viewers, self.history, self.switches = set(), bytearray(), {}
        self.turn = threading.Lock()          # what runs, and what is next
        self.mode, self.next, self.process = "", "live", None
        self.stopping, self.hurry = False, threading.Event()

    # ---- XCstream ----
    def run(self):
        while not self.stopping:
            with self.turn:
                self.hurry.clear()
                self.mode, self.next = self.next, "live"
                with open(os.path.join(RUN, "mode"), "w") as f:
                    f.write(self.mode)
                self.say(CLEAR)
                termios.tcsetattr(self.inside, termios.TCSANOW, self.plain)
                termios.tcflush(self.inside, termios.TCIFLUSH)   # keys meant for the screen before
                # Without settings XCstream opens its first setup by itself.
                self.process = subprocess.Popen(
                    ["setsid", "--ctty", PROGRAM, *([f"--{self.mode}"] if self.mode != "live" else []), "--config", CONFIG],
                    stdin=self.inside, stdout=self.inside, stderr=self.inside, cwd=os.path.dirname(CONFIG))
            code = self.process.wait()
            if self.mode == self.next == "live" and not self.stopping:
                self.say(f"\r\n  XCstream stopped (exit {code}). Starting it again in 5 seconds...\r\n")
                print(f"[xcstream] XCstream stopped (exit {code}); starting it again", flush=True)
                self.hurry.wait(5)

    def switch(self, mode):
        with self.turn:
            if mode == self.mode != "live" or (mode != "live" and not os.path.exists(CONFIG)):
                return
            self.next, process = mode, self.process
            self.hurry.set()
        self.end(process)

    def stop(self):
        with self.turn:
            self.stopping, process = True, self.process
            self.hurry.set()
        if process:
            self.end(process)

    @staticmethod
    def end(process):
        process.terminate()
        try:
            process.wait(PATIENCE)
        except subprocess.TimeoutExpired:
            print("[xcstream] XCstream did not end by itself and was ended", flush=True)
            process.kill()

    def say(self, text):
        os.write(self.inside, text.encode())

    # ---- its screen ----
    def read(self):
        while data := os.read(self.fd, 65536):
            with self.lock:
                # Such as a hidden cursor. They are sent once, so whoever joins later is told.
                self.switches.update(re.findall(rb"\x1b\[\?(\d+)([hl])", data))
                cut = data.rfind(b"\x1b[2J")          # full clear: older output is off screen
                if cut >= 0:
                    self.history = bytearray(b"\x1b[H" + data[cut:])
                else:
                    self.history += data
                    if len(self.history) > HISTORY_MAX:
                        drop = len(self.history) - HISTORY_MAX
                        nxt = self.history.find(b"\x1b", drop)  # start on a sequence boundary
                        del self.history[: nxt if nxt >= 0 else drop]
                for v in self.viewers:
                    v.push(data)

    def write(self, data):
        while data:
            data = data[os.write(self.fd, data):]

    def resize(self, cols, rows):
        cols, rows = max(20, min(int(cols), 500)), max(5, min(int(rows), 200))
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    # ---- the page ----
    def serve(self, sock):
        viewer = Viewer(sock)
        with self.lock:
            viewer.push(b"".join(b"\x1b[?%s%s" % s for s in self.switches.items()) + b"\x1b[0m" + self.history)
            self.viewers.add(viewer)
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
                    elif kind == 2 and body in (b"live", b"setup", b"initial-setup"):
                        self.switch(body.decode())
        except OSError:
            pass
        finally:
            with self.lock:
                self.viewers.discard(viewer)
            viewer.close()
            sock.close()

    def listen(self):
        path = os.path.join(RUN, "terminal.sock")
        if os.path.exists(path):
            os.remove(path)
        server = socket.socket(socket.AF_UNIX)
        server.bind(path)
        os.chmod(path, 0o600)
        server.listen(16)
        while True:
            sock, _ = server.accept()
            threading.Thread(target=self.serve, args=(sock,), daemon=True).start()


def main():
    terminal, over = Terminal(), threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: over.set())

    def until_it_ends(work):   # none of the three ends unless something is badly wrong
        try:
            work()
        finally:
            over.set()

    for work in (terminal.read, terminal.listen, terminal.run):
        threading.Thread(target=until_it_ends, args=(work,), daemon=True).start()
    over.wait()
    terminal.stop()


if __name__ == "__main__":
    sys.exit(main())
