"""Server-rendered dashboard built with the standard library."""
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .anomalies import collect
from .client import SourceError
from .metrics import compute_metrics
from .report import render_report


CSS = """
:root { color-scheme: dark; background:#101520; color:#eef3ff;
  font: 16px/1.6 system-ui, sans-serif; }
main { max-width: 54rem; margin: 3rem auto; padding: 0 1rem; }
a { color:#a9dcff; }
a:focus-visible { outline: 2px solid #a9dcff; }
table { width:100%; border-collapse:collapse; }
th, td { text-align:left; padding:.6rem; border-bottom:1px solid #354058; }
td:last-child { font-variant-numeric:tabular-nums; }
pre { white-space:pre-wrap; overflow-wrap:anywhere; padding:1rem;
  background:#1a2334; border-radius:.5rem; font:inherit; }
.notice { color:#ffd49e; }
"""


def make_handler(store, source, refresh=60):
    if refresh < 1:
        raise ValueError("refresh must be positive")

    class Handler(BaseHTTPRequestHandler):
        def page(self, title, body, status=200):
            safe_title = escape(title)
            document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{refresh}">
<title>{safe_title} · SubnetPulse</title><style>{CSS}</style>
</head><body><main><h1>{safe_title}</h1>{body}</main></body></html>"""
            payload = document.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def index(self):
            catalog = {}
            notice = ""
            try:
                catalog = {row["id"]: row["name"] for row in source.list_subnets()}
            except SourceError as exc:
                notice = f'<p class="notice">{escape(str(exc))}</p>'
            rows = []
            for uid in sorted(catalog.keys() | set(store.list_netuids())):
                series = store.load_series(uid, limit=2)
                name = catalog.get(uid, f"Subnet {uid}")
                score = "Awaiting snapshot"
                if series:
                    name = series[-1].get("name") or name
                    previous = series[-2] if len(series) > 1 else None
                    health = compute_metrics(series[-1], previous)["health_score"]
                    score = f"{health:.1f} / 100"
                rows.append(f'<tr><td><a href="/subnet/{uid}">{escape(name)}</a>'
                            f'</td><td>{uid}</td><td>{score}</td></tr>')
            if rows:
                body = ("<table><thead><tr><th>Subnet</th><th>ID</th><th>Health</th>"
                        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
            else:
                body = "<p>No subnets available.</p>"
            self.page("SubnetPulse", notice + body)

        def detail(self, uid):
            history = store.load_series(uid)
            notice = ""
            backlink = '<p><a href="/">All subnets</a></p>'
            if not history or (
                datetime.now(timezone.utc) - datetime.fromisoformat(history[-1]["timestamp"])
            ).total_seconds() >= refresh:
                try:
                    snapshot, previous, alerts = collect(source, store, uid, history)
                except SourceError as exc:
                    notice = f'<p class="notice">{escape(str(exc))}</p>'
                    if not history:
                        self.page(f"Subnet {uid}", backlink + notice, 502)
                        return
                else:
                    self.show_detail(snapshot, previous, alerts, backlink)
                    return
            snapshot = history[-1]
            previous = history[-2] if len(history) > 1 else None
            alerts = store.load_alerts(uid, limit=1)
            self.show_detail(snapshot, previous, alerts, backlink + notice)

        def show_detail(self, snapshot, previous, alerts, prefix):
            report = render_report(snapshot, previous, alerts).split("\n", 1)[1]
            shares = compute_metrics(snapshot, previous)["emission_share"]
            rows = "".join(f"<tr><td>{uid}</td><td>{share:.2%}</td></tr>"
                           for uid, share in sorted(shares.items()))
            emission = ('<h2>Emission by neuron</h2><table><thead><tr><th>UID</th>'
                        '<th>Share</th></tr></thead><tbody>' + rows + "</tbody></table>")
            timestamp = escape(snapshot["timestamp"])
            self.page(f"{snapshot['name']} (#{snapshot['netuid']})",
                      prefix + f"<p>Snapshot taken {timestamp}</p>"
                      f"<pre>{escape(report)}</pre>" + emission)

        def do_GET(self):
            path = urlsplit(self.path).path
            prefix = "/subnet/"
            uid = path.removeprefix(prefix)
            if path == "/":
                self.index()
            elif path.startswith(prefix) and uid.isascii() and uid.isdecimal() and len(uid) <= 9:
                self.detail(int(uid))
            else:
                self.page("Page unavailable", '<p><a href="/">All subnets</a></p>', 404)

    return Handler


def serve(store, source, host="127.0.0.1", port=3000, refresh=60):
    with ThreadingHTTPServer((host, port), make_handler(store, source, refresh)) as server:
        print(f"SubnetPulse listening on http://{host}:{server.server_port}", flush=True)
        server.serve_forever()
