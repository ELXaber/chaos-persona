#V12152026
# =============================================================================
# CAIOS PROJECT ANDREW: Web Bridge
# Flask server that connects caios_chat_ui.html to the existing orchestrator/caios_chat.py stack.
# See SETUP.MD for quickstart
# Open http://localhost:5000 in your browser.
# The CLI caios_chat.py continues to work alongside this
# they share the same orchestrator, shared_memory, and conversation_log.jsonl.
# Copyright (c) 2025 Jonathan Schack. License: GPL-3.0 -See LICENSE for details- Contact: X @el_xaber or cai-os.com
# =============================================================================

import os
import sys
import json
import time
import hashlib
import tempfile
import pathlib
import subprocess
import platform
import atexit
import socket
import threading
import queue
from datetime import datetime, timezone
from typing import Dict, Optional, Any

import faulthandler
faulthandler.enable()

# =============================================================================
# Console log output mirroring to timestamped log file
# =============================================================================

class _Tee:
    """Mirror stdout/stderr to a timestamped log file."""
    def __init__(self, stream, path):
        self._s, self._bol = stream, True
        self._f = open(path, 'a', encoding='utf-8', buffering=1)

    def write(self, data):
        self._s.write(data)
        try:
            for chunk in data.splitlines(True):
                if self._bol:
                    self._f.write(datetime.now().strftime('%H:%M:%S.%f')[:-3] + ' ')
                self._f.write(chunk)
                self._bol = chunk.endswith('\n')
        except Exception:
            pass
        return len(data)

    def flush(self):
        self._s.flush()
        try:
            self._f.flush()
        except Exception:
            pass

    def __getattr__(self, name):
        return getattr(self._s, name)


if __name__ == '__main__':    # only when run directly, not when imported
    os.makedirs('logs', exist_ok=True)
    _logpath = os.path.join('logs', f"console_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
    sys.stdout = _Tee(sys.stdout, _logpath)
    sys.stderr = _Tee(sys.stderr, _logpath)

# Flask optional use
from flask import (
    Flask, request, jsonify, send_file
)

# MCP client; graceful if caios_mcp_client.py not present
try:
    from caios_mcp_client import mcp_tool, mcp_status, get_client as get_mcp_client
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False
    def mcp_status() -> dict:
        return {'filesystem_server': False, 'windows_mcp': False}

    def mcp_tool(tool_name: str, arguments: dict) -> dict:
        return {'ok': False, 'content': '[MCP] caios_mcp_client.py not found'}

app = Flask(__name__, static_folder='.', static_url_path='')

# =============================================================================
# OCR client for image attachments
# =============================================================================

try:
    import cv2
    from winocr import recognize_cv2_sync
    WINOCR_AVAILABLE = False  # Disabled: causes native access violation crashes
                              # under Flask's threaded request handling (WinRT/COM
                              # apartment threading issue). Use pytesseract instead.
                              # Left in for optional use - disable pytesseract if you want to try winocr.
except ImportError:
    WINOCR_AVAILABLE = False
    print('[BRIDGE] winocr not found — image OCR disabled (Windows-only feature)')

try:
    import pytesseract
    from PIL import Image
    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False

# =============================================================================
# Bootstrap; same logic as caios_chat.py load_shared_memory()
# =============================================================================

def _bootstrap_shared_memory() -> Dict[str, Any]:
    memory = {}

    if os.path.exists('system_identity.json'):
        try:
            with open('system_identity.json', 'r', encoding='utf-8') as f:
                memory['system_identity'] = json.load(f)
        except Exception:
            pass

    if os.path.exists('api_clients.json'):
        try:
            from master_init import load_api_clients
            memory['api_clients'] = load_api_clients(memory)
        except Exception:
            memory['api_clients'] = {}
    else:
        memory['api_clients'] = {}

    try:
        import llm_config
        backend = llm_config.detect_backend()

        if backend == 'ollama':
            memory['api_clients']['ollama_local'] = 'ollama'
        elif backend == 'llamacpp':
            memory['api_clients']['llama_local'] = 'llamacpp'

        memory['node_id'] = llm_config.SYSTEM_ID
        memory['active_backend'] = backend  # orchestrator routing decisions
    except Exception:
        pass

    return memory


try:
    import orchestrator as orch
    shared_memory = orch.shared_memory
    ORCH_AVAILABLE = True
    print('[BRIDGE] Orchestrator loaded')
except ImportError as e:
    shared_memory = _bootstrap_shared_memory()
    ORCH_AVAILABLE = False
    print(f'[BRIDGE] Orchestrator not available ({e}), using bootstrap memory')

# Active session state; keyed by session token
_sessions: Dict[str, Dict] = {}

UPLOAD_DIR = pathlib.Path(tempfile.gettempdir()) / 'caios_uploads'
UPLOAD_DIR.mkdir(exist_ok=True)

# =============================================================================
# Introduction: Can be triggered with /intro or "what can you do?"
# in the UI. Static, server-computed summary.
# =============================================================================

def _build_intro(identity: Dict, kb: Dict, mcp: Dict) -> str:
    """
    Static, server-computed first-use summary. No LLM call, no MCP
    content — only booleans/counts get interpolated, so there's nothing
    here for untrusted data to inject into.
    """
    name = identity.get('system_id', 'Andrew')
    lines = [
        f"Hi, I'm {name}. Here's a quick rundown of what I can do:",
        "",
        "• Hold a conversation and reason through contradictions without "
        "guessing (\"/show_reasoning\" shows why).",
        "• Read and write files, run scripts, and browse the web when "
        "asked — anything irreversible outside /working gets flagged for "
        "your approval first.",
        f"• Remember facts you tell me to override outdated info "
        f"(\"...#UPDATE\") — {kb.get('active_axioms', 0)} active right now.",
        f"• Search the web and build a persistent knowledge base "
        f"({kb.get('total_discoveries', 0)} discoveries so far).",
    ]
    if mcp.get('windows_mcp') or mcp.get('filesystem_server'):
        lines.append("• Control the system directly via MCP "
                      "(filesystem and/or Windows automation connected).")
    lines += [
        "",
        "Type / to see commands, or ask \"what can you do?\" any time "
        "you want this again.",
    ]
    return "\n".join(lines)

# =============================================================================
# Service Startup: Ollama, MCP filesystem server, windows-mcp
# =============================================================================

_spawned_procs = []

def _port_in_use(host: str, port: int, timeout: float = 1.0) -> bool:
    """
    Raw TCP connect check — works even for SSE/streaming servers that don't
    respond correctly to JSON-RPC probes (e.g. windows-mcp already running).
    Returns True if something is listening on that port, regardless of protocol.
    """
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False

def _wait_until_ready(check_fn, timeout=20, interval=0.5) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if check_fn():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def _start_service(name: str, cmd: str, check_fn, timeout: int = 20) -> None:
    try:
        if check_fn():
            print(f'[BRIDGE] {name} already running')
            return
    except Exception:
        pass  # treat a check failure as "not running yet" and try to start it

    print(f'[BRIDGE] Starting {name}...')
    proc = subprocess.Popen(
        cmd, shell=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    _spawned_procs.append(proc)

    if _wait_until_ready(check_fn, timeout=timeout):
        print(f'[BRIDGE] {name} ready')
    else:
        print(f'[BRIDGE] WARNING: {name} did not become ready within {timeout}s '
              f'— continuing anyway, related features will degrade gracefully')

def start_services() -> None:
    """Bring up Ollama + MCP servers if they aren't already reachable."""
    try:
        import shutil, llm_config
        if os.environ.get('CAIOS_BACKEND', '').lower() == 'llamacpp' or llm_config.check_llamacpp_available():
            print('[BRIDGE] llama.cpp backend selected — skipping Ollama auto-start')
        elif shutil.which('ollama'):
            _start_service('Ollama', 'ollama serve', llm_config.check_ollama_available)
        else:
            print('[BRIDGE] Ollama not installed — skipping auto-start')
    except ImportError:
        print('[BRIDGE] llm_config not found — skipping Ollama auto-start')

    if MCP_AVAILABLE:
        client = get_mcp_client()
        if platform.system() == 'Windows':
            if _port_in_use('localhost', 8000):
                print('[BRIDGE] windows-mcp already running on port 8000')
            else:
                _start_service(
                    'windows-mcp',
                    'uvx windows-mcp serve --transport streamable-http --host localhost --port 8000',
                    lambda: _port_in_use('localhost', 8000),
                    timeout=30
                )
        client.reset_availability_cache()
    else:
        print('[BRIDGE] caios_mcp_client.py not found — MCP servers not auto-started')


def _bridge_confirm(action_type: str, target: str, timeout: int = 30) -> bool:
    """
    Web bridge confirmation via server terminal, with a timeout so a missed
    or forgotten prompt can't hang the whole process indefinitely. input()
    itself can't be cancelled cross-platform, so we run it in a daemon
    thread and just stop waiting on it after `timeout` seconds; the
    orphaned thread dies silently with the process either way.
    """
    result_q: queue.Queue = queue.Queue(maxsize=1)

    def _wait_for_input():
        try:
            print(f"\n[BRIDGE] ⚠️  CONFIRMATION REQUIRED (auto-deny in {timeout}s)")
            print(f"[BRIDGE] Action: {action_type}")
            print(f"[BRIDGE] Target: {target[:200]}")
            response = input("[BRIDGE] Approve? (yes/no): ").strip().lower()
            result_q.put(response in ('yes', 'y'))
        except EOFError:
            result_q.put(False)
        except Exception:
            result_q.put(False)

    t = threading.Thread(target=_wait_for_input, daemon=True)
    t.start()

    try:
        approved = result_q.get(timeout=timeout)
        print(f"[BRIDGE] Confirmation received: {'APPROVED' if approved else 'DENIED'}")
        return approved
    except queue.Empty:
        print(f"[BRIDGE] No response within {timeout}s — auto-denying "
              f"({action_type}: {target[:80]})")
        return False

if ORCH_AVAILABLE and shared_memory.get('os_controller'):
    shared_memory['os_controller'].confirm_callback = _bridge_confirm


@atexit.register
def _cleanup_services() -> None:
    for p in _spawned_procs:
        try:
            p.terminate()
        except Exception:
            pass
    if _spawned_procs:
        print('[BRIDGE] Spawned services terminated')

# =============================================================================
# Helpers
# =============================================================================

def _make_token(user_id: str) -> str:
    raw = f"{user_id}:{time.time()}:{os.urandom(8).hex()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _get_users() -> Dict[str, Dict]:
    """Load users.json — same file orchestrator uses."""
    try:
        with open('users.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
        return {u['id']: u for u in data.get('users', [])}
    except FileNotFoundError:
        return {}


def _list_ollama_models():
    try:
        import  ollama
        models = ollama.list().get('models', [])
        return [m['model'] for m in models]
    except Exception:
        return []


def _list_api_providers():
    clients = shared_memory.get('api_clients', {})
    providers = []
    for k in clients:
        if k in ('ollama_local', 'llama_local'):
            continue
        providers.append(k.upper())
    return providers


def _current_system_id() -> str:
    """Read system_id from system_identity.json. Falls back to 'unconfigured'."""
    try:
        if os.path.exists("system_identity.json"):
            with open("system_identity.json", "r", encoding="utf-8") as f:
                identity = json.load(f)
            return identity.get("system_id", "unconfigured")
        return "unconfigured"
    except Exception:
        return "unconfigured"


def _kb_stats() -> Dict:
    log = pathlib.Path('knowledge_base') / 'discoveries.jsonl'
    total = 0
    if log.exists():
        with open(log, 'r', encoding='utf-8') as f:
            total = sum(1 for line in f if line.strip())
    axioms = 0
    try:
        from axiom_manager import create_axiom_manager
        axioms = len(create_axiom_manager().list_active_axioms())
    except Exception:
        pass
    return {'total_discoveries': total, 'active_axioms': axioms}


def _load_history(n: int = 30, user_id: Optional[str] = None):
    log = pathlib.Path('knowledge_base') / 'conversation_log.jsonl'
    if not log.exists():
        return []
    entries = []
    try:
        with open(log, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    entry = json.loads(line.strip())
                    if user_id and entry.get('user_id') != user_id:
                        continue
                    entries.append(entry)
                except Exception:
                    continue
    except Exception:
        return []
    return entries[-n:]


def _log_exchange(user_input: str, response: str,
                  cpol_status: str, domain: str, user_id: str):
    # Import at call time to avoid circular import at module load
    try:
        from llm_config import detect_backend
        backend = detect_backend()
        if backend == 'ollama':
            model = shared_memory.get('preferred_model') or 'unknown'
        elif backend == 'llamacpp':
            from llm_config import get_llamacpp_model_name
            model = get_llamacpp_model_name() or 'unknown'
        else:
            model = 'unknown'
    except Exception:
        backend, model = 'unknown', 'unknown'
    entry = {
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + 'Z',
        'user': user_input,
        'andrew': response,
        'cpol_status': cpol_status,
        'domain': domain,
        'user_id': user_id,
        'system_id': _current_system_id(),
        'backend': backend,
        'model': model,
    }
    log = pathlib.Path('knowledge_base') / 'conversation_log.jsonl'
    log.parent.mkdir(exist_ok=True)
    with open(log, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry) + '\n')


def _ocr_image(path: str) -> str:
    """Extract text from an image. Tries Windows' native OCR (winocr) first,
    falls back to Tesseract (pytesseract) if available. Returns '' if
    neither backend is installed or no text is found."""
    if WINOCR_AVAILABLE:
        try:
            img = cv2.imread(path)
            if img is not None:
                result = recognize_cv2_sync(img)
                if isinstance(result, dict):
                    text = (result.get('text') or '').strip()
                else:
                    text = (str(result) or '').strip()
                if text:
                    return text
        except Exception as e:
            print(f'[OCR] winocr failed: {e}')

    if PYTESSERACT_AVAILABLE:
        try:
            text = pytesseract.image_to_string(Image.open(path)).strip()
            if text:
                return text
        except Exception as e:
            print(f'[OCR] pytesseract failed: {e}')

    return ''

# =============================================================================
# Routes: startup / static
# =============================================================================

@app.route('/')
def index():
    """Serve the UI HTML file."""
    return send_file('caios_chat_ui.html')


@app.route('/favicon.ico')
def favicon():
    """Suppress favicon 404 noise."""
    return '', 204

# =============================================================================
# Route: GET /api/boot
# Returns everything the UI needs on first load:
# identity, available models, users list (names only, no hashes), KB stats, whether auth is required.
# =============================================================================

@app.route('/api/boot')
def api_boot():
    # system_identity may be a SystemIdentity object (when orchestrator is loaded)
    # or a plain dict (bootstrap path). Normalise to a dict in both cases.
    _raw_identity = shared_memory.get('system_identity', {})
    if hasattr(_raw_identity, 'identity_data'):
        identity = _raw_identity.identity_data
    else:
        identity = _raw_identity if isinstance(_raw_identity, dict) else {}
    ollama_models = _list_ollama_models()
    api_providers = _list_api_providers()

    # Build flat model list matching caios_chat.py select_client() logic
    models = []
    if ollama_models:
        for m in ollama_models:
            models.append({'id': f'ollama:{m}', 'label': m, 'provider': 'ollama'})
    # llama.cpp serves exactly one model (whatever -m loaded); list it only if the server is up
    try:
        import llm_config
        if llm_config.check_llamacpp_available():
            lc_name = llm_config.get_llamacpp_model_name()
            lc_label = os.path.basename(lc_name.replace('\\', '/'))
            models.append({'id': f'llamacpp:{lc_name}', 'label': lc_label,
                           'provider': 'llamacpp'})
    except Exception:
        pass
    for p in api_providers:
        models.append({'id': f'api:{p.lower()}', 'label': p, 'provider': 'api'})

    users = _get_users()
    # Only send user IDs to the browser; never password hashes
    user_list = [{'id': uid, 'type': info.get('type', 'user')}
                 for uid, info in users.items()]

    requires_auth = len(users) > 0

    kb = _kb_stats()
    mcp = mcp_status()
    return jsonify({
        'system_id': identity.get('system_id', 'Andrew'),
        'primary_user': identity.get('primary_user', ''),
        'auth_method': identity.get('auth_method', 'TEXT_USERNAME'),
        'requires_auth': requires_auth,
        'models': models,
        'users': user_list,
        'kb': kb,
        'cpol': shared_memory.get('last_cpol_result', {}).get('status', 'idle'),
        'orchestrator': ORCH_AVAILABLE,
        'mcp': mcp,
        'intro': _build_intro(identity, kb, mcp),
    })

# =============================================================================
# Route — POST /api/auth
# Body: { "username": "...", "password": "..." }
# Mirrors orchestrator._auth_text() logic.
# Returns: { "token": "...", "user_id": "...", "display": "..." }
# =============================================================================

@app.route('/api/auth', methods=['POST'])
def api_auth():
    body = request.get_json(silent=True) or {}
    username = body.get('username', '').strip()
    password = body.get('password', '')

    users = _get_users()

    if not users:
        # No user registry; allow guest
        token = _make_token('guest')
        _sessions[token] = {'user_id': 'guest', 'conversation': []}
        shared_memory['active_user'] = 'guest'
        return jsonify({'token': token, 'user_id': 'guest', 'display': 'Guest'})

    if username not in users:
        return jsonify({'error': 'User not found'}), 401

    user = users[username]
    if 'password_hash' in user:
        submitted_hash = hashlib.sha256(password.encode()).hexdigest()
        if submitted_hash != user['password_hash']:
            return jsonify({'error': 'Incorrect password'}), 401

    token = _make_token(username)
    _sessions[token] = {
        'user_id': username,
        'conversation': [],
        'provider': None,
        'ollama_model': None,
    }
    shared_memory['active_user'] = username

    # Load user profile, increment session count, save
    try:
        if shared_memory.get('user_profile_kb'):
            upkb = shared_memory['user_profile_kb']
            profile = upkb['load'](username)
            profile['session_count'] = profile.get('session_count', 0) + 1
            upkb['save'](username, profile)
            shared_memory['personality_weights'] = profile.get('personality', {})

            # Per-user distress and CPOL continuity
            # Per-user isolation (chatbot/web UI only). For HRI/robotics deployments where
            # CAIOS runs as one embodied system serving multiple people, distress_density
            # and last_cpol_result are meant to stay global/shared; do not namespace
            # these per-user in that context.
            shared_memory['distress_density'] = profile.get(
                'emotional_baseline', {}
            ).get('distress_density', 0.0)
            shared_memory['last_cpol_result'] = profile.get('last_cpol_state') or {}
    except Exception:
        pass

    return jsonify({'token': token, 'user_id': username,
                    'display': username})

# =============================================================================
# Route: POST /api/select_model
# Body: { "token": "...", "model_id": "ollama:qwen3.6:27b" } <- example
# =============================================================================

@app.route('/api/select_model', methods=['POST'])
def api_select_model():
    body = request.get_json(silent=True) or {}
    token = body.get('token', '')
    model_id = body.get('model_id', '')

    sess = _sessions.get(token)
    if sess is None:
        return jsonify({'error': 'Invalid session'}), 401

    if model_id.startswith('ollama:'):
        sess['provider'] = 'ollama_local'
        sess['ollama_model'] = model_id[len('ollama:'):]
        os.environ['CAIOS_BACKEND'] = 'ollama'
    elif model_id.startswith('llamacpp:'):
        sess['provider'] = 'llama_local'
        sess['ollama_model'] = None   # llm_config asks the server for its real model name
        os.environ['CAIOS_BACKEND'] = 'llamacpp'
    else:
        provider = model_id.split(':')[1] if ':' in model_id else model_id
        sess['provider'] = provider
        sess['ollama_model'] = None

    return jsonify({'ok': True, 'model_id': model_id})

# =============================================================================
# Route: POST /api/thinking
# Enables thinking mode
# =============================================================================

@app.route('/api/set_thinking', methods=['POST'])
def api_set_thinking():
    body = request.get_json(silent=True) or {}
    token = body.get('token', '')
    mode = body.get('mode', 'auto')  # 'auto' | 'on' | 'off'
    sess = _sessions.get(token)
    if sess is None:
        return jsonify({'error': 'Invalid session'}), 401
    if mode == 'on':
        sess['enable_thinking'] = True
    elif mode == 'off':
        sess['enable_thinking'] = False
    else:
        sess['enable_thinking'] = None  # auto is density-based decision
    return jsonify({'ok': True, 'enable_thinking': sess['enable_thinking']})

# =============================================================================
# Route: POST /api/upload
# Saves attached file, returns a reference path.
# =============================================================================

@app.route('/api/upload', methods=['POST'])
def api_upload():
    token = request.form.get('token', '')
    if token not in _sessions:
        return jsonify({'error': 'Invalid session'}), 401

    f = request.files.get('file')
    if not f or f.filename == '':
        return jsonify({'error': 'No file'}), 400

    # f.filename can be None; pass string to pathlib.Path
    safe_name = pathlib.Path(f.filename or '').name
    dest = UPLOAD_DIR / safe_name
    f.save(str(dest))

    return jsonify({'filename': safe_name, 'path': str(dest)})

# =============================================================================
# Route: POST /api/chat  (non-streaming version)
# Body: { "token": "...", "message": "...", "attachment_path": null }
# =============================================================================

@app.route('/api/chat', methods=['POST'])
def api_chat():
    body = request.get_json(silent=True) or {}
    token = body.get('token', '')
    user_input = body.get('message', '').strip()
    attachment_path = body.get('attachment_path')

    sess = _sessions.get(token)
    if sess is None:
        return jsonify({'error': 'Invalid session'}), 401
    if not user_input:
        return jsonify({'error': 'Empty message'}), 400

    enable_thinking = sess.get('enable_thinking')

    user_id = sess['user_id']
    provider = sess.get('provider', 'ollama_local')
    from llm_config import detect_backend as _detect
    if _detect() == 'llamacpp' and provider == 'ollama_local':
        provider = 'llama_local'
    ollama_model = sess.get('ollama_model')
    shared_memory['preferred_model'] = ollama_model

    # Prepend attachment context if present
    full_input = user_input
    image_b64 = None  # populated below only if the vision-passthrough block is uncommented
    if attachment_path and pathlib.Path(attachment_path).exists():
        path_obj = pathlib.Path(attachment_path)
        IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.jfif'}
        ext = path_obj.suffix.lower()

        if ext in IMAGE_EXTENSIONS:

            # --- OPTIONAL: NATIVE VISION PASSTHROUGH ---
            # Uncomment if your active Ollama model has vision support
            # (e.g. `ollama pull qwen3.8` — tagged 'vision' on
            # ollama.com/library). This sends the raw image to the model
            # alongside the OCR text below, instead of relying on OCR
            # text alone. Only takes effect on the "direct Ollama"
            # fallback path further down (the ollama.chat() call) - not
            # yet threaded through orchestrator.py's CPOL/abstraction
            # pipeline, which builds its prompt as a flat string with no
            # image parameter today.
            #
            # ────────────────────────────────────────────────────────────────────
            import base64
            with open(path_obj, 'rb') as _img_f:
                image_b64 = base64.b64encode(_img_f.read()).decode('utf-8')
            # ────────────────────────────────────────────────────────────────────

            extracted = _ocr_image(str(path_obj))
            if extracted:
                full_input = (
                    f"[ATTACHED IMAGE — OCR TEXT EXTRACTED FROM {path_obj.name}]\n"
                    f"{extracted[:4000]}\n"
                    f"[END OF OCR TEXT — note: this is text extraction only, not a "
                    f"visual description of the image]\n\n"
                    f"{user_input}"
                )
            else:
                reason = ("no readable text was found in it"
                           if (WINOCR_AVAILABLE or PYTESSERACT_AVAILABLE)
                           else "CAIOS does not currently have OCR enabled on this system")
                full_input = (
                    f"[ATTACHMENT NOTICE: {path_obj.name} is an image file, and {reason}. "
                    f"Describe the image in text, or attach a text-based file instead.]\n\n"
                    f"{user_input}"
                )
        elif ext == '.pdf':
            from pdf_extract import extract_pdf_text
            pdf_result = extract_pdf_text(str(path_obj))
            if pdf_result['status'] == 'success' and pdf_result['text']:
                note = ''
                if pdf_result['pages_ocr'] > 0:
                    note = f" ({pdf_result['pages_ocr']} page(s) required OCR)"
                if pdf_result['truncated']:
                    note += " [content truncated]"
                full_input = (
                    f"[ATTACHED PDF: {path_obj.name} — {pdf_result['pages_processed']}/{pdf_result['pages_total']} pages{note}]\n"
                    f"{pdf_result['text']}\n"
                    f"[END OF PDF]\n\n"
                    f"{user_input}"
                )
            else:
                reason = pdf_result.get('error', 'no extractable text found')
                full_input = (
                    f"[ATTACHMENT NOTICE: {path_obj.name} is a PDF, and {reason}.]\n\n"
                    f"{user_input}"
                )
        else:
            try:
                content = path_obj.read_text(encoding='utf-8', errors='strict')
                truncated = content[:8000]
                full_input = (
                    f"[ATTACHED FILE: {path_obj.name}]\n"
                    f"{truncated}\n"
                    f"[END OF FILE]\n\n"
                    f"{user_input}"
                )
            except UnicodeDecodeError:
                full_input = (
                    f"[ATTACHMENT NOTICE: {path_obj.name} could not be read as text "
                    f"(binary or unsupported encoding). Attachment skipped.]\n\n"
                    f"{user_input}"
                )

    # --- Route through orchestrator if available ---
    cpol_status = 'unknown'
    domain = 'general'
    response_text = ''

    if ORCH_AVAILABLE:
        try:
            result = orch.system_step(
                user_input=full_input,
                prompt_complexity='medium',
                api_clients=shared_memory.get('api_clients'),
                user_id=user_id,
                enable_thinking=enable_thinking,
                images=[image_b64] if image_b64 else None,
            )
            if isinstance(result, dict):
                response_text = result.get('llm_response') or result.get('output', '')
                cpol_status = result.get('status', 'unknown')
                domain = result.get('domain', 'general')
            else:
                response_text = str(result)
        except Exception as e:
            import traceback
            traceback.print_exc()
            response_text = f'[ORCHESTRATOR ERROR] {e}'

    # --- Fallback: direct Ollama ---
    if not response_text:
        try:
            import ollama
            from caios_chat import get_personalized_prompt, load_recent_history
            sys_prompt = get_personalized_prompt()
            history = load_recent_history(n=6)
            conv = [{'role': 'system', 'content': sys_prompt}] + history
            user_msg = {'role': 'user', 'content': full_input}

            # --- OPTIONAL: NATIVE VISION PASSTHROUGH (see attachment block above) ---
            # ────────────────────────────────────────────────────────────────────
            if image_b64:
                user_msg['images'] = [image_b64]
            # ────────────────────────────────────────────────────────────────────

            conv.append(user_msg)
            from llm_config import get_cpol_ollama_params
            params = get_cpol_ollama_params(preferred_model=ollama_model or '')
            resp = ollama.chat(model=params['model'], messages=conv,
                               options=params['options'],
                               think=enable_thinking if enable_thinking is not None
                                     else False)
            response_text = resp.get('message', {}).get('content', '').strip()
            cpol_status = 'RESOLVED'
        except Exception as e:
            response_text = f'[ERROR] {e}'

    if not response_text:
        response_text = '[Andrew] No response generated. Please try again.'

    # Log to conversation_log.jsonl
    _log_exchange(user_input, response_text, cpol_status, domain, user_id)

    # KB stats for status bar update
    kb = _kb_stats()

    # Read llm_metrics for TPS display
    from llm_config import llm_metrics

    return jsonify({
        'response': response_text,
        'cpol_status': cpol_status,
        'domain': domain,
        'kb': kb,
        'completion_tokens': llm_metrics.get('last_completion_tokens', 0),
        'backend': llm_metrics.get('last_backend', 'none'),
    })

# =============================================================================
# Route: GET /api/history?token=...&n=30
# =============================================================================

@app.route('/api/history')
def api_history():
    token = request.args.get('token', '')
    n = int(request.args.get('n', 30))
    if token not in _sessions:
        return jsonify({'error': 'Invalid session'}), 401

    entries = _load_history(n, user_id=_sessions[token].get('user_id'))
    return jsonify({'entries': entries})

# =============================================================================
# Route: GET /api/status?token=...
# =============================================================================

@app.route('/api/status')
def api_status():
    token = request.args.get('token', '')
    sess = _sessions.get(token, {})
    return jsonify({
        'kb': _kb_stats(),
        'cpol': shared_memory.get('last_cpol_result', {}).get('status', 'idle'),
        'model': sess.get('ollama_model', 'none'),
        'provider': sess.get('provider', 'none'),
        'user': sess.get('user_id', 'guest'),
        'thinking': sess.get('enable_thinking'),
    })

# =============================================================================
# Route: POST /api/mcp
# Lets the UI (and Andrew via tool tags) call MCP tools directly.
# Body: { "token": "...", "tool": "read_file", "args": { "path": "C:/CAIOS/readme.txt" } }
# =============================================================================

@app.route('/api/mcp', methods=['POST'])
def api_mcp():
    body = request.get_json(silent=True) or {}
    token = body.get('token', '')
    if token not in _sessions:
        return jsonify({'error': 'Invalid session'}), 401

    if not MCP_AVAILABLE:
        return jsonify({'ok': False,
                        'content': 'caios_mcp_client.py not found in CAIOS directory'})

    tool = body.get('tool', '')
    args = body.get('args', {})

    if not tool:
        # Return server status if no tool specified
        return jsonify({'status': mcp_status()})

    # KB cleanup commands; routed here so system can call them via tool tags
    if tool == 'kb_sweep':
        try:
            import kb_cleanup
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                kb_cleanup.cmd_sweep(fix=args.get('fix', False))
            return jsonify({'ok': True, 'content': buf.getvalue()})
        except Exception as e:
            return jsonify({'ok': False, 'content': f'kb_sweep error: {e}'})

    if tool == 'kb_purge':
        target = args.get('id') or args.get('pattern', '')
        by_pattern = 'pattern' in args
        if not target:
            return jsonify({'ok': False, 'content': 'kb_purge requires id or pattern'})
        try:
            import kb_cleanup
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                # Auto-confirm in API context (user confirmed via UI)
                import unittest.mock
                with unittest.mock.patch('builtins.input', return_value='yes'):
                    kb_cleanup.cmd_purge(target, by_pattern=by_pattern)
            return jsonify({'ok': True, 'content': buf.getvalue()})
        except Exception as e:
            return jsonify({'ok': False, 'content': f'kb_purge error: {e}'})

    if tool == 'kb_validate':
        try:
            import kb_cleanup
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                kb_cleanup.cmd_validate()
            return jsonify({'ok': True, 'content': buf.getvalue()})
        except Exception as e:
            return jsonify({'ok': False, 'content': f'kb_validate error: {e}'})

    result = mcp_tool(tool, args)

    # Log to audit trail
    shared_memory.setdefault('audit_trail', []).append({
        'ts': time.time(),
        'event': 'MCP_TOOL_CALL',
        'tool': tool,
        'args': args,
        'ok': result.get('ok'),
        'user': _sessions[token].get('user_id'),
    })

    return jsonify(result)

# =============================================================================
# Entry point
# =============================================================================

if __name__ == '__main__':
    print('=' * 60)
    print('  CAIOS Web Bridge')
    print('  Open http://localhost:5000 in your browser')
    print('  Ctrl+C to stop')
    print('=' * 60)
    start_services()
    app.run(host='0.0.0.0', port=5000, debug=False)
