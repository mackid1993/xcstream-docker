# XCstream for Docker

<img src="logo.png" alt="" width="96" align="right">

**This is an unofficial Docker package. XCstream's author is not affiliated
with it and does not support it.** See [CONTRIBUTING](CONTRIBUTING.md).

[XCstream](https://github.com/Xboxilla/XCstream) by **Eyal Benedek**
(PowerCC) is a live-stream continuity and MPEG-TS recovery engine: it sits
between your IPTV source and your players, shares one pool of tuners, and
rides out upstream drops instead of handing your player a dead stream.
XCstream is set up and watched through its own terminal interface.

This repository is just a Docker container for it, for Intel/AMD (`amd64`)
and ARM (`arm64`) servers. It runs XCstream on Linux and puts XCstream's own terminal interface in your browser, so
you never need `docker exec`. Everything you see on that page is XCstream,
exactly as its author designed it. All credit for XCstream goes to him; please
read [his README](https://github.com/Xboxilla/XCstream#readme) and
[release notes](https://github.com/Xboxilla/XCstream/blob/main/RELEASE.md).

## What the container does

- **Always the newest XCstream, no image update needed.** The image does not
  contain XCstream. At every start it checks
  [XCstream's releases](https://github.com/Xboxilla/XCstream/releases): if
  the newest one is already installed nothing is downloaded; if there is a
  newer one it is downloaded, checked against the release's `SHA256SUMS`,
  tried once, and only then put in place. If GitHub can't be reached, the
  installed copy starts.
- **The right build for your CPU.** XCstream publishes separate Linux
  packages for `amd64` and `arm64`. The container picks the one for the
  machine it runs on and checks that the program and its FFmpeg really are
  built for that CPU before installing them.
- **XCstream's terminal in a browser.** Open the web page and you are in
  XCstream: its live tuner screen, its Setup and its Initial Setup, with the
  keyboard working as in a terminal.
- **Laid out like a normal Linux install.** One folder on your server holds
  XCstream's program with `XCstream.json` and its log beside it, plus the
  home folder where XCstream keeps its own data. Nothing is lost when the
  container is re-created.

## Install

You need Docker with Docker Compose v2
([install Docker](https://docs.docker.com/engine/install/)).

1. Make a folder named `xcstream` and save the
   [`docker-compose.yml`](docker-compose.yml) below in it. Edit `PUID`,
   `PGID` and `TZ` if you like; nothing else needs changing to start.

2. In that folder, start it:

   ```bash
   docker compose up -d
   ```

3. Open **`http://<docker-host-ip>:7681`**. On the first start XCstream's
   own **Initial Setup** appears: answer its questions, it checks your
   settings, saves them, and starts.

<details>
<summary><code>docker-compose.yml</code></summary>

```yaml
########################################
# XCstream in Docker
#
# Save this file in a folder and run: docker compose up -d
# Then open http://<docker-host-ip>:7681 in a browser.
#
# Pulls the pre-built multi-arch image (amd64 and arm64) from GHCR.
# XCstream itself is not in the image: the newest release for your CPU is
# downloaded from https://github.com/Xboxilla/XCstream at every start.
########################################

services:
  xcstream:
    image: ghcr.io/mackid1993/xcstream-docker:latest
    container_name: xcstream
    restart: unless-stopped
    stop_grace_period: 30s   # time for XCstream's own clean shutdown

    ports:
      - "7681:7681"   # XCstream's terminal in your browser
      - "5004:5004"   # XCstream proxy (players stream from here)
      - "5005:5005"   # XCstream dashboard, playlist.m3u and epg.xml

    environment:
      PUID: "1000"         # owner of the files in ./data (Unraid: 99)
      PGID: "1000"         # (Unraid: 100)
      TZ: "UTC"            # your time zone, for XCstream's log, e.g. America/New_York
      WEB_LOGIN: "false"   # "true" puts a login on the web page; you create it on your first visit

    volumes:
      # Everything XCstream keeps: the program, XCstream.json, its log and its
      # data folder. See "Your files" in the README.
      - ./data:/data
```

</details>

## Using it

The bar at the top of the page switches between XCstream's screens:

| Button | What it shows |
|---|---|
| **Live** | XCstream's live screen: tuners, channels, recoveries, recent events. |
| **Setup** | XCstream's Setup, every setting. Save with **S** as XCstream says; leaving without saving discards changes. |
| **Initial Setup** | XCstream's first-run setup, from scratch. Your current settings are backed up first, and put back if you don't finish. |
| **Dashboard ↗** | XCstream's own web dashboard (port `5005`), in a new tab. |

Inside a screen, use the keyboard exactly as XCstream asks. **Ctrl+C** on
the live screen stops XCstream; it starts again by itself after a few
seconds. Several browsers can watch at once, and a tab opened later shows
the current screen.

### Ports

| Port | What it is |
|---|---|
| `7681` | This page (XCstream's terminal in a browser). |
| `5004` | XCstream's proxy. Players and integrations stream from here. |
| `5005` | XCstream's dashboard, `/playlist.m3u` and `/epg.xml`. |

If you change XCstream's ports in its Setup, change the `ports:` lines to
match.

### Two things to know

- **Advertised host.** Inside Docker, XCstream sees the container's own
  address (`172.17.x.x`) and puts it in its playlist, which your players
  can't reach. In **Setup → Network → Advertised host**, enter your server's
  address (for example `192.168.1.50`). Or run the container with
  `network_mode: host` and remove the `ports:` lines.
- **Your M3U and XMLTV files.** XCstream reads local files, and the paths
  you give it are inside the container. Put the files in `./data` (for
  example `./data/lineup.m3u`) and enter `/data/lineup.m3u` in XCstream's
  Setup.

## Your files

Everything is kept in `./data` beside the compose file:

```
data/
├── web-login.json            # only with WEB_LOGIN=true: the page's login (hashed)
├── XCstream/                 # XCstream's program folder, as in his ZIP
│   ├── XCstream-<version>-linux-<arch>
│   ├── bin/ _internal/ notices/ ...   # replaced on update
│   ├── XCstream.json         # XCstream's settings (kept on update)
│   └── XCstream.log          # XCstream's log (kept on update)
└── home/                     # the home folder XCstream runs with
    └── .local/share/XCstream/   # its Slate videos and generated files
```

An update replaces only the files that came from XCstream's previous
package. `XCstream.json`, its log, the backups the **Initial Setup** button
makes (`XCstream.json.bak-<date>`) and anything you put in the folder stay.

XCstream's log also appears in `docker logs xcstream`, together with the
container's own lines (`[xc-update]` says what the update check did).

## Settings for the container

| Variable | Default | What it does |
|---|---|---|
| `PUID` / `PGID` | `0` (root) | The user XCstream runs as and owns `./data`. XCstream's author recommends a dedicated user. On Unraid use `99` / `100`. |
| `TZ` | `UTC` | Time zone for XCstream's log. |
| `WEB_LOGIN` | `false` | `true` puts a login on the web page. See [Login](#login). |

XCstream's own settings are set in XCstream (the **Setup** button) and kept
in `XCstream.json`. XCstream also reads `XC_...` environment variables, which
override `XCstream.json` (for example `XC_AVAILABLE_TUNERS`); see its
`--help`. While such a variable is set, it wins over what Setup saves.

## Versions and updates

| What | How it updates |
|---|---|
| **XCstream** | Restart the container: `docker compose restart`. It installs XCstream's newest release, or keeps the installed one if nothing is newer. |
| **The image** (Ubuntu and the web page) | Rebuilt on the 1st of each month. Update with `docker compose pull && docker compose up -d`. |

To see what a start did:

```bash
docker logs xcstream 2>&1 | grep -E "xc-update|xcstream\]"
```

`XCstream v0.9.10-beta is up to date` means nothing was downloaded;
`downloading`, `checksum verified`, `package is built for linux-arm64` (or
`linux-amd64`) and `installed` mean a new release was put in place.

## Everyday commands

```bash
docker compose up -d                          # start
docker compose restart                        # restart (installs a newer XCstream if there is one)
docker compose pull && docker compose up -d   # update the image
docker compose logs -f                        # follow XCstream's log
docker compose down                           # stop and remove the container (./data stays)
```

## Login

The web page lets anyone who can reach it change XCstream's settings. Keep it
on a trusted network, as XCstream's author advises for XCstream's own ports,
or turn on the page's login:

1. Set `WEB_LOGIN: "true"` in the compose file and run `docker compose up -d`.
2. Open the page right away. It asks you to **create your login**: pick a
   user name and a password (8 characters or more). Until you do, anyone who
   opens the page first could create it, so do this straight after step 1.
3. From then on the page asks you to sign in. A sign-in lasts 30 days in that
   browser. The title bar shows **Change login** and **Sign out**; changing
   the login signs out every other browser.

The password is never stored, only a salted scrypt hash, in
`./data/web-login.json` (readable only by the container's user).

- **Forgot the password:** delete `./data/web-login.json` and open the page;
  it asks you to create a new login.
- **Turn the login off:** set `WEB_LOGIN: "false"` and `docker compose up -d`.
  The saved login stays in `web-login.json` for when you turn it back on.

The login protects this page only. XCstream's own ports (`5004`, `5005`)
have no login; keep them on your local network.

## Advanced

<details>
<summary>Logo for your Docker dashboard</summary>

XCstream has no logo of its own, so this repository has a generic one
(public domain) for dashboards and stacks:

```
https://raw.githubusercontent.com/mackid1993/xcstream-docker/main/logo.png
```

On Unraid's Compose Manager, add it to the service in the compose file:

```yaml
    labels:
      net.unraid.docker.icon: "https://raw.githubusercontent.com/mackid1993/xcstream-docker/main/logo.png"
```

</details>

<details>
<summary>Build the image yourself</summary>

```bash
git clone https://github.com/mackid1993/xcstream-docker
cd xcstream-docker
docker build -t ghcr.io/mackid1993/xcstream-docker:latest .
docker compose up -d
```

Compose uses the image you built as long as you don't run
`docker compose pull`.

</details>

## Credits and license

**XCstream** is made by **Eyal Benedek** (PowerCC):
<https://github.com/Xboxilla/XCstream>. Copyright © 2026 Eyal Benedek, all
rights reserved. XCstream is proprietary and under
[its own license](https://github.com/Xboxilla/XCstream/blob/main/LICENSE-XCSTREAM.md),
which you accept when this container downloads it. Read it: among other
terms, it covers evaluation use, and production use, paid services and
redistribution need his written permission. This repository does not
contain or redistribute XCstream; every copy is downloaded from his official
releases. XCstream bundles Jellyfin FFmpeg and other third-party components
under their own licenses (see `notices/` in the program folder).

This container was made with the author's permission. Thank you to Eyal for
XCstream.

The files in this repository are under the [0BSD license](LICENSE). The
logo is based on
[Broadcast icon](https://commons.wikimedia.org/wiki/File:Broadcast_icon.png)
by Lycopene579, dedicated to the public domain (CC0); it is not XCstream's
logo. The
browser terminal uses [xterm.js](https://github.com/xtermjs/xterm.js) (MIT),
downloaded when the image is built; see [NOTICE](NOTICE).
