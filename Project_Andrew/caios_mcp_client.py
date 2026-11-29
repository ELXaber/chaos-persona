#V11282026
# =============================================================================
# CAIOS PROJECT ANDREW: MCP JSON-RPC client for CAIOS
# Talks to two MCP servers that should be running alongside caios_bridge.py:
#
#   Server A: @modelcontextprotocol/server-filesystem (Node.js, stdio→HTTP)
#     Start: npx @modelcontextprotocol/server-filesystem C:\CAIOS
#     Default port: 3000  (or whatever you set with --port)
#     Used for: read_file, list_directory, search_files on C:\CAIOS
#
#   Server B: windows-mcp (Python, SSE transport)
#     Start: uvx windows-mcp serve --transport sse --host localhost --port 8000
#     Used for: PowerShell, Screenshot, Click, Snapshot, Scrape, etc.
#
# MCP protocol used here:
#   - JSON-RPC 2.0 over HTTP POST to /mcp  (filesystem server)
#   - JSON-RPC 2.0 over HTTP POST to /messages (windows-mcp SSE)
# Both return application/json for tool calls.
#
# Usage inside caios_bridge.py:
#   from caios_mcp_client import MCPClient, mcp_tool
#   result = mcp_tool('read_file', {'path': 'C:/CAIOS/orchestrator.py'})
#
# Copyright (c) 2025 Jonathan Schack. License: GPL-3.0 -See LICENSE for details- Contact: X @el_xaber or cai-os.com
# =============================================================================

import json
import re
import urllib.request
import urllib.error
from typing import Any, Dict, Optional, List

# =============================================================================
# Configuration; change ports here if you started the servers differently
# =============================================================================

FS_MCP_URL   = 'http://localhost:3000'   # @modelcontextprotocol/server-filesystem
WIN_MCP_URL  = 'http://localhost:8000'   # windows-mcp

# Timeout for MCP calls (seconds)
MCP_TIMEOUT  = 15
PROTOCOL = '2025-03-26'
_SESSIONS: Dict[str, Dict[str, Any]] = {}      # full endpoint URL -> {'sid': str|None, 'ok': bool}
_TOOLNAMES: Dict[str, List[str]] = {}          # base URL -> tool names the server really exposes

# What the client calls a tool -> names servers have used for it, best first (matched case-insensitively).
_ALIASES = {
    'powershell': ('powershell', 'shell', 'powershell-tool'),
    'screenshot': ('screenshot', 'snapshot', 'state-tool'),
    'snapshot':   ('snapshot', 'state-tool', 'screenshot'),
    'state':      ('state', 'state-tool', 'snapshot'),
}

# Tools that live on the filesystem server
FS_TOOLS = {
    'read_file',
    'write_file',
    'list_directory',
    'search_files',
    'get_file_info',
    'create_directory',
    'move_file',
    'delete_file',
}

# Tools that live on windows-mcp
WIN_TOOLS = {
    'screenshot',
    'click',
    'snapshot',
    'state',
    'type',
    'key',
    'scroll',
    'powershell',
    'registry',
    'scrape',
    'app',
    'clipboard',
    'process',
}

# =============================================================================
# Low-level JSON-RPC caller
# =============================================================================

def _jsonrpc_call(base_url: str, method: str, params: Dict, rpc_id: int = 1) -> Dict[str, Any]:
    """Same contract as before: returns the JSON-RPC response dict, or {'error': {...}} on failure."""
    if base_url.endswith('/sse'):
        endpoints = ['']
    elif 'localhost:8000' in base_url:
        endpoints = ['/mcp', '/messages']
    else:
        endpoints = ['/mcp']

    last_error = None
    for endpoint in endpoints:
        url = base_url.rstrip('/') + endpoint
        if method == 'initialize':       # callers use this as a ping: do a fresh handshake
            _SESSIONS.pop(url, None)
            s = _ensure_session(url)
            if s['ok']:
                return {'jsonrpc': '2.0', 'id': rpc_id, 'result': {'session': bool(s['sid'])}}
            last_error = s.get('err', 'initialize failed')
            continue
        payload = {'jsonrpc': '2.0', 'id': rpc_id, 'method': method, 'params': params}
        for attempt in (1, 2):
            s = _ensure_session(url)
            try:
                body, ctype, _ = _post(url, payload, s['sid'] if s['ok'] else None)
                return _parse_body(body, ctype, rpc_id)
            except urllib.error.HTTPError as e:
                last_error = f'HTTP {e.code}: {e.reason}'
                if attempt == 1 and e.code in (400, 404) and s['ok']:
                    _SESSIONS.pop(url, None)     # expired/unknown session: re-handshake once
                    continue
                break
            except urllib.error.URLError as e:
                last_error = f'Connection error: {e.reason}'
                break
            except Exception as e:
                last_error = str(e)
                break
        if last_error and not last_error.startswith('HTTP 404'):
            break
    return {'jsonrpc': '2.0', 'id': rpc_id, 'error': {'code': -32000, 'message': last_error or 'Unknown error'}}

# =============================================================================
# MCP Client class
# =============================================================================

class MCPClient:
    """
    Wraps both MCP servers with a single call interface.
    Automatically routes to the right server based on tool name.
    """

    def __init__(self,
                 fs_url: str = FS_MCP_URL,
                 win_url: str = WIN_MCP_URL):
        self.fs_url  = fs_url
        self.win_url = win_url
        self._id = 0
        self._fs_available  = None
        self._win_available = None

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _check_server(self, base_url: str) -> bool:
        """Ping the server with an initialize call."""
        result = _jsonrpc_call(base_url, 'initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'caios-bridge', 'version': '1.0'},
        }, rpc_id=0)
        if 'error' not in result:
            return True
        # Fallback: check if the SSE endpoint is reachable
        try:
            import urllib.request
            urllib.request.urlopen(
                base_url.rstrip('/') + '/sse', timeout=3
            )
            return True
        except Exception:
            return False

    def fs_available(self) -> bool:
        if self._fs_available is None:
            try:
                self._fs_available = self._check_server(self.fs_url)
            except Exception:
                self._fs_available = False
        return self._fs_available

    def reset_availability_cache(self):
        self._fs_available = None
        self._win_available = None

    def win_available(self) -> bool:
        if self._win_available is None:
            try:
                import socket
                with socket.create_connection(('localhost', 8000), timeout=2):
                    self._win_available = True
            except OSError:
                self._win_available = False
        return self._win_available

    def status(self) -> Dict[str, Any]:
        """Return availability of both servers and their URLs."""
        return {
            'filesystem_server': self.fs_available(),
            'windows_mcp': self.win_available(),
            'fs_url': self.fs_url,
            'win_url': self.win_url,
        }

    def list_tools(self, server: str = 'fs') -> List[Dict]:
        """
        Ask a server what tools it exposes (MCP tools/list method).
        server: 'fs' or 'win'
        """
        base = self.fs_url if server == 'fs' else self.win_url
        result = _jsonrpc_call(base, 'tools/list', {}, self._next_id())
        if 'error' in result:
            return []
        return result.get('result', {}).get('tools', [])

    def call(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Call a tool by name. Routes to the correct server automatically.
        Returns a normalised result dict:
          { 'ok': bool, 'content': str, 'raw': dict }
        """
        tool_lower = tool_name.lower()

        # Route to correct server
        if tool_lower in WIN_TOOLS:
            if not self.win_available():
                return _error_result(
                    f"windows-mcp not available at {self.win_url}. "
                    f"Start it with: uvx windows-mcp serve --transport streamable-http --host localhost --port 8000"
                )
            base = self.win_url
        elif tool_lower in FS_TOOLS:
            if not self.fs_available():
                return _error_result(
                    f"Filesystem MCP not available at {self.fs_url}. "
                    f"Start it with: npx @modelcontextprotocol/server-filesystem C:\\CAIOS"
                )
            base = self.fs_url
        else:
            return _error_result(
                f"Tool '{tool_name}' is not recognized by either MCP server."
            )

        rpc_result = _jsonrpc_call(
            base,
            'tools/call',
            {'name': _resolve_tool_name(base, tool_name) if base == self.win_url else tool_name,
             'arguments': arguments},
            self._next_id(),
        )
        return _parse_mcp_result(rpc_result)

    # Convenience wrappers for common filesystem operations

    def read_file(self, path: str) -> Dict:
        """Read a file from the filesystem MCP server."""
        return self.call('read_file', {'path': path})

    def list_directory(self, path: str) -> Dict:
        """List contents of a directory."""
        return self.call('list_directory', {'path': path})

    def search_files(self, path: str, pattern: str) -> Dict:
        """Search for files matching a glob pattern under path."""
        return self.call('search_files', {'path': path, 'pattern': pattern})

    def write_file(self, path: str, content: str) -> Dict:
        """Write content to a file via the filesystem MCP server."""
        return self.call('write_file', {'path': path, 'content': content})

    # Convenience wrappers for windows-mcp

    def powershell(self, command: str) -> Dict:
        """Run a PowerShell command via windows-mcp."""
        return self.call('powershell', {'command': command})

    def screenshot(self) -> Dict:
        """Take a screenshot via windows-mcp."""
        return self.call('screenshot', {})

    def scrape(self, url: str) -> Dict:
        """Scrape a URL via windows-mcp's Scrape tool."""
        return self.call('scrape', {'url': url})

# =============================================================================
# Helpers
# =============================================================================

def _error_result(message: str) -> Dict:
    return {'ok': False, 'content': f'[MCP ERROR] {message}', 'raw': {}}


def _post(url: str, payload: Dict, session_id: Optional[str] = None, timeout: int = MCP_TIMEOUT):
    headers = {'Content-Type': 'application/json',
               'Accept': 'application/json, text/event-stream'}
    if session_id:
        headers['Mcp-Session-Id'] = session_id
        headers['MCP-Protocol-Version'] = PROTOCOL
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'),
                                 headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode('utf-8', errors='replace')
        return body, resp.headers.get('Content-Type', ''), resp.headers.get('Mcp-Session-Id')


def _parse_body(body: str, ctype: str, rpc_id: int) -> Dict:
    """Plain JSON, or an SSE stream whose 'data:' lines carry JSON-RPC messages."""
    if 'text/event-stream' in ctype:
        best = None
        for line in body.splitlines():
            if line.startswith('data:'):
                try:
                    msg = json.loads(line[5:].strip())
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get('id') == rpc_id:
                    return msg
                best = best or msg
        return best or {'jsonrpc': '2.0', 'id': rpc_id,
                        'error': {'code': -32000, 'message': 'empty event stream'}}
    return json.loads(body) if body.strip() else {'jsonrpc': '2.0', 'id': rpc_id, 'result': {}}


def _ensure_session(url: str) -> Dict[str, Any]:
    s = _SESSIONS.get(url)
    if s is not None:
        return s
    s = {'sid': None, 'ok': False}
    try:
        body, ctype, sid = _post(url, {'jsonrpc': '2.0', 'id': 0, 'method': 'initialize', 'params': {
            'protocolVersion': PROTOCOL, 'capabilities': {},
            'clientInfo': {'name': 'caios-bridge', 'version': '1.1'}}})
        if 'result' in _parse_body(body, ctype, 0):
            s['sid'], s['ok'] = sid, True
            try:
                _post(url, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, sid)
            except Exception:
                pass            # some servers answer notifications oddly; the session is still usable
    except Exception as e:
        s['err'] = str(e)
    _SESSIONS[url] = s
    return s


def _resolve_tool_name(base_url: str, requested: str) -> str:
    """Map the client's tool name to the name the server really exposes (case and alias tolerant)."""
    if base_url not in _TOOLNAMES:
        r = _jsonrpc_call(base_url, 'tools/list', {}, 99)
        _TOOLNAMES[base_url] = [t.get('name', '') for t in r.get('result', {}).get('tools', [])] \
            if 'error' not in r else []
    names = _TOOLNAMES[base_url]
    if not names:
        return requested
    low = {n.lower(): n for n in names}
    for cand in (requested.lower(), *_ALIASES.get(requested.lower(), ())):
        if cand in low:
            return low[cand]
    return requested


def _parse_mcp_result(rpc_result: Dict) -> Dict:
    """
    Normalise an MCP tools/call response into { ok, content, raw }.
    MCP returns content as a list of content blocks:
      [{ 'type': 'text', 'text': '...' }, ...]
    """
    if 'error' in rpc_result:
        err = rpc_result['error']
        msg = err.get('message', str(err)) if isinstance(err, dict) else str(err)
        return {'ok': False, 'content': f'[MCP ERROR] {msg}', 'raw': rpc_result}

    result = rpc_result.get('result', {})

    # MCP content blocks
    content_blocks = result.get('content', [])
    if isinstance(content_blocks, list):
        text_parts = []
        for block in content_blocks:
            if isinstance(block, dict):
                if block.get('type') == 'text':
                    text_parts.append(block.get('text', ''))
                elif block.get('type') == 'image':
                    text_parts.append('[IMAGE DATA — base64 omitted]')
            elif isinstance(block, str):
                text_parts.append(block)
        content = '\n'.join(text_parts)
    elif isinstance(content_blocks, str):
        content = content_blocks
    else:
        content = json.dumps(result)

    # Content returned by MCP servers is untrusted (scraped pages, file
    # contents, PowerShell output, etc.) and may contain literal
    # [TOOL:...] syntax intended to inject a tool call when this string
    # is later echoed into the LLM's context. Strip it at the source so
    # every caller of mcp_tool()/MCPClient.call() is covered, not just
    # whichever dispatcher happens to wrap the result.
    if isinstance(content, str):
        content = re.sub(r'\[TOOL:\w+[^\]]*\]', '[STRIPPED_TOOL_TAG]', content)

    is_error = result.get('isError', False)
    return {'ok': not is_error, 'content': content, 'raw': rpc_result}

# =============================================================================
# Module-level singleton + convenience function for caios_bridge.py
# =============================================================================

_client: Optional[MCPClient] = None


def get_client() -> MCPClient:
    """Return (or create) the module-level singleton client."""
    global _client
    if _client is None:
        _client = MCPClient()
    return _client


def mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """
    One-liner for caios_bridge.py and tool_dispatcher.py:
        result = mcp_tool('read_file', {'path': 'C:/CAIOS/readme.txt'})
        print(result['content'])
    """
    return get_client().call(tool_name, arguments)


def mcp_status() -> Dict[str, Any]:
    """Quick status check for the /api/boot endpoint."""
    return get_client().status()

# =============================================================================
# CLI test; python caios_mcp_client.py
# =============================================================================

if __name__ == '__main__':
    print('=' * 60)
    print('  CAIOS MCP Client — connection test')
    print('=' * 60)

    client = MCPClient()
    status = client.status()

    import socket
    try:
        with socket.create_connection(('localhost', 8000), timeout=2):
            win_up = True
    except OSError:
        win_up = False

    print(f"\nFilesystem MCP ({status['fs_url']}): "
          f"{'✓ connected' if status['filesystem_server'] else '✗ not running'}")
    print(f"Windows MCP   (http://localhost:8000): "
          f"{'✓ connected' if win_up else '✗ not running'}")

    if status['filesystem_server']:
        print('\n--- Listing C:\\CAIOS ---')
        result = client.list_directory('C:/CAIOS')
        if result['ok']:
            # Show first 20 lines
            lines = result['content'].split('\n')
            for line in lines[:20]:
                print(' ', line)
            if len(lines) > 20:
                print(f'  ... and {len(lines)-20} more entries')
        else:
            print(result['content'])

        print('\n--- Reading C:\\CAIOS\\readme.txt ---')
        result = client.read_file('C:/CAIOS/readme.txt')
        if result['ok']:
            print(result['content'][:500])
        else:
            print(result['content'])

    if status['windows_mcp']:
        print('\n--- PowerShell: Get-Date ---')
        result = client.powershell('Get-Date')
        print(result['content'])

    print('\n' + '=' * 60)
    print('  To start missing servers:')
    if not status['filesystem_server']:
        print('  npx @modelcontextprotocol/server-filesystem C:\\CAIOS')
    if not status['windows_mcp']:
        print('  uvx windows-mcp serve --transport streamable-http --host localhost --port 8000')
    print('=' * 60)
