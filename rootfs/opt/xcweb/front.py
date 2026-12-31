"""Puts this page on each provider's own port.

XCstream answers on that port with the provider's playlist and guide, and with a
small dashboard of its own. This listens in front of it. A browser that opens the
port, or its /dashboard, gets this page with XCstream's terminal; every other
request goes to XCstream, with the player's address in X-Forwarded-For so that it can tell
players apart, and its answer comes back byte for byte. Channels play
from the other port, which players reach directly. If this stops, they keep playing.

docker-compose.yml points each playlist port here and sets PAGE_ON_PLAYLIST_PORTS."""
import asyncio, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from providers import PAGE_PORT, PROVIDERS, front_port

PAGE = (b"/", b"/dashboard", b"/dashboard/")
NOT_RUNNING = b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: text/plain\r\nContent-Length: 24\r\nConnection: close\r\n\r\nXCstream is not running\n"


def headers(head):
    out = {}
    for line in head.split(b"\r\n")[1:]:
        k, _, v = line.partition(b":")
        out[k.strip().lower()] = v.strip()
    return out


async def copy(r, w):
    """Until r ends; then w is told that nothing more is coming."""
    while data := await r.read(262144):
        w.write(data)
        await w.drain()
    if w.can_write_eof():
        w.write_eof()


async def answer(p, r, w):
    up = back = None
    try:
        while True:
            try:
                head = await r.readuntil(b"\r\n\r\n")
            except asyncio.IncompleteReadError:
                break
            line = head.split(b"\r\n", 1)[0].split(b" ")
            path = line[1].split(b"?", 1)[0] if len(line) > 1 else b""
            h = headers(head)
            upgrade = b"upgrade" in h.get(b"connection", b"").lower()
            ours = path in PAGE or path.startswith(b"/xc/")
            if ours and up:   # an open connection to XCstream, and now the page is wanted
                back.cancel()
                up.close()
                up = None
            if not up:
                try:
                    ur, up = await asyncio.open_connection("127.0.0.1", PAGE_PORT if ours else p.ports()[1])
                except OSError:
                    w.write(NOT_RUNNING)
                    await w.drain()
                    break
                back = asyncio.create_task(copy(ur, w))
                back.add_done_callback(lambda t, w=w: (t.cancelled() or t.exception(), None if t.cancelled() else w.close()))
            if ours and not upgrade:   # one request per connection, so the next one is looked at again
                rest = [l for l in head[:-4].split(b"\r\n") if not l.lower().startswith(b"connection:")]
                head = b"\r\n".join(rest + [b"Connection: close", b"", b""])
            if not ours:
                rest = [l for l in head[:-4].split(b"\r\n") if not l.lower().startswith(b"x-forwarded-for:")]
                head = b"\r\n".join(rest + [b"X-Forwarded-For: " + w.get_extra_info("peername")[0].encode(), b"", b""])
            up.write(head)
            if upgrade or b"transfer-encoding" in h:
                await copy(r, up)
                break
            left = int(h.get(b"content-length") or 0)
            while left > 0:
                data = await r.read(min(left, 65536))
                if not data:
                    break
                up.write(data)
                await up.drain()
                left -= len(data)
            await up.drain()
        if up and not up.is_closing():
            if up.can_write_eof():
                up.write_eof()
            await asyncio.wait([back])
    except (OSError, ValueError, asyncio.LimitOverrunError):
        pass
    finally:
        for x in (up, w):
            if x:
                x.close()


async def main():
    servers = []
    for p in PROVIDERS:
        if p.fixed:
            servers.append(await asyncio.start_server(lambda r, w, p=p: answer(p, r, w), "0.0.0.0", front_port(p.n), backlog=128))
    # The ports are open; from here on this needs no more rights than XCstream has.
    uid, gid = int(os.environ.get("PUID") or 0), int(os.environ.get("PGID") or 0)
    if uid and os.getuid() == 0:
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)
    if servers:
        await asyncio.gather(*(s.serve_forever() for s in servers))


asyncio.run(main())
