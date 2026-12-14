"""Run an actual Serena MCP recovery integration test with scripted model replies."""
import json
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main():
    observations = []

    class ModelEndpoint(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            request = json.loads(raw)
            context = json.loads(request["messages"][-1]["content"])
            observations.append(context)
            turn = len(observations)
            if turn <= 2:
                decision = {"action": "find_literal", "arguments": {"text": "add_one"}, "answer": ""}
            elif turn == 3 and context["discovered_files"]:
                decision = {"action": "find_symbol", "arguments": {
                    "name_path_pattern": "add_one", "relative_path": context["discovered_files"][0],
                    "include_body": True}, "answer": ""}
            else:
                decision = {"action": "final", "arguments": {}, "answer": "Scripted recovery complete."}
            response = json.dumps({"choices": [{"message": {
                "role": "assistant", "content": json.dumps(decision)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    pilot = Path(__file__).with_name("pilot.py")
    with TemporaryDirectory(prefix="serena-recovery-") as directory, \
            ThreadingHTTPServer(("127.0.0.1", 0), ModelEndpoint) as server:
        source = Path(directory).resolve()
        c_file = source / "consumer.c"
        c_file.write_text("int add_one(int n) { return n + 1; }\n")
        (source / "compile_commands.json").write_text(json.dumps([{
            "directory": str(source), "file": str(c_file),
            "arguments": ["cc", "-c", str(c_file)],
        }]))
        config = source / ".serena"
        config.mkdir()
        (config / "project.yml").write_text(
            f"project_name: {source.name}\nlanguage_servers: [cpp]\nread_only: true\n"
        )
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            result = subprocess.run([
                sys.executable, str(pilot), str(source), "--profile", "guided",
                "--json-router", "--question", "Where is add_one defined?", "--model", "scripted",
                "--base-url", f"http://127.0.0.1:{server.server_port}/v1",
            ], check=True, capture_output=True, text=True, timeout=120)
        except subprocess.CalledProcessError as exc:
            sys.stderr.write(exc.stderr)
            raise
        finally:
            server.shutdown()

    assert len(observations) == 4
    assert observations[1]["unopened_search_leads"]
    assert observations[2]["rejected_actions"][0]["action"] == "find_literal"
    assert "already ran" in observations[2]["rejected_actions"][0]["reason"]
    assert sum(item.get("call") == "find_literal" for item in observations[3]["observations"]) == 1
    assert any(item.get("result") == "find_symbol" and "return" in item.get("text", "")
               for item in observations[3]["observations"])
    assert "Scripted recovery complete." in result.stdout
    print("PASS: duplicate blocked, lead preserved, real Serena symbol lookup recovered.")


if __name__ == "__main__":
    main()
