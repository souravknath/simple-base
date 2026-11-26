#!/usr/bin/env bash
set -euo pipefail

EXTRA_ARGS=()
if [ -n "${USER_AGENT:-}" ]; then
  EXTRA_ARGS+=("--user-agent=${USER_AGENT}")
fi

# 1) Forward container localhost:<dev_port> -> host.docker.internal:<dev_port>
# 2) Forward container 0.0.0.0:9222 -> 127.0.0.1:9223 (Chrome 136+ binds CDP to 127.0.0.1 only)
python3 - <<'PY' &
import asyncio, os
from urllib.parse import urlparse

dev_ports = {3000, 4200, 5173, 8080}
u = urlparse(os.environ.get("START_URL", ""))
if u.hostname in {"localhost", "127.0.0.1"} and u.port:
    dev_ports.add(u.port)

async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except Exception:
        pass
    finally:
        try:
            w.close()
        except Exception:
            pass

async def start_fwd(bind_host, bind_port, target_host, target_port):
    async def cb(cr, cw):
        try:
            sr, sw = await asyncio.open_connection(target_host, target_port)
            await asyncio.gather(pipe(cr, sw), pipe(sr, cw))
        except Exception:
            try:
                cw.close()
            except Exception:
                pass
    try:
        return await asyncio.start_server(cb, bind_host, bind_port)
    except OSError:
        return None

async def main():
    tasks = [start_fwd("0.0.0.0", 9222, "127.0.0.1", 9223)]
    tasks += [start_fwd("127.0.0.1", p, "host.docker.internal", p) for p in dev_ports]
    servers = [s for s in await asyncio.gather(*tasks) if s]
    if servers:
        await asyncio.gather(*(s.serve_forever() for s in servers))

asyncio.run(main())
PY

sleep 0.3
mkdir -p /tmp/chrome-profile

exec /usr/bin/google-chrome-stable \
  --no-sandbox \
  --disable-dev-shm-usage \
  --no-first-run \
  --no-default-browser-check \
  --disable-popup-blocking \
  --ignore-certificate-errors \
  --disable-background-networking \
  --disable-sync \
  --disable-translate \
  --user-data-dir=/tmp/chrome-profile \
  --remote-debugging-port=9223 \
  --remote-allow-origins=* \
  --start-maximized \
  --window-position=0,0 \
  --window-size="${SCREEN_WIDTH:-1280},${SCREEN_HEIGHT:-800}" \
  "${EXTRA_ARGS[@]}" \
  "${START_URL:-https://example.com}"
