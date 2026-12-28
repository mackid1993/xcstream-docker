"""The providers, as set in .env, and the state of the XCstream each one runs.

Each provider is one XCstream with its own settings, home folder and two ports:
one for streams, one for its playlist, guide and dashboard. Players connect to
the streams directly; see front.py for the other port."""
import json, os, re, signal, threading, time

DATA = os.environ.get("XC_DATA", "/data")
RUN = os.environ.get("XC_RUN", "/run/xc")
PROGRAM = os.environ.get("XC_INSTALL", "/data/program")
HOST_IP = os.environ.get("HOST_IP", "").strip()
PAGE_PORT = int(os.environ.get("WEB_PORT", "7681"))
MOST = 40
# Set by docker-compose.yml, which points each playlist port at front.py.
FRONT = os.environ.get("PAGE_ON_PLAYLIST_PORTS", "").strip().lower() == "true"
# Folder names that are taken, or that Windows refuses (the folder may be shared).
NOT_A_FOLDER = {"program", "home", "providers", "con", "prn", "aux", "nul"} | {f"{d}{i}" for d in ("com", "lpt") for i in range(10)}


def front_port(n):
    """Where front.py listens for provider n, inside the container. The numbers
    are odd because docker-compose.yml has to build them without arithmetic."""
    return 300 if n == 1 else 30000 + n


def folder(n, name):
    """The provider's folder: its name with everything but A-Z, a-z and 0-9
    removed, so it is safe in Linux, in Windows and in every script here."""
    safe = re.sub(r"[^A-Za-z0-9]", "", name)[:60]
    return f"Provider{n}" if not safe or safe.lower() in NOT_A_FOLDER else safe


class Provider:
    """Everything a provider has is in one folder named after it: its settings,
    its log and the home folder its XCstream runs with."""

    def __init__(self, n, name, stream=None, playlist=None, error="", home=None):
        self.n, self.name, self.error = n, name, error
        self.fixed = (stream, playlist) if stream else None
        self.dir = os.path.join(DATA, folder(n, name))
        self.home = home or os.path.join(self.dir, "home")
        self.cfg = os.path.join(self.dir, "XCstream.json")
        self.run = os.path.join(RUN, str(n))
        self.socket = os.path.join(self.run, "terminal.sock")
        self.quiet_since = None

    def ports(self):
        """(streams, playlist and dashboard): from .env, else what Setup says."""
        if self.fixed:
            return self.fixed
        try:
            d = json.load(open(self.cfg))
        except (OSError, ValueError):
            d = {}
        out = []
        for key, default in (("proxy_port", 5004), ("dashboard_port", 5005)):
            try:
                out.append(int(os.environ.get("XC_" + key.upper()) or d.get(key) or default))
            except (ValueError, TypeError, AttributeError):
                out.append(default)
        return tuple(out)

    def env(self):
        """XCstream's own documented variables; its settings file is not touched."""
        env = {k: v for k, v in os.environ.items() if v or not k.startswith("XC_")}   # left empty in .env: not set
        if self.n != 1:   # two providers must not share these
            env.pop("XC_LOG_FILE", None)
            env.pop("XC_BUFFER_DIR", None)
        # XC_SOMETHING_2 is XC_SOMETHING for provider 2 only.
        numbered = {k: re.fullmatch(r"(XC_[A-Z0-9_]*[A-Z])_(\d+)", k) for k in env}
        for k, m in numbered.items():
            if m:
                v = env.pop(k)
                if int(m[2]) == self.n:
                    env[m[1]] = v
        env.update(HOME=self.home, XC_CONFIG=self.cfg, XC_RUN=self.run, XC_PROVIDER=str(self.n))
        if self.fixed:
            env["XC_PROXY_PORT"], env["XC_DASHBOARD_PORT"] = map(str, self.fixed)
            if HOST_IP:
                env["XC_M3U_HOST"] = HOST_IP
        return env

    def wanted(self):
        try:
            return open(os.path.join(self.run, "want")).read().strip()
        except OSError:
            return "live"

    def mode(self, procs, listening):
        if self.error:
            return "error"
        mine = [argv for _, argv in procs if self.cfg in argv]
        if any("--setup" in a for a in mine):
            return "setup"
        if not os.path.exists(self.cfg):
            return "initial"
        if mine and self.ports()[1] in listening:
            self.quiet_since = None
            return "live"
        # Running without its ports open. That is normal while it loads its
        # source. It stays that way when XCstream can't use its saved settings
        # (a playlist that is gone, say) and has opened its own setup instead.
        if not mine:
            self.quiet_since = None
            return "starting"
        self.quiet_since = self.quiet_since or time.time()
        return "asking" if time.time() - self.quiet_since > 60 else "starting"

    def redoing(self):
        """First-time setup is running again; its old settings are waiting in a backup."""
        return not os.path.exists(self.cfg) and os.path.exists(self.cfg + ".redo")

    def switch(self, mode):
        # Setup and first-time setup ignore SIGINT and have nothing to finish,
        # so only a running XCstream gets time for its own clean shutdown.
        patience = 10 if self.mode(running(), listening()) == "live" else 2
        # Listed before the new screen is asked for, so that one is never stopped.
        pids = {pid for pid, argv in running() if self.cfg in argv}
        with open(os.path.join(self.run, "want.tmp"), "w") as f:
            f.write(mode + "\n")
        os.replace(os.path.join(self.run, "want.tmp"), os.path.join(self.run, "want"))

        def send(sig, to):
            for pid in to:
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass

        def escalate():
            for sig, wait in ((signal.SIGTERM, patience), (signal.SIGKILL, 5)):
                deadline = time.time() + wait
                while time.time() < deadline:
                    left = {pid for pid, _ in running()} & pids
                    if not left:
                        return
                    time.sleep(0.25)
                send(sig, left)

        send(signal.SIGINT, pids)  # XCstream's own clean shutdown / Setup cancel
        threading.Thread(target=escalate, daemon=True).start()


def running():
    """[(pid, argv)] of every XCstream."""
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
        if state != "Z" and argv and argv[0].startswith(PROGRAM + "/") and "--config" in argv:
            found.append((int(d), argv))
    return found


def listening():
    """The TCP ports open in this container."""
    ports = set()
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            for r in map(str.split, open(f)):
                if len(r) > 3 and r[3] == "0A":
                    ports.add(int(r[1].rsplit(":", 1)[1], 16))
        except OSError:
            pass
    return ports


def load():
    out, used, folders = [], {PAGE_PORT: "the page"}, {}
    if FRONT:
        used.update({front_port(n): "this container itself" for n in range(1, MOST + 1)})
    for n in range(1, MOST + 1):
        name = " ".join(os.environ.get(f"PROVIDER_{n}", "").split())
        if not name and not any(os.environ.get(f"{k}_PORT_{n}", "").strip() for k in ("STREAM", "PLAYLIST")):
            continue
        name = name or f"Provider {n}"
        ports, error = [], ""
        where = folder(n, name)
        if where.lower() in folders:
            error = f"PROVIDER_{n} and PROVIDER_{folders[where.lower()]} would both use the folder {where}. Give one of them another name."
        folders.setdefault(where.lower(), n)
        for key in (f"STREAM_PORT_{n}", f"PLAYLIST_PORT_{n}"):
            v = os.environ.get(key, "").strip()
            if not v:
                error = error or f"{key} is missing in .env."
            elif not v.isdigit() or not 1 <= int(v) <= 65535:
                error = error or f"{key} is \"{v}\", which is not a port. Use a number from 1 to 65535."
            elif int(v) in used:
                error = error or f"{key} is {v}, which is already used by {used[int(v)]}. Give it a port of its own."
            else:
                used[int(v)] = f"{key}"
                ports.append(int(v))
        out.append(Provider(n, name, error=error) if error else Provider(n, name, *ports))
    # Without any PROVIDER_n (a compose file from an earlier version of this
    # image): one XCstream, on the ports its own Setup says, in the folders it had.
    return out or [Provider(1, "XCstream", home=os.path.join(DATA, "home"))]


PROVIDERS = load()

if __name__ == "__main__":  # for xc-entrypoint: "<number> <folder> <home>" per provider to run; problems on stderr
    import sys
    for p in PROVIDERS:
        if p.error:
            print(f"[xcstream] {p.name} is not started: {p.error}", file=sys.stderr)
        else:
            print(p.n, p.dir, p.home)
