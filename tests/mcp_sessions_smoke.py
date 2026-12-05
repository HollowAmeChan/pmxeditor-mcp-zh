"""Verify two independent Streamable HTTP MCP sessions against a running plugin."""
from http.client import HTTPConnection
import json

from mcp_client import HOST, PATH, PORT


def request(method, message=None, session=None, expected=200):
    headers = {"Origin": "http://" + HOST, "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
        headers["MCP-Protocol-Version"] = "2025-06-18"
    body = None
    if message is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(message).encode()
    connection = HTTPConnection(HOST, PORT, timeout=15)
    try:
        connection.request(method, PATH, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        if response.status != expected:
            raise AssertionError(f"{method} {PATH}: expected {expected}, got {response.status}: {raw!r}")
        return response.getheader("Mcp-Session-Id"), json.loads(raw) if raw else None
    finally:
        connection.close()


def initialize(name):
    session, reply = request("POST", {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": name, "version": "1"}},
    })
    if not session or reply["result"]["protocolVersion"] != "2025-06-18":
        raise AssertionError("The server did not establish the requested MCP session.")
    return session


def list_tools(session, expected=200):
    _, reply = request("POST", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                       session, expected)
    if expected == 200 and not reply["result"]["tools"]:
        raise AssertionError("Expected tools/list to return registered tools.")
    if expected == 404 and "error" not in reply:
        raise AssertionError("Expected a JSON-RPC error for the retired session.")


def main():
    active = []
    try:
        first = initialize("session-test-a")
        active.append(first)
        second = initialize("session-test-b")
        if second == first:
            raise AssertionError("Independent MCP clients received the same session ID.")
        active.append(second)
        for session in active:
            request("POST", {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    session, expected=202)
            list_tools(session)
        request("DELETE", session=first)
        active.remove(first)
        list_tools(first, expected=404)
        list_tools(second)
    finally:
        for session in active:
            request("DELETE", session=session)
    print("Verified independent sessions: the deleted client receives 404 and the other can query tools.")


if __name__ == "__main__":
    main()
