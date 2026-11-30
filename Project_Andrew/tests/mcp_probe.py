"""Shows exactly what the windows-mcp server says. Run from C:\\CAIOS with the bridge's windows-mcp up:
    python mcp_probe.py            (or: python mcp_probe.py http://localhost:8000/mcp)
Paste the output if the patched client still gets an error."""
import json
import sys
import urllib.error
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/mcp"
H = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


def post(payload, extra=None):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), headers={**H, **(extra or {})}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")
    except Exception as e:
        return None, {}, str(e)


print("== 1. tools/call WITHOUT a session (what the old client did)")
st, hd, body = post({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
print(st, body[:300], "\n")

print("== 2. initialize")
st, hd, body = post({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
    "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "probe", "version": "1"}}})
sid = next((v for k, v in hd.items() if k.lower() == "mcp-session-id"), None)
print(st, "content-type:", hd.get("Content-Type"), "| session id:", sid)
print(body[:400], "\n")

extra = {"Mcp-Session-Id": sid, "MCP-Protocol-Version": "2025-03-26"} if sid else {}
post({"jsonrpc": "2.0", "method": "notifications/initialized"}, extra)

def sse_json(body, rpc_id):
    """The JSON-RPC message for rpc_id from a plain-JSON or event-stream body."""
    for line in body.splitlines() or [body]:
        chunk = line[5:].strip() if line.startswith("data:") else line.strip()
        try:
            msg = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(msg, dict) and msg.get("id") == rpc_id:
            return msg
    return {}


print("== 3. tools/list WITH the session")
st, hd, body = post({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, extra)
tools = {t["name"]: t for t in sse_json(body, 2).get("result", {}).get("tools", [])}
print(st, "tool names:", list(tools) or body[:300])
for name in ("PowerShell", "Shell", "Screenshot", "Snapshot", "FileSystem"):
    if name in tools:
        sch = tools[name].get("inputSchema", {})
        print(f"  {name}: args={list(sch.get('properties', {}))} required={sch.get('required', [])}")

ps = next((n for n in tools if n.lower() in ("powershell", "shell")), None)
if ps:
    sch = tools[ps].get("inputSchema", {})
    arg = "command" if "command" in sch.get("properties", {}) else (sch.get("required") or ["command"])[0]
    print(f"\n== 4. call {ps} with {{{arg!r}: 'Get-Date'}}")
    st, hd, body = post({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                         "params": {"name": ps, "arguments": {arg: "Get-Date"}}}, extra)
    print(st, body[:600])
