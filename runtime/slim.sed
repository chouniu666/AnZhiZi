# Applied only to the pinned upstream Docker launcher, never to the application.
/^set -euo pipefail$/a\
umask 077\
if [[ ! -x /opt/QQ/qq ]]; then echo '安知子：请将已解包的官方 Linux QQ 目录只读挂载到 /opt/QQ。' >&2; exit 1; fi

# The upstream QR login helper still uses Xvfb; no desktop or VNC server.
/^# 2\. VNC /,/^# 3\. QQ /d

# Read the PID once at startup and again only if the supervisor exits. GNU tail
# waits for that PID without forking interpreters. Keep wait interruptible for TERM.
/^    sleep 5 & wait /c\
    [[ $pid =~ ^[1-9][0-9]*$ ]] || exit 1\
    tail --pid="$pid" -s 2 -f /dev/null & wait $!
