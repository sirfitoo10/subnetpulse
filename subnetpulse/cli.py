"""Command-line interface for collecting and viewing subnet health."""
import argparse
import sqlite3
import sys
import time

from .anomalies import collect
from .client import MockSource, SourceError, TaoswapSource
from .metrics import compute_metrics
from .report import render_report
from .store import Store


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(prog="subnetpulse")
    parser.add_argument("--db", default="subnetpulse.sqlite3", help="SQLite database path")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("watch", "report"):
        command = commands.add_parser(name)
        command.add_argument("netuid", type=int)
        command.add_argument("--live", action="store_true")
        if name == "watch":
            command.add_argument("--interval", type=positive, default=60)
            command.add_argument("--once", action="store_true")
    top = commands.add_parser("top")
    top.add_argument("--limit", type=positive, default=10)
    dashboard = commands.add_parser("serve")
    dashboard.add_argument("--live", action="store_true")
    dashboard.add_argument("--host", default="127.0.0.1")
    dashboard.add_argument("--port", type=int, default=3000)
    dashboard.add_argument("--refresh", type=positive, default=60)
    args = parser.parse_args(argv)

    try:
        return run(args)
    except KeyboardInterrupt:
        return 0
    except (SourceError, OSError, sqlite3.Error) as exc:
        print(f"subnetpulse: {exc}", file=sys.stderr)
        return 1


def run(args):
    store = Store(args.db)
    if args.command == "top":
        rankings = []
        for uid in store.list_netuids():
            series = store.load_series(uid, limit=2)
            previous = series[-2] if len(series) > 1 else None
            score = compute_metrics(series[-1], previous)["health_score"]
            rankings.append((-score, uid, series[-1].get("name", "")))
        for score, uid, name in sorted(rankings)[:args.limit]:
            print(f"{-score:5.1f}  #{uid}  {name}")
        if not rankings:
            print("No stored snapshots.")
        return 0

    source = TaoswapSource() if args.live else MockSource()
    if args.command == "serve":
        from .dashboard import serve
        serve(store, source, args.host, args.port, args.refresh)
        return 0

    while True:
        try:
            snapshot, previous, alerts = collect(source, store, args.netuid)
            print(render_report(snapshot, previous, alerts), flush=True)
        except SourceError as exc:
            if args.command == "report" or args.once:
                raise
            print(f"subnetpulse: {exc}. Retrying in {args.interval}s.", file=sys.stderr)
        if args.command == "report" or args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
