# XCstream for Docker, test version

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="rootfs/opt/xcweb/static/logo-dark.svg">
  <img src="rootfs/opt/xcweb/static/logo.svg" alt="XCstream" width="420">
</picture>

**This is an unofficial Docker package of an unofficial version of XCstream.
XCstream's author is not affiliated with either and does not support them.** See
[CONTRIBUTING](CONTRIBUTING.md).

[XCstream](https://github.com/Xboxilla/XCstream) by **Eyal Benedek** sits
between your IPTV source and your players and rides out drops of the source. This
branch makes the image tag `mackid1993`. It runs a
[fork of XCstream](https://github.com/mackid1993/XCstream) that has several
providers in one program, movies, series, catch-up and an Xtream login for
players ([what is different](https://github.com/mackid1993/XCstream/blob/main/FORK.md)).

It is for testing. It was tested with made-up providers only. Try it with one
channel first, and watch how many connections your provider shows. For the
official XCstream, use the tag `latest` and the
[README of that image](https://github.com/mackid1993/xcstream-docker#readme).

## What the container does

- **One XCstream for up to nine providers.** Each has its own login or playlist, guide, tuners, ports and log.
- **Its terminal in your browser.** One page shows XCstream's own terminal and switches it between Live and Setup. If the page stops, your channels keep playing.
- **Nothing in between.** Your players connect to XCstream directly.
- **Always the newest release of the fork.** XCstream is not in the image. At every start the container looks for a newer release, downloads it, checks it against the release's `SHA256SUMS`, and tries it once before it is put in place. If GitHub can't be reached, the installed copy starts.
- **For Intel, AMD and ARM.** The container picks the package for the machine it runs on.

## Read this first: there is no login

The page has no login. Anyone who can reach it can change every setting.
XCstream's ports have none either: **any user name and password are accepted** by
its Xtream login, so anyone who can reach them can play your channels.

- Keep all of these ports on your home network. Never forward them from the internet.
- Your provider logins are in the data folder as plain text, because XCstream has to send them on. Only the account that runs the container should be able to read it.

## Install

You need Docker with Docker Compose. If you already run the normal image, read
[Coming from the normal image](#coming-from-the-normal-image) first.

**1. Make a new folder** on the machine that runs Docker, for example `xcstream-test`.

**2. Create two files in it.** Open each one below, copy it, and paste it into
a new file with that exact name:

| File | What you do with it |
|---|---|
| `docker-compose.yml` | Nothing. It stays as it is. |
| `.env` | Your settings. The dot at the start is part of the name. |

<details>
<summary><code>docker-compose.yml</code></summary>

```yaml
# XCstream in Docker: the test version with several providers in one XCstream.
#
# You do not need to edit this file. Every setting lives in .env next to it:
#   1. Save this file and example.env in one folder, and rename example.env to .env (with the dot).
#   2. Set HOST_IP, PUID, PGID and TZ in .env.
#   3. Start it from that folder:  docker compose up -d
#   4. Open http://<HOST_IP>:7681 in a browser and set up your first provider.

services:
  xcstream: # The compose file stays as is; your values go in .env
    image: ghcr.io/mackid1993/xcstream-docker:${IMAGE_TAG:-mackid1993} # mackid1993 follows every new build of the test version. Set IMAGE_TAG to a dated tag (mackid1993-YYYY.MM.DD-N) to stay on one build
    container_name: xcstream-mackid1993 # Not the name the normal image uses, so both can exist on one machine
    restart: unless-stopped # Comes back by itself after a crash or a reboot, unless you stopped it on purpose
    init: true # A small first process that clears up after programs that ended. XCstream needs one when it runs several providers
    stop_grace_period: 30s # Time for XCstream to shut down cleanly
    shm_size: 6g # The most memory the buffers may use when Storage is set to RAM. A limit, not a reservation: it takes none until something plays, and none at all with Disk

    # ── Settings ────────────────────────────────────────────────────────────
    env_file:
      - .env # Every line of .env reaches the container
    environment:
      XC_M3U_HOST: "${HOST_IP:?Set HOST_IP in .env to this machine's address}" # XCstream puts this address in its playlists, so your players can find it
      FIRST_PORT: "${FIRST_PORT:-5004}" # The first of XCstream's ports. The first provider has this one and the next
      LAST_PORT: "${LAST_PORT:-5021}" # The last of them
      PUID: "${PUID:-1000}" # The user XCstream runs as and that owns its files. Left alone it is 1000. The usual values are listed in .env
      PGID: "${PGID:-1000}" # The group that goes with PUID. Left alone it is 1000
      TZ: "${TZ:-UTC}" # Your time zone, for example America/New_York. The times in XCstream's log follow it. Left alone it is UTC

      # XCstream's own settings, all optional. Each one is explained in .env; left out, XCstream
      # uses what you saved in its Setup.
      # For the first provider only:
      XC_LIVE_SOURCE: "${XC_LIVE_SOURCE:-}" # Where channels come from
      XC_M3U_PATH: "${XC_M3U_PATH:-}" # Playlist link or file
      XC_XTREAM_SERVER: "${XC_XTREAM_SERVER:-}" # Xtream Codes server
      XC_XTREAM_USERNAME: "${XC_XTREAM_USERNAME:-}" # Xtream Codes user name
      XC_XTREAM_PASSWORD: "${XC_XTREAM_PASSWORD:-}" # Xtream Codes password
      XC_EPG_SOURCE: "${XC_EPG_SOURCE:-}" # Where the guide comes from
      XC_XML_PATH: "${XC_XML_PATH:-}" # Guide link or file
      XC_XTREAM_EPG_ENABLED: "${XC_XTREAM_EPG_ENABLED:-}" # Use the login's own guide
      XC_AVAILABLE_TUNERS: "${XC_AVAILABLE_TUNERS:-}" # Channels at the same time
      XC_STANDARD_M3U_ENABLED: "${XC_STANDARD_M3U_ENABLED:-}" # Offer the playlist to players
      XC_DIRECT_ENABLED: "${XC_DIRECT_ENABLED:-}" # Offer Direct to media servers
      XC_BUFFER_DIR: "${XC_BUFFER_DIR:-}" # Buffer folder
      XC_LOG_FILE: "${XC_LOG_FILE:-}" # Log file
      # For every provider:
      XC_EPG_PARSE_DEADLINE: "${XC_EPG_PARSE_DEADLINE:-}" # Seconds allowed for reading a guide
      XC_USE_RAMDISK: "${XC_USE_RAMDISK:-}" # Buffer in memory
      XC_FFMPEG_PATH: "${XC_FFMPEG_PATH:-}" # Your own FFmpeg
      XC_FFPROBE_PATH: "${XC_FFPROBE_PATH:-}" # Your own ffprobe
      XC_LOG_MAX_BYTES: "${XC_LOG_MAX_BYTES:-}" # Largest log size
      XC_VERBOSE_DIAGNOSTICS: "${XC_VERBOSE_DIAGNOSTICS:-}" # Detailed log

    # ── Storage ─────────────────────────────────────────────────────────────
    volumes:
      - ${DATA_DIR:-./data}:/data # Everything XCstream keeps: the program, the settings and logs of all providers, and its data. Left alone it is a data folder next to this file. Created on first start

    # ── Network ─────────────────────────────────────────────────────────────
    ports:
      - "${UI_PORT:-7681}:7681" # The web page
      # XCstream's ports, two for each provider. Players connect to them directly. The numbers are the
      # same outside and inside the container, because XCstream writes its own into the playlists.
      - "${FIRST_PORT:-5004}-${LAST_PORT:-5021}:${FIRST_PORT:-5004}-${LAST_PORT:-5021}"
```

</details>

<details>
<summary><code>.env</code> (saved from <code>example.env</code>)</summary>

```bash
# =====================================================================================================
# XCstream settings for docker-compose.yml, test version with several providers in one XCstream
# =====================================================================================================
# How to use this file:
#   1. Save it in the same folder as docker-compose.yml and name it exactly .env (with the dot).
#   2. Set HOST_IP, PUID, PGID and TZ below. Every other line works as it is.
#   3. Start XCstream from that folder with:  docker compose up -d
#   4. Open http://<HOST_IP>:7681 in a browser, for example http://192.168.1.50:7681 , and answer
#      XCstream's questions about your first provider. More providers are added on the page, in Setup.
#
# This is the only file you edit; docker-compose.yml stays as it is.
# Put each value right after the = sign, without quotes. Don't use # or $ in a value.
# A line left empty uses its Default.
# After changing this file, run  docker compose up -d  again.
# =====================================================================================================


# #####################################################################################################
# PART 1: start here
# #####################################################################################################

# ----- HOST_IP  [REQUIRED] ---------------------------------------------------------------------------
# The address of the machine that runs Docker. XCstream puts it in its playlists, so without it your
# players can't find the channels.
# Find it with  hostname -I  on Linux, in your router's device list, or in your NAS's network settings.
# Example: HOST_IP=192.168.1.50
HOST_IP=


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


# ----- UI_PORT ---------------------------------------------------------------------------------------
# The port for the web page. Change it only if something else already uses 7681.
# Default: 7681
UI_PORT=7681


# ----- FIRST_PORT and LAST_PORT ----------------------------------------------------------------------
# XCstream's ports, from the first to the last. Your players connect to them. Every provider has two:
# one for its channels, and the next one for its playlist and guide. 18 ports are enough for the most
# XCstream can have, nine providers.
#   Provider 1 has 5004 and 5005, provider 2 has 5006 and 5007, and so on up to 5020 and 5021.
#
# Docker opens all of them, so each has to be free. If one is taken, docker compose up -d says
# "port is already allocated". To see what is taken:
#   docker ps --format "{{.Names}}: {{.Ports}}"   what your other containers use
#   ss -ltn                                       everything, on Linux (look at Local Address:Port)
#   lsof -nP -iTCP -sTCP:LISTEN                   everything, on a Mac
# If only a later one is taken, a smaller LAST_PORT is enough: 5009 has room for three providers.
#
# If you change FIRST_PORT, for example to FIRST_PORT=6004 and LAST_PORT=6021, provider 1 moves by
# itself. XCstream does not know the range, though, and still gives a provider you add ports from 5006
# on. So choose its ports yourself: on the page, Setup, Providers, the provider, Settings, Network.
# Take 6006 and 6007 for provider 2, 6008 and 6009 for provider 3, and so on. If you forget it, Links
# for players on the page says so. Leave out 7681, which the page has inside the container.
# Default: 5004 and 5021
FIRST_PORT=5004
LAST_PORT=5021


# #####################################################################################################
# PART 4: XCstream's own settings (optional)
# #####################################################################################################
# You don't need any of these. Setup on the page asks for what XCstream needs and saves it. They are
# here for when you would rather keep a setting in this file.
#
# To use one, remove the # in front of it and set your value.
#   - Those marked "Provider 1 only" are for your first provider. All others are for every provider.
#   - A setting here wins over what you save in Setup, for as long as it is here.
#   - The address and ports are set above. Settings not listed here are in Setup.


# ===== Channels ======================================================================================

# ----- XC_LIVE_SOURCE  [Provider 1 only] -------------------------------------------------------------
# Where the channels come from: m3u for a playlist, xtream for an Xtream Codes login.
# Default: auto (XCstream decides from what you filled in)
#XC_LIVE_SOURCE=xtream

# ----- XC_M3U_PATH  [Provider 1 only] ----------------------------------------------------------------
# Your provider's playlist: a link, or a file inside the container such as /data/lineup.m3u.
# Default: none
#XC_M3U_PATH=http://192.168.1.60/playlist.m3u

# ----- XC_XTREAM_SERVER  [Provider 1 only] -----------------------------------------------------------
# The server address of an Xtream Codes login. It goes with the next two.
# Default: none
#XC_XTREAM_SERVER=http://provider.example:8080

# ----- XC_XTREAM_USERNAME  [Provider 1 only] ---------------------------------------------------------
# The user name of that login.
# Default: none
#XC_XTREAM_USERNAME=myname

# ----- XC_XTREAM_PASSWORD  [Provider 1 only] ---------------------------------------------------------
# Its password. If it has a # or $ in it, enter it on the page under Setup instead.
# Default: none
#XC_XTREAM_PASSWORD=mypassword


# ===== Guide =========================================================================================

# ----- XC_EPG_SOURCE  [Provider 1 only] --------------------------------------------------------------
# Where the guide comes from: xmltv for a guide link or file, xtream for the one your login has.
# Default: auto
#XC_EPG_SOURCE=xtream

# ----- XC_XML_PATH  [Provider 1 only] ----------------------------------------------------------------
# The guide (XMLTV): a link, or a file inside the container such as /data/guide.xml.
# Default: none
#XC_XML_PATH=http://192.168.1.60/guide.xml

# ----- XC_XTREAM_EPG_ENABLED  [Provider 1 only] ------------------------------------------------------
# true uses the guide that comes with your Xtream Codes login.
# Default: false
#XC_XTREAM_EPG_ENABLED=true

# ----- XC_EPG_PARSE_DEADLINE -------------------------------------------------------------------------
# How many seconds XCstream may take to read a guide. If it says "Request timed out" or
# "validation-timeout" for yours, the guide is too large for the default.
# Default: 300
#XC_EPG_PARSE_DEADLINE=600


# ===== Playing =======================================================================================

# ----- XC_AVAILABLE_TUNERS  [Provider 1 only] --------------------------------------------------------
# How many channels can play at the same time, from 1 to 64. Set it to the number of connections
# your provider allows.
# Default: 5
#XC_AVAILABLE_TUNERS=3

# ----- XC_STANDARD_M3U_ENABLED  [Provider 1 only] ----------------------------------------------------
# true gives players the playlist and guide links. Turn it off only if you use Direct alone.
# Default: true
#XC_STANDARD_M3U_ENABLED=false

# ----- XC_DIRECT_ENABLED  [Provider 1 only] ----------------------------------------------------------
# true turns on Direct, for media servers that hand XCstream a channel's address themselves.
# XCstream's KERNEL-MEDIA-SERVER.md, in the program folder, describes it.
# Default: false
#XC_DIRECT_ENABLED=true


# ===== Buffer ========================================================================================

# ----- XC_USE_RAMDISK --------------------------------------------------------------------------------
# true keeps the buffer in memory instead of on disk. It saves wear on a drive and uses more RAM.
# Each channel that plays uses up to the Buffer Size in Setup, 512 MB unless you change it, and gives
# it back when it stops. The most for all of them together is shm_size in docker-compose.yml, 6 GB.
# Nothing is set aside for it. With little memory, leave this off or choose a smaller Buffer Size.
# In a compose file without shm_size, XCstream says RAM but keeps the buffer on disk.
# Default: false
#XC_USE_RAMDISK=true

# ----- XC_BUFFER_DIR  [Provider 1 only] --------------------------------------------------------------
# The folder inside the container for the buffer when it is on disk. Two providers must never share
# one, so each of the others has its own, in its folder in DATA_DIR. Change that one in its Settings.
# Default: a folder inside the container
#XC_BUFFER_DIR=/data/buffer


# ===== Media tools ===================================================================================

# ----- XC_FFMPEG_PATH --------------------------------------------------------------------------------
# Your own copy of FFmpeg, inside the container. XCstream comes with one, so you rarely need this.
# Set it together with the next one.
# Default: the one that comes with XCstream
#XC_FFMPEG_PATH=/data/tools/ffmpeg

# ----- XC_FFPROBE_PATH -------------------------------------------------------------------------------
# Your own copy of ffprobe, from the same FFmpeg.
# Default: the one that comes with XCstream
#XC_FFPROBE_PATH=/data/tools/ffprobe


# ===== Log ===========================================================================================

# ----- XC_LOG_MAX_BYTES ------------------------------------------------------------------------------
# How large the log may get, in bytes. 20971520 is 20 MB.
# Default: 10485760 (10 MB)
#XC_LOG_MAX_BYTES=20971520

# ----- XC_VERBOSE_DIAGNOSTICS ------------------------------------------------------------------------
# true writes much more detail to the log, for tracking down a problem.
# Default: false
#XC_VERBOSE_DIAGNOSTICS=true

# ----- XC_LOG_FILE  [Provider 1 only] ----------------------------------------------------------------
# Where the log is written, inside the container. Set it here and not in Setup, which has no effect on
# it. The other providers have an XCstream.log in their own folder.
# Default: /data/XCstream.log
#XC_LOG_FILE=/data/logs/provider1.log


# #####################################################################################################
# PART 5: the Docker image (optional)
# #####################################################################################################

# ----- IMAGE_TAG -------------------------------------------------------------------------------------
# Which build of this Docker image to pull. This is not XCstream's version: the newest XCstream is
# installed every time the container starts.
#   mackid1993               the newest build of this test version; docker compose pull fetches new ones.
#   mackid1993-YYYY.MM.DD-N  one dated build, kept until you change this line.
# Not latest: that is the normal image, and needs its own docker-compose.yml, .env and data folder.
# The one you are running is shown in the corner of the page.
# Default: mackid1993
IMAGE_TAG=mackid1993
```

</details>

**3. Edit `.env`:**

| Setting | What to put |
|---|---|
| `HOST_IP` | The address of the machine that runs Docker, for example `192.168.1.50`. |
| `PUID` and `PGID` | The user and group that own the files. The usual values are listed in the file. |
| `TZ` | Your time zone, for example `America/New_York`. |

**4. Start it.** In that folder, run:

```bash
docker compose up -d
```

If it says `port is already allocated`, see [Ports](#ports).

**5. Open the page** at `http://<HOST_IP>:7681` and answer XCstream's questions
about your first provider. When it has saved your answers, it starts by itself.

**6. Add it to your player.** Press **Links for players** and copy the playlist
link, or use the Xtream server address with any user name and password.

## Add a provider

1. Press **Setup** on the page. The channels of all providers stop until you leave it.
2. Choose **Providers**, then **Add Provider**, and enter a name. Press Enter once more when it says that your other changes are saved too.
3. The new provider's own Setup opens. Choose its source, guide and tuners, and save.
4. You are back in the first Setup. Press **S**, then **Enter**. Setup closes by itself after 20 seconds, or at once with another Enter, and all providers start.
5. **Links for players** now has the links of the new one. Add it to your player as another playlist or login: the lists of providers are not mixed.

The last page of the new provider's Setup can show links with the container's own
address. Use the ones from **Links for players**. The playlists have the right one.

**Remove**, in the same place, takes a provider off the list. Its folder stays, so
delete that yourself if you don't want to keep it.

## Keys

Every key goes to XCstream. In Live:

| Key | What it does |
|---|---|
| `1` to `9` | That provider. The tabs at the top show the numbers. |
| Left, Right | The provider before or after. |
| `L`, `V`, `C` | Live, movies and series, catch-up. |
| Ctrl+C | Stops XCstream with all providers. It starts again after 5 seconds. |

In Setup, use the arrows and Enter, or a row's number. **Esc** goes back, **S**
and then **Enter** saves, and **Q** leaves without saving.

## Ports

| Port | What it is |
|---|---|
| `7681` | The page. `UI_PORT` in `.env` changes it. |
| `5004`, `5005` | Provider 1: its channels, and its playlist and guide. |
| `5006`, `5007` | Provider 2. |
| up to `5020`, `5021` | Provider 9. |

Docker opens the whole range from `FIRST_PORT` to `LAST_PORT`, so every number in
it has to be free. The numbers are the same inside and outside the container,
because XCstream writes its own into the playlists.

**If one is taken**, there are two ways:

- A later one: use a smaller `LAST_PORT`. `5009` has room for three providers.
- The first ones: use another range, for example `FIRST_PORT=6004` and `LAST_PORT=6021`. Provider 1 moves there by itself and has `6004` and `6005`. XCstream still gives every provider you add ports from `5006` on, so choose its ports yourself, in **Setup**, **Providers**, the provider, **Settings**, **Network**: `6006` and `6007` for provider 2, `6008` and `6009` for provider 3.

If a provider has ports outside the range, **Links for players** says so. In that
case players can't reach it. Leave `7681` out of the range.

The ports of provider 1 always come from `.env`. Its Setup may show other numbers
under Network, and they have no effect.

## Your files

Everything is in `./data` beside the compose file:

```
data/
├── XCstream.json              # settings of provider 1, and the list of the others
├── XCstream.log               # its log
├── providers/
│   └── second/                # one folder for each further provider
│       ├── XCstream.json      # its settings
│       ├── XCstream.log       # its log
│       └── buffer/            # its buffer, when that is on disk
├── home/                      # XCstream's own data
└── program/                   # XCstream itself
```

All logs are also in `docker logs xcstream-mackid1993`: `[main]` is provider 1,
and the others have the name of their folder.

If you give XCstream files instead of links, put them in `./data`, for example
`./data/lineup.m3u`, and enter `/data/lineup.m3u` in Setup.

## Settings

Every setting of the container and those of XCstream that can be in `.env` are
explained there, each with its default. Some of XCstream's are for provider 1
only and are marked so. All others are for every provider. Everything else is in
Setup.

## Updating

| What | How |
|---|---|
| **XCstream** | `docker compose restart` installs the newest release of the fork. |
| **The image** (Ubuntu and the page) | `docker compose pull && docker compose up -d`. This test image is not rebuilt every month as `latest` is. |

## Coming from the normal image

The normal image runs one XCstream for each provider, set up with `PROVIDER_1`,
`STREAM_PORT_1` and `PLAYLIST_PORT_1` in `.env`. This one has its own setup and
takes none of that over.

- **Use a new folder** with the two files above, so that it has its own data folder. If you point it at the old one, your old settings are not used or changed, but the program in it is replaced.
- **Use other ports** if the normal one keeps running. They must differ from every port in its `.env`. For example `UI_PORT=7682`, `FIRST_PORT=6004` and `LAST_PORT=6021`, and read [Ports](#ports) about the providers you add.
- **Do not run both on one login at the same time.** Each of them would use connections of that login, and together they can go over what your provider allows. Stop the normal one first with `docker compose stop` in its folder.
- **An old `docker-compose.yml` does not work with this image**, not even one that already has the tag `mackid1993`. It opens other ports.

## Going back to `latest`

In the folder of the test version, run `docker compose down`. In the folder of
the normal one, run `docker compose up -d`. Its settings are as you left them. If
it has `IMAGE_TAG=mackid1993` in its `.env`, change that to `latest` first and
run `docker compose pull`.

Do not just change the tag in the folder of the test version. The normal image
needs its own `docker-compose.yml` and `.env`.

## Build the image yourself

In a copy of this branch, with your `.env` in it:

```bash
docker build -t ghcr.io/mackid1993/xcstream-docker:mackid1993 .
docker compose up -d
```

Compose uses the image you built as long as you don't run `docker compose pull`.
The repository that XCstream comes from is one line, `REPO`, in
[`xc-update`](rootfs/usr/local/bin/xc-update).

## Credits and license

**XCstream** is made by **Eyal Benedek**:
<https://github.com/Xboxilla/XCstream>. Copyright © 2026 Eyal Benedek. It is free
software under the
[GPL, version 3](https://github.com/Xboxilla/XCstream/blob/main/LICENSE-XCSTREAM.md),
and so is the [fork](https://github.com/mackid1993/XCstream). This repository does
not contain XCstream; every copy is downloaded from the fork's releases, where its
source is as well. It comes with FFmpeg and other third-party components under
their own licenses (see `notices/` in the program folder).

This container was made with the author's permission. Thank you to Eyal for
XCstream.

The files in this repository are under the [MIT license](LICENSE), except
XCstream's logo, which is Eyal Benedek's and is used here to identify his
program. The browser terminal uses [xterm.js](https://github.com/xtermjs/xterm.js) (MIT),
and the page runs on [Gunicorn](https://gunicorn.org) (MIT) and
[Flask](https://flask.palletsprojects.com) (BSD), downloaded when the image is
built; see [NOTICE](NOTICE).
