"""
Verifies the writer/connection-handler split works across real, separate
OS processes — not just injected adapters within one process's tests.

Launches a Writer process and two independent RelayServer connection-
handler processes (all separate `uv run python -m ...` invocations,
sharing one SQLite file and a real Redis instance), then checks:

  1. An event published via handler A is visible via handler B's own
     independent storage connection (SQLite WAL across processes).
  2. A subscriber connected to handler B receives, as a live push, an
     event published via handler A (RedisBroadcaster across processes).

Requires Redis running (`docker compose up -d redis`).

Usage:
    uv run python scripts/verify_multiprocess.py
"""

import argparse
import asyncio
import json
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import websockets
from coincurve import PrivateKey

from nostr.event import make_event

HANDLER_A_PORT = 9800
HANDLER_A_METRICS_PORT = 9801
HANDLER_B_PORT = 9802
HANDLER_B_METRICS_PORT = 9803


def wait_for_port(port: str | int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("localhost", int(port)), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise TimeoutError(f"Nothing listening on port {port} after {timeout}s")


def start_writer(db_path: str, redis_url: str) -> subprocess.Popen:
    return subprocess.Popen(
        ["uv", "run", "python", "-m", "relay.writer", "--db", db_path, "--redis-url", redis_url],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def start_handler(port: int, metrics_port: int, db_path: str, redis_url: str) -> subprocess.Popen:
    return subprocess.Popen(
        ["uv", "run", "python", "-m", "relay",
         "--port", str(port), "--metrics-port", str(metrics_port),
         "--db", db_path, "--redis-url", redis_url],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


async def verify() -> None:
    sk = PrivateKey()

    # --- Part 1: cross-process storage visibility ---
    stored_event = make_event(sk, content="stored via handler A", kind=1)

    async with websockets.connect(f"ws://localhost:{HANDLER_A_PORT}") as handler_a:
        await handler_a.send(json.dumps(["EVENT", stored_event]))
        ok = json.loads(await asyncio.wait_for(handler_a.recv(), timeout=5))
        assert ok == ["OK", stored_event["id"], True, ""], ok
        print(f"  handler A accepted the event: {ok}")

    await asyncio.sleep(0.5)  # give the writer a moment to commit

    async with websockets.connect(f"ws://localhost:{HANDLER_B_PORT}") as handler_b:
        await handler_b.send(json.dumps(["REQ", "sub1", {"ids": [stored_event["id"]]}]))
        msg = json.loads(await asyncio.wait_for(handler_b.recv(), timeout=5))
        assert msg == ["EVENT", "sub1", stored_event], msg
        eose = json.loads(await asyncio.wait_for(handler_b.recv(), timeout=5))
        assert eose == ["EOSE", "sub1"], eose
        print("  PASSED: handler B found the event via its own storage connection")

    # --- Part 2: cross-process live fanout ---
    live_event = make_event(sk, content="live via handler A", kind=1)

    async with websockets.connect(f"ws://localhost:{HANDLER_B_PORT}") as subscriber:
        await subscriber.send(json.dumps(["REQ", "sub2", {"kinds": [1]}]))
        while True:
            msg = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=5))
            if msg[0] == "EOSE":
                break

        async with websockets.connect(f"ws://localhost:{HANDLER_A_PORT}") as handler_a:
            await handler_a.send(json.dumps(["EVENT", live_event]))
            ok = json.loads(await asyncio.wait_for(handler_a.recv(), timeout=5))
            assert ok == ["OK", live_event["id"], True, ""], ok
            print(f"  handler A accepted the live event: {ok}")

        pushed = json.loads(await asyncio.wait_for(subscriber.recv(), timeout=5))
        assert pushed == ["EVENT", "sub2", live_event], pushed
        print("  PASSED: handler B's subscriber received the live push via RedisBroadcaster")


class _HelpFormatter(argparse.RawDescriptionHelpFormatter, argparse.ArgumentDefaultsHelpFormatter):
    """Preserves the module docstring's own line breaks (RawDescription)
    while also showing each argument's default value (ArgumentDefaults) —
    neither formatter alone does both."""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=_HelpFormatter)
    parser.add_argument("--redis-url", default="redis://localhost:6379",
                         help="Redis instance shared by all processes")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = str(Path(tmp_dir) / "verify_multiprocess.db")

        print(f"Starting writer (db={db_path})...")
        procs = [start_writer(db_path, args.redis_url)]
        print(f"Starting handler A (port {HANDLER_A_PORT})...")
        procs.append(start_handler(HANDLER_A_PORT, HANDLER_A_METRICS_PORT, db_path, args.redis_url))
        print(f"Starting handler B (port {HANDLER_B_PORT})...")
        procs.append(start_handler(HANDLER_B_PORT, HANDLER_B_METRICS_PORT, db_path, args.redis_url))

        try:
            wait_for_port(HANDLER_A_PORT)
            wait_for_port(HANDLER_B_PORT)
            print()
            asyncio.run(verify())
            print("\nALL CHECKS PASSED: writer/connection-handler split works across real separate processes")
        except Exception:
            print("\nFAILED — process output follows:", file=sys.stderr)
            for proc in procs:
                proc.terminate()
            for proc in procs:
                try:
                    out, _ = proc.communicate(timeout=5)
                    print(out, file=sys.stderr)
                except subprocess.TimeoutExpired:
                    proc.kill()
            raise
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.terminate()
            for proc in procs:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == "__main__":
    main()
