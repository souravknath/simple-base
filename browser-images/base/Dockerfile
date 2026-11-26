FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV DISPLAY=:99
ENV SCREEN_WIDTH=1280
ENV SCREEN_HEIGHT=800
ENV START_URL=https://example.com
ENV USER_AGENT=""

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    wget \
    gnupg \
    dbus-x11 \
    tigervnc-standalone-server \
    tigervnc-common \
    websockify \
    openbox \
    supervisor \
    x11-xserver-utils \
    scrot \
    ffmpeg \
    xclip \
    xdotool \
    wmctrl \
    fonts-liberation \
    fonts-noto-color-emoji \
    fonts-dejavu-core \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 10001 -s /bin/bash browser \
    && mkdir -p /home/browser/.config/openbox /var/log/supervisor /tmp/.X11-unix \
    && chmod 1777 /tmp/.X11-unix \
    && chown -R browser:browser /home/browser /var/log/supervisor

COPY openbox-rc.xml /home/browser/.config/openbox/rc.xml
COPY supervisord.conf /etc/supervisor/conf.d/browserstack.conf
COPY scripts/entrypoint.sh /usr/local/bin/entrypoint.sh
COPY scripts/resize.sh /usr/local/bin/resize.sh
COPY scripts/screenshot.sh /usr/local/bin/screenshot.sh
COPY scripts/record-start.sh /usr/local/bin/record-start.sh
COPY scripts/record-stop.sh /usr/local/bin/record-stop.sh

RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh /usr/local/bin/resize.sh /usr/local/bin/screenshot.sh /usr/local/bin/record-start.sh /usr/local/bin/record-stop.sh \
    && chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/resize.sh /usr/local/bin/screenshot.sh /usr/local/bin/record-start.sh /usr/local/bin/record-stop.sh \
    && chown -R browser:browser /home/browser/.config

EXPOSE 6080 9222

USER browser
WORKDIR /home/browser

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
