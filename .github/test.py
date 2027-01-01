"""Starts the image the way a user does, and looks at it from outside. Usage: test.py IMAGE

First with an empty data folder, then with the settings of two made-up providers whose
playlists are files, so that no provider on the internet is asked. The terminal is read
through the page, as a browser does. Needs websocket-client and pyte."""
import json, subprocess, sys, threading, time, urllib.request

import pyte, websocket

PAGE, FIRST, HOST = 7681, 5004, "127.0.0.1"

# Runs in the container, as the user XCstream has.
PREPARE = """
import json, os
data = os.environ.get("XC_DATA", "/data")
def provider(name, **more):
    ids = [f"{name.lower()}{i}" for i in (1, 2)]
    with open(f"{data}/{name}.m3u", "w") as f:
        f.write("#EXTM3U\\\\n" + "".join(f'#EXTINF:-1 tvg-id="{i}",{name} {i}\\\\nhttp://127.0.0.1:9/{i}.ts\\\\n' for i in ids))
    with open(f"{data}/{name}.xml", "w") as f:
        f.write("<tv>" + "".join(f'<channel id="{i}"><display-name>{i}</display-name></channel>'
            f'<programme start="20200101000000 +0000" stop="20400101000000 +0000" channel="{i}"><title>Show of {i}</title></programme>' for i in ids) + "</tv>")
    return dict(more, live_source="m3u", m3u_path=f"{data}/{name}.m3u", epg_source="xmltv", xmltv_path=f"{data}/{name}.xml")
os.makedirs(f"{data}/providers/second")
with open(f"{data}/providers/second/XCstream.json", "w") as f:
    json.dump(provider("Second", log_file=f"{data}/providers/second/XCstream.log", buffer_dir=f"{data}/providers/second/buffer"), f)
with open(f"{data}/XCstream.json", "w") as f:
    json.dump(provider("First", provider_name="First", providers=[{"name": "Second", "folder": "second"}]), f)
""".replace("\\\\", "\\").replace("FIRST", str(FIRST))

ZOMBIES = """
import glob
for f in glob.glob("/proc/[0-9]*/stat"):
    try: s = open(f).read()
    except OSError: continue
    if s.rsplit(")", 1)[1].split()[0] == "Z": print(s)
"""


def docker(*args, text=None):
    r = subprocess.run(["docker", *args], input=text, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert r.returncode == 0, f"docker {args}: {r.stdout}"
    return r.stdout


def get(port, path):
    return urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=10).read().decode()


def wait(what, check, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if check():
                print("ok:", what, flush=True)
                return
        except (OSError, websocket.WebSocketException):
            pass
        time.sleep(1)
    raise AssertionError(f"not seen: {what}")


def screen(seconds=3):
    """What a browser shows that opens the page now."""
    terminal = pyte.Screen(140, 45)
    stream = pyte.ByteStream(terminal)
    ws = websocket.create_connection(f"ws://{HOST}:{PAGE}/ws", timeout=10)
    ws.send(json.dumps({"columns": 140, "rows": 45}))
    threading.Timer(seconds, ws.close).start()
    try:
        while data := ws.recv():
            stream.feed(data)
    except (OSError, websocket.WebSocketException):
        pass
    return "\n".join(terminal.display)


def stop():
    began = time.time()
    docker("stop", "-t", "30", "test")
    took = time.time() - began
    assert took < 15, f"docker stop took {took:.0f} s"
    # 137 would mean that Docker had to kill it.
    assert docker("inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", "test").strip() == "false 0"
    assert "was ended" not in docker("logs", "test"), "XCstream did not end by itself"
    print(f"ok: stopped in {took:.1f} s", flush=True)


def main(image):
    docker("run", "-d", "--init", "--name", "test", "-p", f"{PAGE}:7681", "-p", f"{FIRST}:{FIRST}", "-p", f"{FIRST + 1}:{FIRST + 1}",
           "-e", "PUID=1000", "-e", "PGID=1000", "-e", f"XC_M3U_HOST={HOST}", "-e", "XC_COAXIAL=", "-e", "XC_M3U_PATH=", "-e", "XC_FFMPEG_PATH=", "-e", "GITHUB_TOKEN", "-v", "test-data:/data", image)
    wait("the page", lambda: 'id="term"' in get(PAGE, "/") and get(PAGE, "/xterm.js"))
    wait("the first setup", lambda: "XCstream Initial Setup" in screen() and json.loads(get(PAGE, "/api/state"))["mode"] == "initial")
    docker("exec", "-i", "-u", "1000:1000", "test", "python3", "-", text=PREPARE)
    stop()

    docker("start", "test")
    links = lambda: json.loads(get(PAGE, "/api/state"))["providers"]
    wait("the passwords", lambda: len({p["password"] for p in links()} - {""}) == 2)
    for p in links():
        name, key = p["name"], "?password=" + p["password"]
        wait(f"the playlist of {name}", lambda: f"http://{HOST}:{FIRST}/" in (m3u := get(FIRST + 1, p["at"] + "/playlist.m3u" + key)) and f",{name} " in m3u)
        wait(f"the guide of {name}", lambda: f"Show of {name.lower()}1" in get(FIRST + 1, p["at"] + "/epg.xml" + key))
    wait("both names in the terminal", lambda: all(f" {n} " in screen().splitlines()[0] for n in ("1 First", "2 Second")))
    assert [(p["name"], p["user"]) for p in links()] == [("First", "first"), ("Second", "second")], links()
    # Initial Setup again, and out of it: the settings are as they were.
    saved, post = (lambda: docker("exec", "test", "sha256sum", "/data/XCstream.json", "/data/providers/second/XCstream.json")), lambda mode: urllib.request.urlopen(
        urllib.request.Request(f"http://{HOST}:{PAGE}/api/mode", json.dumps({"mode": mode}).encode(), {"Content-Type": "application/json"}), timeout=10).read()
    before = saved()
    post("initial-setup")
    wait("Initial Setup again", lambda: "XCstream Initial Setup" in screen() and "Q Quit" in screen() and json.loads(get(PAGE, "/api/state"))["mode"] == "initial-setup")
    post("live")
    wait("the channels after it", lambda: json.loads(get(PAGE, "/api/state"))["mode"] == "live" and " 1 First " in screen().splitlines()[0])
    assert saved() == before, "the settings changed"
    logs = docker("logs", "test")
    assert "[main] " in logs and "[second] " in logs, "a log is missing in docker logs"
    assert "the web page stopped" not in logs
    others = docker("exec", "test", "find", "/data", "(", "!", "-uid", "1000", "-o", "!", "-gid", "1000", ")")
    assert not others, f"not owned by PUID and PGID: {others}"
    assert not (dead := docker("exec", "-i", "test", "python3", "-", text=ZOMBIES)), f"zombies: {dead}"
    stop()


try:
    main(sys.argv[1])
finally:
    print(subprocess.run(["docker", "logs", "test"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout)
