"""Local browser client for bounded investigations over one configured snapshot."""
import argparse
import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from .catalog import open_catalog
from .contracts import Scope
from .controller import investigate


def handler_for(catalog, model=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(files("nr_rca").joinpath("chat.html").read_bytes())

        def do_POST(self):
            if self.path != "/investigate":
                return self.send_error(404)
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + self.headers.get("Host", ""):
                return self.send_error(403)
            if self.headers.get_content_type() != "application/json":
                return self.send_error(415)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 32000:
                    return self.send_error(413)
                intent = json.loads(self.rfile.read(size))["intent"]
                if not isinstance(intent, str) or not intent.strip():
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            def emit(event):
                self.wfile.write(json.dumps(event).encode() + b"\n")
                self.wfile.flush()

            try:
                options = {}
                if model:
                    from .agents import DeepEvidenceWorker, DeepInterpreter, DeepPlanner
                    options.update(planner=DeepPlanner(model), interpreter=DeepInterpreter(model),
                                   workers={"interpret": DeepEvidenceWorker(model, catalog)})
                emit({"type": "started", "snapshot": catalog.snapshot})
                report = asyncio.run(investigate(catalog, intent, Scope(), on_event=emit, **options))
                emit({"type": "report", "report": report})
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception as exc:
                emit({"type": "error", "message": type(exc).__name__})
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot")
    parser.add_argument("--model")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(open_catalog(args.snapshot), args.model)) as server:
        print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
