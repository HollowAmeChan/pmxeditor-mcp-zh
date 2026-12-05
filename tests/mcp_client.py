"""PMX エディタの MCP サーバーを素の JSON-RPC で叩く小さな道具。

MCP クライアントを用意しなくても、この 1 ファイルでひととおり試せる。

    py mcp_client.py                       … 道具の一覧
    py mcp_client.py get_model_info        … 引数なしの道具
    py mcp_client.py get_bone "{\\"name\\": \\"左腕\\"}"

PMX エディタをプラグイン入りで起動しておくこと。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request


HOST = "127.0.0.1"
PATH = "/mcp"


class NotRunning(ConnectionError):
    """The selected local PE instance did not answer."""


def _explain(url):
    return (
        "PMX エディタの MCP サーバー (%s) に繋がりません。\n"
        "\n"
        "  1. PMX エディタが起動しているか。**起動と同時にサーバーが立ちます。**\n"
        "  2. PmxMcpPlugin.dll が PMX エディタの _plugin\\User\\ に入っているか。\n"
        "     入れた後は PMX エディタを起動し直すまで読み込まれません。\n"
        "  3. [編集]-[プラグイン]-[MCP Server] で状態を確認できます。\n"
        "  4. ポートを変えている場合は PmxMcpPlugin.json に合わせてください。\n"
        "  5. PMX エディタを 2 つ起動していると、後から起動したほうは\n"
        "     ポートを取れません。" % url
    )


class ProtocolError(RuntimeError):
    """The HTTP or JSON-RPC request failed."""


class Client:
    def __init__(self, port=None):
        if port is None:
            try:
                port = int(os.environ.get("PMX_MCP_PORT", "38731"))
            except ValueError as error:
                raise ValueError("PMX_MCP_PORT must be an integer from 1 to 65535.") from error
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Supply a PE port from 1 to 65535.")
        self.port = port
        self.url = f"http://{HOST}:{port}{PATH}"
        self.session = None

    def rpc(self, method, params=None):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                           "params": params or {}}, allow_nan=False).encode()
        headers = {"Content-Type": "application/json", "Origin": "http://" + HOST,
                   "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        req = urllib.request.Request(self.url, body, headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                if method == "initialize":
                    self.session = response.headers.get("Mcp-Session-Id")
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            raise ProtocolError(f"{self.url}: HTTP {error.code} {error.reason}") from error
        except urllib.error.URLError as error:
            raise NotRunning(_explain(self.url) + f"\n\n  ({error.reason})") from error
        if raw.startswith(("event:", "data:")):
            raw = "".join(line[5:] for line in raw.splitlines() if line.startswith("data:"))
        reply = json.loads(raw)
        if "error" in reply:
            raise ProtocolError(json.dumps(reply["error"], ensure_ascii=False))
        return reply["result"]

    def start(self):
        return self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "pmx-python", "version": "1"}})

    def close(self):
        if not self.session:
            return
        req = urllib.request.Request(self.url, headers={"Mcp-Session-Id": self.session}, method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=2):
                pass
        except OSError:
            # A disconnected host expires abandoned sessions. Never mask the job's result.
            pass
        finally:
            self.session = None

    def call(self, name, args=None):
        result = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        blocks = []
        for block in result.get("content", []):
            if block.get("type") == "text":
                blocks.append(block["text"])
            else:
                blocks.append("<%s %d文字>" % (block.get("type"), len(block.get("data", ""))))
        return "\n".join(blocks), result

    def call_json(self, name, **args):
        text, result = self.call(name, args)
        if result.get("isError"):
            raise RuntimeError(f"{name}: {text}")
        if "structuredContent" in result:
            return result["structuredContent"]
        return json.loads(text)


def wait_for_fix(job, query, timeout):
    """Wait for an existing native job; a timeout leaves the native job running."""
    job_id = job["job_id"]
    deadline = time.monotonic() + timeout
    last_status = None
    while job["status"] not in ("completed", "failed"):
        if job["status"] != last_status:
            print(f'{job_id} {job["status"]}: {job.get("message") or ""}', file=sys.stderr)
            if job.get("staging_path"):
                print(job["staging_path"], file=sys.stderr)
            last_status = job["status"]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Stopped waiting. Check preview_export_fix with job_id {job_id}.")
        if job.get("max_wait_ms"):
            wait_ms = min(job["max_wait_ms"], int(remaining * 1000))
            job = query("preview_export_fix", job_id=job_id, wait_ms=wait_ms)
        else:
            # Older plugins only support immediate status queries.
            time.sleep(min(remaining, .25))
            job = query("preview_export_fix", job_id=job_id)
    if job["status"] != "completed":
        raise RuntimeError(job.get("message") or "Fix export failed.")
    return job


_default = None


def default_client():
    global _default
    if _default is None:
        _default = Client()
    return _default


def __getattr__(name):
    # Existing scripts import PORT and URL. Read the default endpoint lazily so
    # importing Client(port=...) also works with an unrelated default setting.
    if name in ("PORT", "URL"):
        return getattr(default_client(), name.lower())
    raise AttributeError(name)


def rpc(method, params=None):
    return default_client().rpc(method, params)


def start():
    return default_client().start()


def call(name, args=None):
    return default_client().call(name, args)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        start()
        if len(sys.argv) < 2:
            for t in rpc("tools/list")["tools"]:
                head = (t.get("description") or "").splitlines()[0]
                print("  %-22s %s" % (t["name"], head[:80]))
            return 0
        args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
        text, result = call(sys.argv[1], args)
        if result.get("isError"):
            print(text, file=sys.stderr)
            return 1
        print(text)
        return 0
    except (ValueError, ProtocolError) as e:
        print(e, file=sys.stderr)
        return 1
    except NotRunning as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
