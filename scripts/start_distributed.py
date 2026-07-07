"""
Starts a local multi-process relay deployment for stress testing behind
a single URL: one Writer process plus N connection-handler processes,
on the ports loadbalancer/nginx.conf's upstream block expects — so
stress scripts can point at the same default (ws://localhost:9700) they'd
use against a single-process relay, going through nginx transparently.

Requires Redis and the nginx load balancer running first:
    docker compose up -d

Usage:
    uv run python scripts/start_distributed.py
    uv run python scripts/start_distributed.py --handlers 8 --db /tmp/relay.db

Stop with Ctrl+C — all child processes are cleaned up together.
"""

import argparse
import signal
import subprocess
import sys
import tempfile
import time

HANDLER_BASE_PORT = 9800
METRICS_BASE_PORT = 9801


def _raise_keyboard_interrupt(signum, frame):
    # Ctrl+C (SIGINT) already raises KeyboardInterrupt in Python by default,
    # but plain `kill <pid>` sends SIGTERM, which doesn't — without this,
    # SIGTERM bypasses the try/finally cleanup below entirely and orphans
    # every child process (found by actually killing this script and
    # checking `ps` afterward, not by inspection).
    raise KeyboardInterrupt


class _HelpFormatter(argparse.RawDescriptionHelpFormatter, argparse.ArgumentDefaultsHelpFormatter):
    """Preserves the module docstring's own line breaks (RawDescription)
    while also showing each argument's default value (ArgumentDefaults) —
    neither formatter alone does both."""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=_HelpFormatter)
    parser.add_argument(
        "--handlers", type=int, default=4,
        help="Number of connection-handler processes — must match "
             "loadbalancer/nginx.conf's upstream block"
    )
    parser.add_argument(
        "--db", default=None,
        help="SQLite file path shared by all processes; if not given, a fresh tempfile is created"
    )
    parser.add_argument("--redis-url", default="redis://localhost:6379",
                         help="Redis instance shared by all processes")
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)

    db_path = args.db or tempfile.mkstemp(suffix=".db", prefix="distributed_")[1]

    print(f"Starting distributed relay: 1 writer + {args.handlers} handlers, db={db_path}")
    procs = [
        subprocess.Popen(
            ["uv", "run", "python", "-m", "relay.writer", "--db", db_path, "--redis-url", args.redis_url]
        )
    ]

    for i in range(args.handlers):
        port = HANDLER_BASE_PORT + i * 2
        metrics_port = METRICS_BASE_PORT + i * 2
        procs.append(subprocess.Popen([
            "uv", "run", "python", "-m", "relay",
            # 0.0.0.0, not the default "localhost": nginx (in its own
            # container) reaches this process via the host's network
            # (host.docker.internal), which "localhost" doesn't accept
            # connections from.
            "--host", "0.0.0.0",
            "--port", str(port), "--metrics-port", str(metrics_port),
            "--db", db_path, "--redis-url", args.redis_url,
        ]))
        print(f"  handler {i + 1}: ws://localhost:{port} (metrics on :{metrics_port})")

    print(
        "\nAll processes started. Point stress scripts at ws://localhost:9700 "
        "(the nginx load balancer — make sure 'docker compose up -d' is running).\n"
        "Press Ctrl+C to stop everything.\n"
    )

    try:
        while True:
            time.sleep(1)
            for i, p in enumerate(procs):
                if p.poll() is not None:
                    print(f"WARNING: process {i} exited unexpectedly (code {p.returncode})", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        print("\nStopping all processes...")
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
