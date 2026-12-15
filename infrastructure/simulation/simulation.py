import os
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NODE_ID = os.getenv("NODE_ID", "unknown")
START_TIME = time.monotonic()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            status = 200
            body = "OK\n"

        elif self.path == "/metrics":
            status = 200
            body = (
                "# TYPE simulation_up gauge\n"
                "simulation_up 1\n"
                "# TYPE simulation_uptime_seconds gauge\n"
                f"simulation_uptime_seconds "
                f"{time.monotonic() - START_TIME:.2f}\n"
            )

        else:
            status = 404
            body = "Not Found\n"

        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))
    print(f"Starting simulation: {NODE_ID}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8001), Handler).serve_forever()
