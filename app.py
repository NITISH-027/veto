#!/usr/bin/env python3
"""Build the dashboard and serve it.

    python app.py                     # build, then serve on http://127.0.0.1:8000
    python app.py --build-only        # just write dashboard.html
    python app.py --as-of 2025-09-12  # replay the decision on a past session
"""
import argparse
import functools
import http.server
import os
import socketserver

from veto import attention as att
from veto import data as d
from veto import dashboard
from veto.config import DEFAULT_COSTS, DEFAULT_CONFIG, SHIPPED_DISABLED_GATES
from veto.live import live_decision

DISABLED = SHIPPED_DISABLED_GATES


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):                                  # noqa: N802
        if self.path in ("/", "/index.html"):
            self.path = "/dashboard.html"
        return super().do_GET()

    def log_message(self, fmt, *args):
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outputs", default="outputs")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--out", default="dashboard.html")
    ap.add_argument("--as-of", default=None, help="replay a past session, YYYY-MM-DD")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--build-only", action="store_true")
    args = ap.parse_args()

    live = None
    if args.as_of:
        prices = d.load_prices(args.data_dir, d.symbol_list(os.path.join(args.data_dir, "nifty50.csv")))
        attention = att.attention_lookup(DEFAULT_CONFIG, os.path.join(args.data_dir, "attention"))
        live = live_decision(prices, DEFAULT_CONFIG, DEFAULT_COSTS, attention,
                             as_of=args.as_of, disabled=DISABLED)
        live["replay"] = True

    path = dashboard.write(args.outputs, args.out, live=live)
    print(f"wrote {path}")

    if args.build_only:
        return

    handler = functools.partial(Handler, directory=os.getcwd())
    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
        print(f"VETO on http://127.0.0.1:{args.port}  (ctrl-c to stop)")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
