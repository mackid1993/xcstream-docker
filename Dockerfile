FROM ubuntu:24.04

# XCstream itself is not in this image: the container downloads the newest
# release at every start, from the repository xcstream-source.txt names for this tag.
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl python3 python3-venv tzdata fonts-dejavu-core fontconfig procps util-linux \
 && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /private/tmp && chmod 1777 /private/tmp

# The web page runs on Gunicorn and Flask, the newest at every build.
RUN python3 -m venv /opt/xcweb/venv \
 && /opt/xcweb/venv/bin/pip install --no-cache-dir --upgrade gunicorn flask flask-sock

# Browser terminal (xterm.js, MIT), pinned and checked.
RUN mkdir -p /opt/xcweb/static && cd /opt/xcweb/static \
 && curl --retry 6 --retry-all-errors --retry-delay 5 -fsSLo xterm.js     https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/lib/xterm.js \
 && curl --retry 6 --retry-all-errors --retry-delay 5 -fsSLo xterm.css    https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/css/xterm.css \
 && curl --retry 6 --retry-all-errors --retry-delay 5 -fsSLo addon-fit.js https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/lib/addon-fit.js \
 && printf '%s\n' \
      '1f991ac3b4b283ebf96e60ae23a00a52765dd3a2e46fa6fdda9f1aab032f7495  xterm.js' \
      'ba8e6985669488981ccf40c0cefe3aba80722cb6c92de7ad628b0bd717faf2b6  xterm.css' \
      'bdaefa370b1bfc42ee88d46fe6072400902a4d4b2d45cd93438dda9b23c97089  addon-fit.js' \
    | sha256sum -c - \
 && mkdir -p ../licenses \
 && curl --retry 6 --retry-all-errors --retry-delay 5 -fsSLo ../licenses/xterm.txt     https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/LICENSE \
 && curl --retry 6 --retry-all-errors --retry-delay 5 -fsSLo ../licenses/addon-fit.txt https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/LICENSE

COPY LICENSE NOTICE /opt/xcweb/licenses/
COPY rootfs/ /
# The terminal's font, for browsers that lack one with line-drawing characters.
RUN cp /usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf /opt/xcweb/static/terminal.ttf
RUN chmod 755 /usr/local/bin/xc-entrypoint /usr/local/bin/xc-run /usr/local/bin/xc-update

# Where this tag gets XCstream from.
ARG XCSTREAM_REPO=Xboxilla/XCstream
RUN echo "$XCSTREAM_REPO" > /opt/xcweb/xcstream-repo

# This image's own version (YYYY.MM.DD-N), shown in the corner of the page.
ARG VERSION=
RUN echo "$VERSION" > /opt/xcweb/VERSION

VOLUME /data
EXPOSE 7681
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD curl -fs http://127.0.0.1:${WEB_PORT:-7681}/api/health >/dev/null || exit 1
ENTRYPOINT ["/usr/local/bin/xc-entrypoint"]
