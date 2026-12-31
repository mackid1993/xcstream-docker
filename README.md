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

- **As many providers as you have, up to 40.** XCstream handles one provider. This container downloads it once and runs a separate copy for each of yours, with its own settings, log, tuners and ports.
- **XCstream does the work.** Your players get every channel straight from XCstream's own port. Nothing in this container sits between them, so what you watch is exactly what XCstream sends.
- **A test version, if you want it.** The tag `latest` always has the official XCstream. The tag `mackid1993` has [a fork of it](https://github.com/mackid1993/XCstream) with movies, series, catch-up, an Xtream login for players and shared channels, for trying these before they are in the official one ([what is different](https://github.com/mackid1993/XCstream/blob/main/FORK.md)). To use it, set `IMAGE_TAG=mackid1993` in `.env` and run `docker compose pull` and `docker compose up -d`. To go back, set it to `latest` and do the same. Your settings stay.
- **Its terminal in your browser.** One page has a tab for each provider with XCstream's own terminal and its Setup. Each tab opens on that provider's own port. The page is separate from XCstream: if it stops, your channels keep playing.
- **Always the newest XCstream.** It is not in the image. At every start the container checks the releases of the version you use; a newer one is downloaded, checked against the release's `SHA256SUMS`, and tried once before it is put in place. If GitHub can't be reached, the installed copy starts.
- **For Intel, AMD and ARM.** The container picks XCstream's own package for the machine it runs on.

## Read this first: there is no login

This container has no authentication at all. Anyone who can reach its web page
can change every setting. Anyone who can reach a provider's ports can open its
playlist and its terminal, and can play its channels.

- Only run it in an environment you fully control and trust.
- Keep it on your own network. Never forward its ports from the internet.
- Your provider logins are stored in each provider's `XCstream.json`, in the
  folder you mount, as plain text. They cannot be hashed, because XCstream has
  to send them on to the provider.
- Protect those files and that folder. Only the account that runs the container
  should be able to read them.

## Install

You need Docker with Docker Compose 2.24.2 or newer
([install Docker](https://docs.docker.com/engine/install/)). To see which one
you have, run `docker compose version`. An older one stops with
`ports array items must be unique`.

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
#   2. Set HOST_IP, your providers and their ports, PUID, PGID and TZ in .env.
#   3. Start it from that folder:  docker compose up -d
#   4. Open http://<HOST_IP>:7681 in a browser and set up each provider.

services:
  xcstream: # The compose file stays as is; your values go in .env
    image: ghcr.io/mackid1993/xcstream-docker:${IMAGE_TAG:-latest} # latest follows every new build. Set IMAGE_TAG to a dated tag (YYYY.MM.DD-N) to stay on one build
    container_name: xcstream
    restart: unless-stopped # Comes back by itself after a crash or a reboot, unless you stopped it on purpose
    stop_grace_period: 30s # Time for XCstream to shut down cleanly
    shm_size: 6g # The most memory the buffer may use when Storage is set to RAM. A limit, not a reservation: it takes none until something plays, and none at all with Disk

    # ── Settings ────────────────────────────────────────────────────────────
    env_file:
      - .env # Every line of .env reaches the container: your providers, their ports and everything else
    environment:
      HOST_IP: "${HOST_IP:?Set HOST_IP in .env to this machine's address}" # XCstream puts this address in its playlist, so your players can find it
      PUID: "${PUID:-1000}" # The user XCstream runs as and that owns its files. Left alone it is 1000. The usual values are listed in .env
      PGID: "${PGID:-1000}" # The group that goes with PUID. Left alone it is 1000
      TZ: "${TZ:-UTC}" # Your time zone, for example America/New_York. The times in XCstream's log follow it. Left alone it is UTC
      PAGE_ON_PLAYLIST_PORTS: "true" # Goes with the ports below: the page is also on every provider's own port

      # XCstream's own settings, all optional. Each one is explained in .env; left out, XCstream
      # uses what you saved in its Setup. With a provider's number at the end (XC_AVAILABLE_TUNERS_2)
      # a setting is for that provider only.
      XC_LIVE_SOURCE: "${XC_LIVE_SOURCE:-}" # Where channels come from
      XC_M3U_PATH: "${XC_M3U_PATH:-}" # Playlist link or file
      XC_XTREAM_SERVER: "${XC_XTREAM_SERVER:-}" # Xtream Codes server
      XC_XTREAM_USERNAME: "${XC_XTREAM_USERNAME:-}" # Xtream Codes user name
      XC_XTREAM_PASSWORD: "${XC_XTREAM_PASSWORD:-}" # Xtream Codes password
      XC_EPG_SOURCE: "${XC_EPG_SOURCE:-}" # Where the guide comes from
      XC_XML_PATH: "${XC_XML_PATH:-}" # Guide link or file
      XC_XTREAM_EPG_ENABLED: "${XC_XTREAM_EPG_ENABLED:-}" # Use the login's own guide
      XC_EPG_PARSE_DEADLINE: "${XC_EPG_PARSE_DEADLINE:-}" # Seconds allowed for reading a guide
      XC_AVAILABLE_TUNERS: "${XC_AVAILABLE_TUNERS:-}" # Channels at the same time
      XC_STANDARD_M3U_ENABLED: "${XC_STANDARD_M3U_ENABLED:-}" # Offer the playlist to players
      XC_DIRECT_ENABLED: "${XC_DIRECT_ENABLED:-}" # Offer Direct to media servers
      XC_USE_RAMDISK: "${XC_USE_RAMDISK:-}" # Buffer in memory
      XC_BUFFER_DIR: "${XC_BUFFER_DIR:-}" # Buffer folder
      XC_FFMPEG_PATH: "${XC_FFMPEG_PATH:-}" # Your own FFmpeg
      XC_FFPROBE_PATH: "${XC_FFPROBE_PATH:-}" # Your own ffprobe
      XC_LOG_MAX_BYTES: "${XC_LOG_MAX_BYTES:-}" # Largest log size
      XC_VERBOSE_DIAGNOSTICS: "${XC_VERBOSE_DIAGNOSTICS:-}" # Detailed log
      XC_LOG_FILE: "${XC_LOG_FILE:-}" # Log file

    # ── Storage ─────────────────────────────────────────────────────────────
    volumes:
      - ${DATA_DIR:-./data}:/data # Everything XCstream keeps: the program, each provider's settings and log, and its data. Left alone it is a data folder next to this file. Created on first start

    # ── Network ─────────────────────────────────────────────────────────────
    ports:
      - "${UI_PORT:-7681}:7681" # The web page
      # Your providers' ports: 40 slots of two, filled from .env. A slot left out of .env opens nothing
      # new (it falls back to provider 1's ports, which are already open).
      # Channels go straight to XCstream. The playlist port goes to 300 (30002, 30003... for the next
      # ones) in the container, which shows the page to a browser and passes everything else on to
      # XCstream.
      - "${STREAM_PORT_1:-5004}:${STREAM_PORT_1:-5004}"
      - "${PLAYLIST_PORT_1:-5005}:300"
      - "${STREAM_PORT_2:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_2:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_2:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_2:+02}"
      - "${STREAM_PORT_3:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_3:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_3:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_3:+03}"
      - "${STREAM_PORT_4:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_4:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_4:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_4:+04}"
      - "${STREAM_PORT_5:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_5:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_5:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_5:+05}"
      - "${STREAM_PORT_6:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_6:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_6:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_6:+06}"
      - "${STREAM_PORT_7:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_7:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_7:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_7:+07}"
      - "${STREAM_PORT_8:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_8:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_8:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_8:+08}"
      - "${STREAM_PORT_9:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_9:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_9:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_9:+09}"
      - "${STREAM_PORT_10:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_10:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_10:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_10:+10}"
      - "${STREAM_PORT_11:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_11:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_11:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_11:+11}"
      - "${STREAM_PORT_12:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_12:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_12:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_12:+12}"
      - "${STREAM_PORT_13:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_13:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_13:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_13:+13}"
      - "${STREAM_PORT_14:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_14:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_14:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_14:+14}"
      - "${STREAM_PORT_15:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_15:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_15:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_15:+15}"
      - "${STREAM_PORT_16:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_16:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_16:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_16:+16}"
      - "${STREAM_PORT_17:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_17:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_17:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_17:+17}"
      - "${STREAM_PORT_18:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_18:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_18:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_18:+18}"
      - "${STREAM_PORT_19:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_19:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_19:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_19:+19}"
      - "${STREAM_PORT_20:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_20:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_20:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_20:+20}"
      - "${STREAM_PORT_21:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_21:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_21:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_21:+21}"
      - "${STREAM_PORT_22:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_22:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_22:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_22:+22}"
      - "${STREAM_PORT_23:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_23:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_23:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_23:+23}"
      - "${STREAM_PORT_24:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_24:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_24:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_24:+24}"
      - "${STREAM_PORT_25:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_25:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_25:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_25:+25}"
      - "${STREAM_PORT_26:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_26:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_26:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_26:+26}"
      - "${STREAM_PORT_27:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_27:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_27:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_27:+27}"
      - "${STREAM_PORT_28:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_28:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_28:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_28:+28}"
      - "${STREAM_PORT_29:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_29:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_29:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_29:+29}"
      - "${STREAM_PORT_30:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_30:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_30:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_30:+30}"
      - "${STREAM_PORT_31:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_31:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_31:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_31:+31}"
      - "${STREAM_PORT_32:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_32:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_32:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_32:+32}"
      - "${STREAM_PORT_33:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_33:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_33:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_33:+33}"
      - "${STREAM_PORT_34:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_34:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_34:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_34:+34}"
      - "${STREAM_PORT_35:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_35:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_35:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_35:+35}"
      - "${STREAM_PORT_36:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_36:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_36:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_36:+36}"
      - "${STREAM_PORT_37:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_37:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_37:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_37:+37}"
      - "${STREAM_PORT_38:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_38:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_38:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_38:+38}"
      - "${STREAM_PORT_39:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_39:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_39:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_39:+39}"
      - "${STREAM_PORT_40:-${STREAM_PORT_1:-5004}}:${STREAM_PORT_40:-${STREAM_PORT_1:-5004}}"
      - "${PLAYLIST_PORT_40:-${PLAYLIST_PORT_1:-5005}}:300${PLAYLIST_PORT_40:+40}"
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
#   2. Set HOST_IP, your providers, PUID, PGID and TZ below. Every other line works as it is.
#   3. Start XCstream from that folder with:  docker compose up -d
#   4. Open http://<HOST_IP>:7681 in a browser, for example http://192.168.1.50:7681 , and press
#      Set up on each provider.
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
# The address of the machine that runs Docker. XCstream puts it in its playlist, so without it your
# players can't find the channels.
# Find it with  hostname -I  on Linux, in your router's device list, or in your NAS's network settings.
# Example: HOST_IP=192.168.1.50
HOST_IP=


# ----- Your providers --------------------------------------------------------------------------------
# Three lines for each provider, with the same number at the end:
#   PROVIDER_1       its name. The page shows it, and the provider's folder in DATA_DIR is named after
#                    it: letters and numbers only, so "My provider" becomes Myprovider.
#   STREAM_PORT_1    the port its channels play from.
#   PLAYLIST_PORT_1  the port its playlist and guide are on. Its tab on the page opens there too.
#
# Any two free ports will do, in any order. Every port here must be different.
# To see which ports are already taken on this machine:
#   docker ps --format "{{.Names}}: {{.Ports}}"   what your other containers use
#   ss -ltn                                       everything, on Linux (look at Local Address:Port)
#   lsof -nP -iTCP -sTCP:LISTEN                   everything, on a Mac
# If a number isn't in those lists, it is free. If you pick a taken one, docker compose up -d says
# "port is already allocated"; change it here and run it again.
# "invalid containerPort" means one of these is not a number from 1 to 65535.
#
# To add a provider, add the next three lines and run  docker compose up -d  again. To remove one,
# delete its three lines; its folder stays, so adding it back under the same name brings it back.
# To rename one, run  docker compose down , rename its folder to match, change PROVIDER_n, and run
# docker compose up -d .
# There is room for 40.
PROVIDER_1=My provider
STREAM_PORT_1=5004
PLAYLIST_PORT_1=5005

#PROVIDER_2=My other provider
#STREAM_PORT_2=5104
#PLAYLIST_PORT_2=5105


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


# #####################################################################################################
# PART 4: XCstream's own settings (optional)
# #####################################################################################################
# You don't need any of these. Setup on the page asks for what XCstream needs and saves it. They are
# here for when you would rather keep a setting in this file.
#
# To use one, remove the # in front of it and set your value.
#   - As written, it applies to every provider. To set it for one provider, add that provider's number:
#     XC_AVAILABLE_TUNERS_2=3 is for provider 2 only, and wins over XC_AVAILABLE_TUNERS.
#   - A setting here wins over what you save in Setup, for as long as it is here.
#   - The address and ports are set above. Settings not listed here are in Setup.


# ===== Channels ======================================================================================

# ----- XC_LIVE_SOURCE --------------------------------------------------------------------------------
# Where the channels come from: m3u for a playlist, xtream for an Xtream Codes login.
# Default: auto (XCstream decides from what you filled in)
#XC_LIVE_SOURCE=xtream

# ----- XC_M3U_PATH -----------------------------------------------------------------------------------
# Your provider's playlist: a link, or a file inside the container such as /data/lineup.m3u.
# Default: none
#XC_M3U_PATH=http://192.168.1.60/playlist.m3u

# ----- XC_XTREAM_SERVER ------------------------------------------------------------------------------
# The server address of an Xtream Codes login. It goes with the next two.
# Default: none
#XC_XTREAM_SERVER=http://provider.example:8080

# ----- XC_XTREAM_USERNAME ----------------------------------------------------------------------------
# The user name of that login.
# Default: none
#XC_XTREAM_USERNAME=myname

# ----- XC_XTREAM_PASSWORD ----------------------------------------------------------------------------
# Its password. If it has a # or $ in it, enter it on the page under Setup instead.
# Default: none
#XC_XTREAM_PASSWORD=mypassword


# ===== Guide =========================================================================================

# ----- XC_EPG_SOURCE ---------------------------------------------------------------------------------
# Where the guide comes from: xmltv for a guide link or file, xtream for the one your login has.
# Default: auto
#XC_EPG_SOURCE=xtream

# ----- XC_XML_PATH -----------------------------------------------------------------------------------
# The guide (XMLTV): a link, or a file inside the container such as /data/guide.xml.
# Default: none
#XC_XML_PATH=http://192.168.1.60/guide.xml

# ----- XC_XTREAM_EPG_ENABLED -------------------------------------------------------------------------
# true uses the guide that comes with your Xtream Codes login.
# Default: false
#XC_XTREAM_EPG_ENABLED=true

# ----- XC_EPG_PARSE_DEADLINE -------------------------------------------------------------------------
# How many seconds XCstream may take to read a guide. If it says "Request timed out" or
# "validation-timeout" for yours, the guide is too large for the default. One of 200 MB took about
# two and a half minutes, and about 3.5 GB of memory while it was read.
# Default: 30
#XC_EPG_PARSE_DEADLINE=300


# ===== Playing =======================================================================================

# ----- XC_AVAILABLE_TUNERS ---------------------------------------------------------------------------
# How many channels can play at the same time, from 1 to 64. Set it to the number of connections
# your provider allows.
# Default: 5
#XC_AVAILABLE_TUNERS=3

# ----- XC_STANDARD_M3U_ENABLED -----------------------------------------------------------------------
# true gives players the playlist and guide links. Turn it off only if you use Direct alone.
# Default: true
#XC_STANDARD_M3U_ENABLED=false

# ----- XC_DIRECT_ENABLED -----------------------------------------------------------------------------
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

# ----- XC_BUFFER_DIR ---------------------------------------------------------------------------------
# The folder inside the container for the buffer when it is on disk. Without a number it applies to
# provider 1 only, because two providers must never share one.
# Default: a folder for each provider inside the container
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

# ----- XC_LOG_FILE -----------------------------------------------------------------------------------
# Where the log is written, inside the container. Without a number it applies to provider 1 only.
# A log you move no longer shows in docker logs.
# Default: XCstream.log in the provider's folder
#XC_LOG_FILE=/data/provider1.log


# #####################################################################################################
# PART 5: the Docker image (optional)
# #####################################################################################################

# ----- IMAGE_TAG -------------------------------------------------------------------------------------
# Which build of this Docker image to pull. This is not XCstream's version: the newest XCstream is
# installed every time the container starts.
#   latest        the newest build; docker compose pull fetches new ones.
#   YYYY.MM.DD-N  one dated build, for example 2026.12.27-2, kept until you change this line.
#   mackid1993    a test version of XCstream with movies, series, catch-up and an Xtream login.
# The one you are running is shown in the corner of the page.
# Default: latest
IMAGE_TAG=latest
```

</details>

**3. Edit `.env`:**

| Setting | What to put |
|---|---|
| `HOST_IP` | The address of the machine that runs Docker, for example `192.168.1.50`. |
| `PROVIDER_1`, `STREAM_PORT_1`, `PLAYLIST_PORT_1` | A name for your provider and two free ports. Add three more lines, ending in `_2`, for the next one. |
| `PUID` and `PGID` | The user and group that own the files. The usual values are listed in the file. |
| `TZ` | Your time zone, for example `America/New_York`. |

**4. Start it.** In that folder, run:

```bash
docker compose up -d
```

If it says `port is already allocated`, something else is using that port. Pick
another one; see [Choosing ports](#choosing-ports). If it says
`invalid containerPort`, one of your ports is not a number from 1 to 65535.

**5. Open the page** at `http://<HOST_IP>:7681`.

**6. Set up each provider.** Press **Set up**. XCstream asks where your
channels come from, checks your answers and saves them. It then starts by
itself, and the provider turns green.

**7. Add it to your player.** Copy the provider's **Playlist** link, and its
**Guide** link if you gave XCstream a guide, from the Providers page.

## Choosing ports

Each provider needs two ports of its own, because each one is a whole
XCstream: one port for the streams, and one for its playlist and
guide. You pick them in `.env`. Any number from 1024 to 65535 works if
nothing else on the machine uses it.

To see what is taken:

```bash
docker ps --format "{{.Names}}: {{.Ports}}"   # your other containers
ss -ltn                                       # everything, on Linux
lsof -nP -iTCP -sTCP:LISTEN                   # everything, on a Mac
```

A number that isn't in those lists is free. An easy pattern is 100 apart:

| Provider | `STREAM_PORT` | `PLAYLIST_PORT` |
|---|---|---|
| 1 | `5004` | `5005` |
| 2 | `5104` | `5105` |
| 3 | `5204` | `5205` |

The compose file has room for **40 providers**. If you need more, add lines to
it in the same pattern and raise `MOST` in `rootfs/opt/xcweb/providers.py`.

The ports in `.env` always win. XCstream's own Setup may show other numbers
under Network; leave those alone.

## Using it

The tabs at the top are your providers. Each one opens on that provider's own
port and shows XCstream's terminal: tuners, channels, recoveries and recent
events. Above it are three buttons:

| Button | What it does |
|---|---|
| **Setup** | Opens every XCstream setting. To save and leave, press **S**, then **Enter**. To leave without saving, press **Q**. That provider's channels are off while Setup is open. |
| **Copy playlist link** | The link to give your player. |
| **Copy guide link** | The guide, for a player that asks for it separately. The playlist already names it, and many players find it there. |

Inside a screen, use the keyboard exactly as XCstream asks. **Ctrl+C** on
the live screen stops that XCstream; it starts again by itself after a few
seconds, and the other providers keep going.

On the Providers page, **Setup** opens the same settings. **Start over** runs
XCstream's first-time setup from the beginning. Your settings are kept until you
finish it; **Keep my old settings** takes you back to them.

### Links

| Link | What it is |
|---|---|
| `http://<HOST_IP>:<PLAYLIST_PORT>/playlist.m3u` | The playlist, for your player. |
| `http://<HOST_IP>:<PLAYLIST_PORT>/epg.xml` | The guide, if you gave XCstream one. |
| `http://<HOST_IP>:<PLAYLIST_PORT>` | The provider's terminal, in a browser. |

The container answers on the playlist port to show the page there. The playlist,
the guide and everything else on it come from XCstream unchanged, and channels
don't use that port at all.

### M3U and XMLTV files

If you give XCstream files instead of links, the paths are inside the
container. Put them in `./data` (for example `./data/lineup.m3u`) and enter
`/data/lineup.m3u` in XCstream's Setup.

## Your files

Everything is kept in `./data` beside the compose file:

```
data/
├── program/              # XCstream itself, one copy for every provider
├── Myprovider/           # one folder for each provider, named after it
│   ├── XCstream.json     # its settings
│   ├── XCstream.log      # its log
│   └── home/             # the home folder its XCstream runs with
└── Myotherprovider/
```

A folder's name is the provider's name with only its letters and numbers, so
"My provider" is in `Myprovider`. To rename a provider, run
`docker compose down`, rename its folder to match, change its name in `.env`,
and run `docker compose up -d`.

XCstream's log also appears in `docker logs xcstream`, with the provider's
number in front.

**Coming from an earlier version of this image?** A compose file that opens ports
5004 and 5005 keeps working, with your settings where they are. If you switch to
the two files above, each provider starts with a new folder. Set it up again, or
stop the container and move your old `XCstream/XCstream.json` into it.

## Settings for the container

These go in `.env`. After a change, run `docker compose up -d`.

| Variable | Default | What it does |
|---|---|---|
| `HOST_IP` | none, you must set it | The address of the machine that runs Docker. XCstream puts it in its playlist. |
| `PROVIDER_1` to `PROVIDER_40` | none | A provider's name. |
| `STREAM_PORT_1` to `STREAM_PORT_40` | none | The port that provider's channels play from. |
| `PLAYLIST_PORT_1` to `PLAYLIST_PORT_40` | none | The port its playlist and guide are on. |
| `UI_PORT` | `7681` | The port for the web page. |
| `PUID` / `PGID` | `1000` / `1000` | The user and group XCstream runs as, which own the data folder. The usual values are listed in `example.env`. |
| `TZ` | `UTC` | Time zone for XCstream's log. |
| `DATA_DIR` | `./data` | The folder that holds everything XCstream keeps. |
| `IMAGE_TAG` | `latest` | Which build of this image to pull. Dated tags (`YYYY.MM.DD-N`) stay on one build. |

### XCstream's own settings

XCstream's settings are made in its **Setup** and kept in `XCstream.json`. These
can be set in `.env` instead, where each one is explained:

| Variable | What it sets |
|---|---|
| `XC_LIVE_SOURCE` | Where channels come from |
| `XC_M3U_PATH` | Playlist link or file |
| `XC_XTREAM_SERVER` | Xtream Codes server |
| `XC_XTREAM_USERNAME` | Xtream Codes user name |
| `XC_XTREAM_PASSWORD` | Xtream Codes password |
| `XC_EPG_SOURCE` | Where the guide comes from |
| `XC_XML_PATH` | Guide link or file |
| `XC_XTREAM_EPG_ENABLED` | Use the login's own guide |
| `XC_EPG_PARSE_DEADLINE` | Seconds allowed for reading a guide |
| `XC_AVAILABLE_TUNERS` | Channels at the same time |
| `XC_STANDARD_M3U_ENABLED` | Offer the playlist to players |
| `XC_DIRECT_ENABLED` | Offer Direct to media servers |
| `XC_USE_RAMDISK` | Buffer in memory |
| `XC_BUFFER_DIR` | Buffer folder |
| `XC_FFMPEG_PATH` | Your own FFmpeg |
| `XC_FFPROBE_PATH` | Your own ffprobe |
| `XC_LOG_MAX_BYTES` | Largest log size |
| `XC_VERBOSE_DIAGNOSTICS` | Detailed log |
| `XC_LOG_FILE` | Log file |

They apply to every provider. Add a provider's number to set one for that
provider only, for example `XC_AVAILABLE_TUNERS_2=3`. While a setting is in
`.env`, it wins over what Setup saves. Everything else is in Setup.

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
<https://github.com/Xboxilla/XCstream>. Copyright © 2026 Eyal Benedek. Since
v0.10.0-beta it is free software under the
[GPL, version 3](https://github.com/Xboxilla/XCstream/blob/main/LICENSE-XCSTREAM.md),
and so is the [fork](https://github.com/mackid1993/XCstream). This repository
does not contain XCstream; every copy is downloaded from the releases of one of
the two, where its source is as well. XCstream comes with FFmpeg and other
third-party components under their own licenses (see `notices/` in the program
folder).

This container was made with the author's permission. Thank you to Eyal for
XCstream.

The files in this repository are under the [MIT license](LICENSE), except
XCstream's logo, which is Eyal Benedek's and is used here to identify his
program. The browser terminal uses [xterm.js](https://github.com/xtermjs/xterm.js) (MIT),
and the page runs on [Gunicorn](https://gunicorn.org) (MIT) and
[Flask](https://flask.palletsprojects.com) (BSD), downloaded when the image is
built; see [NOTICE](NOTICE).
