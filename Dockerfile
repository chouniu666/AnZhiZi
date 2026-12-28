# syntax=docker/dockerfile:1.7
# AnZhiZi · 安知子（非官方，非商业）· 上游 QQ 接入端发行包
# Upstream project: https://github.com/RinkaSK/NeroNet
# Only the outer Docker launcher changes. Keep the full signed-release layout.
FROM ubuntu:24.04 AS unpack
RUN apt-get update && apt-get install -y --no-install-recommends unzip
ADD --checksum=sha256:5e467c52f2c5d51de5ec056cf33e9bf164d937c3b97d1fe93b8f2d7e09f88a89 https://github.com/RinkaSK/NeroNet/releases/download/v2.3.3/NeroNet-2.3.3-docker.zip /tmp/docker.zip
ADD --checksum=sha256:e1d2b7cf71d01660b5951d617a1de662ca59828ae1d891046e8d23e95871f736 https://github.com/RinkaSK/NeroNet/releases/download/v2.3.3/NeroNet-2.3.3-linux-x64-with-node.tar.gz /tmp/linux.tar.gz
COPY runtime/slim.sed /tmp/slim.sed
RUN set -eu; test "$(dpkg --print-architecture)" = amd64; \
    mkdir -p /out/NeroNet /out/bin; \
    tar -xzf /tmp/linux.tar.gz --strip-components=1 -C /out/NeroNet; \
    unzip -q /tmp/docker.zip -d /tmp; \
    cd /tmp/NeroNet-2.3.3-docker; \
    echo '5427c1360d92035b94f797fc66ab4b0e487610db1ccd89a563baa94206cbba2f  neronet-entrypoint.sh' | sha256sum -c -; \
    sed -f /tmp/slim.sed neronet-entrypoint.sh > /out/bin/anzhizi; \
    cp neronet-login-qr.sh /out/bin/neronet-login-qr; \
    grep -q 'tail --pid=' /out/bin/anzhizi; \
    bash -n /out/bin/anzhizi; chmod 755 /out/bin/*

FROM ubuntu:24.04
LABEL org.opencontainers.image.title="安知子 · AnZhiZi（非官方）" \
      org.opencontainers.image.description="非官方、非商业 QQ 接入端，基于上游 2.3.3 发行包；上游：https://github.com/RinkaSK/NeroNet；不含 QQ"
ENV LANG=zh_CN.UTF-8 LC_ALL=zh_CN.UTF-8 TZ=Asia/Shanghai
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ca-certificates tzdata locales xvfb dbus-x11 fonts-noto-cjk procps \
      xdotool imagemagick zbar-tools qrencode libgbm1 libnss3 libxss1 libasound2t64 \
      libgtk-3-0t64 libnotify4 libsecret-1-0 libatk-bridge2.0-0t64 xdg-utils \
      libxkbcommon0 libx11-xcb1 libxtst6 libdrm2 libgl1 libcups2t64 \
 && sed -i 's/^# *zh_CN.UTF-8/zh_CN.UTF-8/' /etc/locale.gen && locale-gen \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -o 1000 -g 1000 -m 700 /data && mkdir -p /opt/QQ
COPY --from=unpack /out/NeroNet/ /opt/neronet/NeroNet/
COPY --from=unpack /out/bin/ /usr/local/bin/
COPY --chmod=755 runtime/ready.sh /usr/local/bin/anzhizi-ready
USER 1000:1000
RUN /opt/neronet/NeroNet/scripts/test-neronet.sh
ENV HOME=/data/home DISPLAY=:99
VOLUME ["/data"]
EXPOSE 5099
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=60s --timeout=5s --start-period=5m --retries=3 CMD ["/usr/local/bin/anzhizi-ready"]
ENTRYPOINT ["/usr/local/bin/anzhizi"]
