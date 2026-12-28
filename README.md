# XCstream for Docker

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="rootfs/opt/xcweb/static/logo-dark.svg">
  <img src="rootfs/opt/xcweb/static/logo.svg" alt="XCstream" width="420">
</picture>

**This is an unofficial Docker package. XCstream's author is not affiliated
with it and does not support it.** See [CONTRIBUTING](CONTRIBUTING.md).

[XCstream](https://github.com/Xboxilla/XCstream) by **Eyal Benedek**
is a live-stream continuity and MPEG-TS recovery engine: it sits
between your IPTV source and your players, shares one pool of tuners, and
rides out upstream drops instead of handing your player a dead stream.
XCstream is set up and watched through its own terminal interface.

This repository is just a Docker container for it, for Intel/AMD (`amd64`)
and ARM (`arm64`) servers. It runs XCstream on Linux and puts XCstream's own
terminal interface in your browser, so you never need `docker exec`. All
credit for XCstream goes to him; please read
[his README](https://github.com/Xboxilla/XCstream#readme) and
[release notes](https://github.com/Xboxilla/XCstream/blob/main/RELEASE.md).

## What the container does

- **One XCstream per provider.** Set `PROVIDERS` to how many you have. The container downloads XCstream once and runs a separate copy for each, with its own settings, log and tuners, so XCstream itself works exactly as it does with one.
- **One page, one port.** Every provider has a tab with its own XCstream terminal, the live screen and Setup, with the keyboard working as in a terminal. Playlists, guides, streams and XCstream's web dashboards are on the same port.
- **Always the newest XCstream.** It is not in the image. At every start the container checks [XCstream's releases](https://github.com/Xboxilla/XCstream/releases); a newer one is downloaded, checked against the release's `SHA256SUMS`, and tried once before it is put in place. If GitHub can't be reached, the installed copy starts.
- **The right build for your CPU.** XCstream publishes separate Linux packages for `amd64` and `arm64`. The container picks the one for the machine it runs on and checks that the program and its FFmpeg really are built for it.

## Install

You need Docker with Docker Compose v2
([install Docker](https://docs.docker.com/engine/install/)).

**1. Make a folder** named `xcstream` on the machine that runs Docker.

**2. Create two files in it.** Open each one below, copy it, and paste it into
a new file with that exact name:

| File | What you do with it |
|---|---|
| `docker-compose.yml` | Nothing. It stays as it is. |
| `.env` | Your settings. The dot at the start is part of the name. |

<details>
<summary><code>docker-compose.yml</code></summary>

```yaml
# XCstream in Docker.
#
# You do not need to edit this file. Every setting lives in .env next to it:
#   1. Save this file and example.env in one folder, and rename example.env to .env (with the dot).
#   2. Set PROVIDERS, PUID, PGID and TZ in .env.
#   3. Start it from that folder:  docker compose up -d
#   4. Open http://<docker-host-ip>:7681 in a browser and set up each provider.

services:
  xcstream: # The compose file stays as is; your values go in .env
    image: ghcr.io/mackid1993/xcstream-docker:${IMAGE_TAG:-latest} # latest follows every new build. Set IMAGE_TAG to a dated tag (YYYY.MM.DD-N) to stay on one build
    container_name: xcstream
    restart: unless-stopped # Comes back by itself after a crash or a reboot, unless you stopped it on purpose
    stop_grace_period: 30s # Time for XCstream to shut down cleanly

    # ── Network ─────────────────────────────────────────────────────────────
    ports:
      - "${HOST_PORT:-7681}:7681" # The one port for everything: the web page, and every provider's playlist, guide, streams and dashboard

    # ── Settings ────────────────────────────────────────────────────────────
    env_file:
      - .env # Every line of .env reaches the container, so any setting described there works without touching this file
    environment:
      PROVIDERS: "${PROVIDERS:-1}" # How many IPTV providers you have, 1 to 9. Each gets its own XCstream. Left alone it is 1
      PUID: "${PUID:-1000}" # The user XCstream runs as and that owns its files. Left alone it is 1000. The usual values are listed in .env
      PGID: "${PGID:-1000}" # The group that goes with PUID. Left alone it is 1000
      TZ: "${TZ:-UTC}" # Your time zone, for example America/New_York. The times in XCstream's log follow it. Left alone it is UTC
      WEB_LOGIN: "${WEB_LOGIN:-false}" # true puts a login on the web page. Left alone it is false
      # XCstream's own settings (your provider, tuners, buffering and so on) are made on the web page, not here.

    # ── Storage ─────────────────────────────────────────────────────────────
    volumes:
      - ${DATA_DIR:-./data}:/data # Everything XCstream keeps: the program, each provider's settings and log, and its data. Left alone it is a data folder next to this file. Created on first start
```

</details>

<details>
<summary><code>.env</code> (saved from <code>example.env</code>)</summary>

```bash
# =====================================================================================================
# XCstream settings for docker-compose.yml
# =====================================================================================================
# How to use this file:
#   1. Save it in the same folder as docker-compose.yml and name it exactly .env (with the dot).
#   2. Set PROVIDERS, PUID, PGID and TZ below. Every other line works as it is.
#   3. Start XCstream from that folder with:  docker compose up -d
#   4. Open http://<docker-host-ip>:7681 in a browser, for example http://192.168.1.50:7681 , name your
#      providers and press Set up on each one.
#
# This is the only file you edit; docker-compose.yml stays as it is.
# Put each value right after the = sign, with no quotes and nothing after it: a # after a value
# becomes part of the value. A line left empty uses its Default.
# After changing this file, run  docker compose up -d  again.
# =====================================================================================================


# #####################################################################################################
# PART 1: start here
# #####################################################################################################

# ----- PROVIDERS -------------------------------------------------------------------------------------
# How many IPTV providers you have, 1 to 9. Each one gets its own XCstream and its own tab on the page.
# You can change this later. Lowering it stops the extra ones and keeps their settings, so raising it
# again brings them back.
# Default: 1
PROVIDERS=1


# ----- TZ --------------------------------------------------------------------------------------------
# Your time zone as an IANA name. The times in XCstream's log use it.
# Examples: America/New_York, America/Chicago, America/Denver, America/Los_Angeles, Europe/London
# Full list: https://en.wikipedia.org/wiki/List_of_tz_database_time_zones
# Default: UTC
TZ=UTC


# #####################################################################################################
# PART 2: user and permissions
# #####################################################################################################

# ----- PUID and PGID ---------------------------------------------------------------------------------
# The user and group XCstream runs as, and that own every file it writes in DATA_DIR.
#
# How to find the right numbers: on the machine that runs Docker, run  id <your user name>
# and copy them, e.g.  uid=1000(alex) gid=1000(alex)  gives PUID=1000 and PGID=1000.
#
# Usual values:
#   Linux                  PUID=1000  PGID=1000   (Debian, Ubuntu, Fedora, Raspberry Pi OS: the first user)
#   Unraid                 PUID=99    PGID=100    (nobody / users)
#   Synology               PUID=1026  PGID=100    (the first user; check with id)
#   QNAP                   PUID=500   PGID=100    (the first user you create; check with id)
#   TrueNAS SCALE          PUID=568   PGID=568    (the built-in apps user)
#   OpenMediaVault         PUID=1000  PGID=100    (the first user / users)
#   CasaOS, ZimaOS         PUID=1000  PGID=1000   (the first user)
#   Docker Desktop         PUID=1000  PGID=1000   (macOS and Windows; the numbers hardly matter there)
#
# 0 runs XCstream as root, which its author advises against.
# Default: 1000 and 1000
PUID=1000
PGID=1000


# #####################################################################################################
# PART 3: storage and network
# #####################################################################################################

# ----- DATA_DIR --------------------------------------------------------------------------------------
# The folder on this machine that holds everything XCstream keeps. Back it up.
# A relative path counts from the folder the compose file is in. It is created on first start.
# Example: DATA_DIR=/opt/xcstream
# Default: ./data (a data folder next to the compose file)
DATA_DIR=./data


# ----- HOST_PORT -------------------------------------------------------------------------------------
# The port on this machine for the web page and for your players. Change it only if something else
# already uses 7681, for example HOST_PORT=8681. The links on the page follow it by themselves.
# Default: 7681
HOST_PORT=7681


# #####################################################################################################
# PART 4: optional
# #####################################################################################################

# ----- WEB_LOGIN -------------------------------------------------------------------------------------
# A login for the web page.
#   false  no login. Anyone on your network can open the page.
#   true   the page asks for a user name and password. You create them the first time you open it, so
#          open it right after you turn this on. Then copy the playlist and guide links to your
#          players again: with a login on, each link ends in a key.
# Default: false
WEB_LOGIN=false


# ----- IMAGE_TAG -------------------------------------------------------------------------------------
# Which build of this Docker image to pull. This is not XCstream's version: the newest XCstream is
# installed every time the container starts.
#   latest        the newest build; docker compose pull fetches new ones.
#   YYYY.MM.DD-N  one dated build, for example 2026.12.27-2, kept until you change this line.
# The one you are running is shown in the corner of the page.
# Default: latest
IMAGE_TAG=latest
```

</details>

**3. Edit `.env`.** Four settings matter:

| Setting | What to put |
|---|---|
| `PROVIDERS` | How many IPTV providers you have. |
| `PUID` and `PGID` | The user and group that own the files. The usual values are listed in the file. |
| `TZ` | Your time zone, for example `America/New_York`. |

**4. Start it.** In that folder, run:

```bash
docker compose up -d
```

**5. Open the page** at `http://<docker-host-ip>:7681`, for example
`http://192.168.1.50:7681`.

**6. Set up each provider.** Type a name for it and press **Set up**.
XCstream asks where your channels come from, checks your answers, saves them
and starts. The provider turns green when it is running.

**7. Add it to your player.** Copy the provider's **Playlist** link, and its
**Guide** link if you gave XCstream a guide, from the Providers page.

## Using it

The tabs at the top are your providers. On a provider's tab, the bar below
them switches between XCstream's screens:

| Button | What it shows |
|---|---|
| **Live** | XCstream's live screen: tuners, channels, recoveries, recent events. |
| **Setup** | Every XCstream setting. Save with **S**, then **Enter**; leaving without saving discards changes. |
| **Copy playlist link** | The link to give your player. |
| **Dashboard** | XCstream's own web dashboard, in a new tab. XCstream runs it only while the Live screen is up. |

Inside a screen, use the keyboard exactly as XCstream asks. **Ctrl+C** on
the live screen stops that XCstream; it starts again by itself after a few
seconds, and the other providers keep going. Several browsers can watch at
once, and a tab opened later shows the current screen.

To go through XCstream's first-time setup again, use **Run setup again** on
the Providers page. Its
settings are backed up first, and put back if you don't finish.

### Links

A provider's links are made from its name. For one named "My TV":

| Link | What it is |
|---|---|
| `http://<docker-host-ip>:7681/my-tv/playlist.m3u` | Its playlist, for your player. |
| `http://<docker-host-ip>:7681/my-tv/epg.xml` | Its guide, if you gave XCstream one. |
| `http://<docker-host-ip>:7681/my-tv/dashboard` | XCstream's dashboard. |

The streams in the playlist use the same address and port, whichever address
the player used to get it, so there is no Advertised Host to set. If you
rename a provider, its old links keep working.

Inside XCstream you will see other addresses, such as `172.17.0.2:5005`.
Those are the container's own; use the links above instead.

### XCstream's own ports

Each XCstream still has its own two ports inside the container. You only need
them for something that must talk to XCstream directly, such as HDHomeRun or
Direct. To open them, add them under `ports:` in `docker-compose.yml`, for
example `- "5004:5004"` and `- "5005:5005"`:

| Provider | Streams | Dashboard and playlist |
|---|---|---|
| 1 | `5004` | `5005` |
| 2 | `5104` | `5105` |
| 3 | `5204` | `5205` |

and so on, 100 apart. Provider 1's can be changed in its Setup. The others
are fixed, whatever their Setup shows. If you move provider 1 onto a port
another provider uses, restart the container.

### M3U and XMLTV files

If you give XCstream files instead of links, the paths are inside the
container. Put them in `./data` (for example `./data/lineup.m3u`) and enter
`/data/lineup.m3u` in XCstream's Setup.

## Your files

Everything is kept in `./data` beside the compose file:

```
data/
├── program/           # XCstream itself, one copy for every provider
├── XCstream/          # provider 1: XCstream.json (settings) and XCstream.log
├── home/              # provider 1: the home folder its XCstream runs with
├── providers/
│   ├── 2/             # provider 2: XCstream.json, XCstream.log and home/
│   └── 3/             # provider 3, and so on
├── providers.json     # the providers' names
└── web-login.json     # only with WEB_LOGIN=true: the page's login (hashed)
```

Lowering `PROVIDERS` stops the extra ones and keeps their folders, so raising
it again brings them back as they were.

XCstream's log also appears in `docker logs xcstream`, with `[1]`, `[2]` and
so on in front when there is more than one provider.

**Coming from an earlier version of this image?** Nothing to do. Your settings
and log stay where they are and become provider 1; only the program moves to
`program/`. Ports `5004` and `5005` still work if your compose file publishes
them.

## Settings for the container

These go in `.env`. After a change, run `docker compose up -d`.

| Variable | Default | What it does |
|---|---|---|
| `PROVIDERS` | `1` | How many providers you have, 1 to 9. |
| `PUID` / `PGID` | `1000` / `1000` | The user and group XCstream runs as, which own the data folder. The usual values are listed in `example.env`. |
| `TZ` | `UTC` | Time zone for XCstream's log. |
| `DATA_DIR` | `./data` | The folder that holds everything XCstream keeps. |
| `HOST_PORT` | `7681` | The port for the page and your players. |
| `WEB_LOGIN` | `false` | `true` puts a login on the web page. See [Login](#login). |
| `IMAGE_TAG` | `latest` | Which build of this image to pull. Dated tags (`YYYY.MM.DD-N`) stay on one build. |

XCstream's own settings are set in XCstream (the **Setup** button) and kept
in `XCstream.json`. XCstream also reads `XC_...` environment variables, which
override `XCstream.json` (for example `XC_AVAILABLE_TUNERS`); see its
`--help`. While such a variable is set, it wins over what Setup saves. It applies
to every provider.

## Versions and updates

| What | How it updates |
|---|---|
| **XCstream** | Restart the container: `docker compose restart`. It installs the newest release, or keeps the installed one if nothing is newer. |
| **The image** (Ubuntu and the web page) | Rebuilt on the 1st of each month. Update with `docker compose pull && docker compose up -d`. |

XCstream also has an updater of its own. Its notes say it never prompts or
installs anything in Docker, and to keep updating containers the way they
already are, so a restart is all you need.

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

1. Set `WEB_LOGIN=true` in `.env` and run `docker compose up -d`.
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
- **Turn the login off:** set `WEB_LOGIN=false` in `.env` and `docker compose up -d`.
  The saved login stays in `web-login.json` for when you turn it back on.

Players can't sign in, so with the login on, each playlist and guide link ends
in a key (`?key=...`). Copy the links again from the Providers page after you
turn it on. The login covers this page's port only. XCstream's own ports have
no login; keep them on your local network.

## Advanced

<details>
<summary>Build the image yourself</summary>

In a copy of this repository, with your `.env` in it:

```bash
docker build -t ghcr.io/mackid1993/xcstream-docker:latest .
docker compose up -d
```

Compose uses the image you built as long as you don't run
`docker compose pull`.

</details>

## Logo

https://raw.githubusercontent.com/mackid1993/xcstream-docker/main/logo.png

## Credits and license

**XCstream** is made by **Eyal Benedek**:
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

The files in this repository are under the [MIT license](LICENSE), except
XCstream's logo, which is Eyal Benedek's and is used here to identify his
program. The browser terminal uses [xterm.js](https://github.com/xtermjs/xterm.js) (MIT),
downloaded when the image is built; see [NOTICE](NOTICE).
