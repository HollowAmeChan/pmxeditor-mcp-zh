"""Exercise real bake CLI subprocesses against five fake loopback PE endpoints."""
import argparse
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pe_bake_batch


def payload(patch):
    return json.dumps(patch, sort_keys=True).encode()


class FakePE(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        is_init = req["method"] == "initialize"
        if is_init:
            result = {}
        else:
            try:
                if self.headers.get("Mcp-Session-Id") != str(self.server.server_port):
                    raise ValueError("Crossed client session")
                tool = req["params"]
                result = self.invoke(tool["name"], tool["arguments"])
                result = {"content": [{"type": "text", "text": json.dumps(result)}]}
            except Exception as exc:
                result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Mcp-Session-Id", str(self.server.server_port))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def invoke(self, name, args):
        server = self.server
        if name == "open_model":
            if server.busy:
                raise ValueError("Two cases used the same port at once")
            server.busy = True
            server.patch = None
        elif name == "set_physics_batch":
            server.patch = args
        elif name == "preview_load_vmd":
            pass
        elif name == "preview_export_fix":
            output = Path(args["path"])
            if not server.calls:
                server.barrier.wait(timeout=20)
            server.calls.append(output.stem)
            if output.stem == server.fail:
                raise ValueError("Injected worker failure")
            content = payload(server.patch)
            output.write_bytes(content)
            server.busy = False
            return {"job_id": output.stem, "status": "completed", "bone_key_count": 1, "bytes": len(content)}
        else:
            raise ValueError(f"Unexpected tool {name}")
        return {}


def verify(root, inject_failure):
    cases = {f"case{i}": {"bodies": [{"index": i, "mass": 0.3}]} for i in range(9)}
    cases["case0"] = None
    folder = root / ("failure" if inject_failure else "success")
    folder.mkdir()
    manifest = folder / "cases.json"
    manifest.write_text(json.dumps(cases), encoding="utf-8")
    ref = folder / "reference"
    ref.mkdir()
    for name, patch in cases.items():
        (ref / (name + ".vmd")).write_bytes(payload(patch))
    if inject_failure:
        (ref / "case4.vmd").write_bytes(b"different reference")
    barrier = Barrier(5)
    with ExitStack() as stack:
        servers = []
        for _ in range(5):
            server = stack.enter_context(HTTPServer(("127.0.0.1", 0), FakePE))
            server.calls = []
            server.barrier = barrier
            server.busy = False
            server.fail = "case0" if inject_failure else None
            thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            stack.callback(server.shutdown)
            servers.append(server)
        out = folder / "output"
        args = argparse.Namespace(cases=manifest, output=out, model=root / "fixture.pmx",
                                  motion=root / "input.vmd", ports=[s.server_port for s in servers],
                                  timeout=30, compare_with=ref)
        status = pe_bake_batch.run(args)
        rows = json.loads((out / "batch.json").read_text("utf-8"))["cases"]
        assert [r["name"] for r in rows] == list(cases)
        assert sorted(name for s in servers for name in s.calls) == sorted(cases)
        expected_failures = {"case0", "case4"} if inject_failure else set()
        assert {r["name"] for r in rows if "error" in r} == expected_failures
        assert status == int(inject_failure)
        assert all(r.get("matches_reference") for r in rows if r["name"] not in expected_failures)
        if inject_failure:
            assert servers[0].calls == ["case0"]  # Never assign another case to the failed instance.
            assert rows[4]["matches_reference"] is False


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "fixture.pmx").touch()
        (root / "input.vmd").touch()
        verify(root, False)
        verify(root, True)
    print("Verified 5 simultaneous isolated CLI clients, queued cases, worker failure and hash mismatches.")
