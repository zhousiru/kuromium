FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
ARG SCCACHE_VERSION=0.20.1
ARG USER_UID=1000
ARG USER_GID=1000

# Base tools, Chromium build-host prerequisites, and headless Chrome/Playwright runtime libraries.
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    bison \
    bzip2 \
    ca-certificates \
    curl \
    dbus \
    file \
    flex \
    fontconfig \
    fonts-liberation \
    git \
    gperf \
    gzip \
    lbzip2 \
    libasound2t64 \
    libatk-bridge2.0-0t64 \
    libatk1.0-0t64 \
    libatspi2.0-0t64 \
    libcairo2 \
    libcups2t64 \
    libdbus-1-3 \
    libdrm2 \
    libexpat1 \
    libffi-dev \
    libgbm1 \
    libglib2.0-0t64 \
    libglib2.0-dev \
    libgtk-3-0t64 \
    libkrb5-dev \
    libnspr4 \
    libnss3 \
    libnss3-dev \
    libpango-1.0-0 \
    libpci3 \
    libpulse0 \
    libssl-dev \
    libudev-dev \
    libvulkan1 \
    libwayland-client0 \
    libx11-6 \
    libx11-xcb1 \
    libxcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    libxshmfence1 \
    libxss1 \
    libxtst6 \
    lsb-release \
    ninja-build \
    openssh-client \
    patch \
    pkg-config \
    python3 \
    python3-pip \
    python3-venv \
    quilt \
    rsync \
    sudo \
    tar \
    unzip \
    uuid-dev \
    xvfb \
    xz-utils \
    zip \
    zstd \
    && rm -rf /var/lib/apt/lists/*

# Install pinned sccache binary (musl static build).
RUN curl -fsSL "https://github.com/mozilla/sccache/releases/download/v${SCCACHE_VERSION}/sccache-v${SCCACHE_VERSION}-x86_64-unknown-linux-musl.tar.gz" \
    | tar -xz -C /tmp \
    && mv "/tmp/sccache-v${SCCACHE_VERSION}-x86_64-unknown-linux-musl/sccache" /usr/local/bin/sccache \
    && chmod +x /usr/local/bin/sccache \
    && rm -rf "/tmp/sccache-v${SCCACHE_VERSION}-x86_64-unknown-linux-musl"

# Install Chromium depot_tools.
RUN git clone --depth=1 https://chromium.googlesource.com/chromium/tools/depot_tools.git /opt/depot_tools

# Install Playwright (Python) in an isolated venv for automated binary verification,
# plus libatomic1 for Playwright's Node driver and metric-compatible font families.
RUN python3 -m venv /opt/verify-venv \
    && /opt/verify-venv/bin/pip install --no-cache-dir --upgrade pip playwright browserforge \
    && /opt/verify-venv/bin/python -m browserforge update \
    && apt-get update && apt-get install -y --no-install-recommends \
       libatomic1 \
       fonts-crosextra-carlito \
       fonts-crosextra-caladea \
       fonts-croscore \
       fonts-noto-color-emoji \
       fonts-urw-base35 \
       fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Align container user with host UID/GID (Ubuntu 24.04 ships with uid/gid 1000 as 'ubuntu').
RUN existing_user="$(getent passwd "${USER_UID}" | cut -d: -f1 || true)" \
    && if [ -n "$existing_user" ] && [ "$existing_user" != "builder" ]; then \
         usermod -l builder -d /home/builder -m "$existing_user"; \
       fi \
    && existing_group="$(getent group "${USER_GID}" | cut -d: -f1 || true)" \
    && if [ -n "$existing_group" ] && [ "$existing_group" != "builder" ]; then \
         groupmod -n builder "$existing_group"; \
       fi \
    && id -u builder >/dev/null 2>&1 || useradd -m -u "${USER_UID}" -g "${USER_GID}" -s /bin/bash builder \
    && echo "builder ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/builder \
    && chmod 0440 /etc/sudoers.d/builder \
    && chown -R "${USER_UID}:${USER_GID}" /opt/depot_tools

ENV PATH="/opt/depot_tools:/usr/local/bin:/usr/bin:/bin"
ENV SCCACHE_CACHE_SIZE="50G"

USER builder

# Pre-bootstrap depot_tools (cipd, vpython3, etc.) into the image layer once.
RUN DEPOT_TOOLS_UPDATE=1 gclient --version

ENV DEPOT_TOOLS_UPDATE=0

# fontTools for build-time font edits (compat-mode flag emoji: scripts/strip_flag_emoji.py).
USER root
RUN /opt/verify-venv/bin/pip install --no-cache-dir fonttools
# Noto CJK: compat-mode substitute for the Windows 11 base CJK families (gen_fonts.py).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*
USER builder

WORKDIR /work
