"""Bridge IPv4 0.0.0.0:<port> to IPv6 [::1]:<port> so Docker containers can reach IPv6-only localhost dev servers."""
import asyncio
import socket
import sys


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def main(port: int) -> None:
    async def client_cb(cr: asyncio.StreamReader, cw: asyncio.StreamWriter) -> None:
        try:
            sr, sw = await asyncio.open_connection("::1", port, family=socket.AF_INET6)
            await asyncio.gather(pipe(cr, sw), pipe(sr, cw))
        except Exception as exc:
            print(f"Forward error: {exc}", flush=True)
            cw.close()

    server = await asyncio.start_server(
        client_cb,
        host="0.0.0.0",
        port=port,
        family=socket.AF_INET,
    )
    print(f"IPv4->IPv6 bridge active: 0.0.0.0:{port} -> [::1]:{port}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 4200
    asyncio.run(main(p))
