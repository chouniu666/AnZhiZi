#!/bin/bash
# Bash built-ins only. Treat redirects, unauthenticated pages and errors as not ready.
set -eu
exec 3<>/dev/tcp/127.0.0.1/5100
printf 'GET / HTTP/1.0\r\nHost: 127.0.0.1:5100\r\nConnection: close\r\n\r\n' >&3
IFS=' ' read -r -t 3 version status rest <&3
[[ $version == HTTP/1.[01] && $status == 200 ]]
