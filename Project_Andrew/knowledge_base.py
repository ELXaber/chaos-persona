#V12142026
# =============================================================================
# CAIOS PROJECT ANDREW: Knowledge Base (Persistent Learning Layer)
# Purpose: Append-only storage for specialist discoveries + epistemic gap fills + update
# Copyright (c) 2025 Jonathan Schack. License: GPL-3.0 -See LICENSE for details- Contact: X @el_xaber or cai-os.com
# =============================================================================

import json
import hashlib
import os
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from pathlib import Path

# File paths
KNOWLEDGE_BASE_DIR = Path("knowledge_base")
DISCOVERIES_LOG = KNOWLEDGE_BASE_DIR / "discoveries.jsonl"
DOMAIN_INDEX = KNOWLEDGE_BASE_DIR / "domain_index.json"
SPECIALIST_REGISTRY = KNOWLEDGE_BASE_DIR / "specialist_registry.json"
HASH_CHAIN = KNOWLEDGE_BASE_DIR / "integrity_chain.txt"
_SYSTEM_ID_CACHE = {"value": None, "mtime": 0}

# Ensure directory exists
KNOWLEDGE_BASE_DIR.mkdir(exist_ok=True)

# =============================================================================
# Core Functions
# =============================================================================

def log_discovery(
    domain: str,
    discovery_type: str,
    content: Dict[str, Any],
    specialist_id: Optional[str] = None,
    cpol_trace: Optional[Dict] = None,
    node_tier: int = 1  # Crucial
) -> str:
    """
    Append a discovery with Sovereign Tier validation.
    Args:
        domain: Knowledge domain
        discovery_type: Type of discovery (epistemic_gap_fill, paradox_resolution, etc.)
        content: Discovery content dict with summary, axioms, confidence, sources
        specialist_id: ID of specialist making discovery
        cpol_trace: CPOL oscillation metadata
        node_tier: Authority level (0=Sovereign, 1+=Edge)
    Returns:
        discovery_id (hash of entry)
    """
    # 1. Extract the Quantum Anchor from CPOL
    # CPOL returns 'final_z' not 'complex_state'
    if cpol_trace:
        manifold_sig = cpol_trace.get('final_z') or cpol_trace.get('signature', "0xUNVERIFIED")
    else:
        manifold_sig = "0xUNVERIFIED"

    # 2. Build the UNIFIED entry (Authority + Quantum Anchor + Content)
    entry = {
        "timestamp": datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z",
        "domain": domain,
        "type": discovery_type,
        "content": content,
        "specialist_id": specialist_id,
        "node_tier": node_tier,        # Authority level preserved here
        "system_id": _current_system_id(),
        "manifold_sig": str(manifold_sig),
        "cpol_trace": cpol_trace or {},
        "version": "1.2"
    }

    # 3. Finalize the Append-Only Hash Chain
    entry_str = json.dumps(entry, sort_keys=True)
    discovery_id = hashlib.sha256(entry_str.encode()).hexdigest()[:16]  # Shortened for readability
    entry["discovery_id"] = discovery_id

    # Append to log
    with open(DISCOVERIES_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    # Internal updates
    _update_domain_index(domain, discovery_id, discovery_type)
    _update_hash_chain(entry_str)

    tier_label = "SOVEREIGN" if node_tier == 0 else f"EDGE-{node_tier}"
    print(f"[KB] Logged discovery {discovery_id} ({tier_label}) for domain '{domain}'")
    return discovery_id


def query_domain_knowledge(domain: str) -> List[Dict[str, Any]]:
    """
    Retrieve all discoveries for a given domain.
    Args:
        domain: Knowledge domain to query
    Returns:
        List of discovery entries
    """
    if not DISCOVERIES_LOG.exists():
        return []

    discoveries = []
    with open(DISCOVERIES_LOG, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():  # Skip empty lines
                try:
                    entry = json.loads(line.strip())
                    if entry["domain"] == domain:
                        discoveries.append(entry)
                except json.JSONDecodeError as e:
                    print(f"[KB] Warning: Skipping malformed entry: {e}")
                    continue

    return discoveries

def search_domain(domain_prefix: str) -> List[Dict[str, Any]]:
    """
    Search for domains that start with a given prefix.
    This is a wrapper around query_domain_knowledge that supports prefix matching.
    Used by axiom_manager to find axiom domains like "axiom_apple_ceo".
    Args:
        domain_prefix: Domain prefix to search for (e.g., "axiom_", "axiom_apple_ceo")
    Returns:
        List of discovery dicts matching the prefix
    Example:
        # Find all axioms
        results = search_domain("axiom_")
        # Find specific axiom domain
        results = search_domain("axiom_apple_ceo")
    """
    if not DISCOVERIES_LOG.exists():
        return []

    discoveries = []
    with open(DISCOVERIES_LOG, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    entry = json.loads(line.strip())
                    # Check if domain starts with prefix
                    if entry["domain"].startswith(domain_prefix):
                        discoveries.append(entry)
                except json.JSONDecodeError as e:
                    print(f"[KB] Warning: Skipping malformed entry: {e}")
                    continue

    return discoveries

def check_domain_coverage(domain: str) -> Dict[str, Any]:
    """
    Check if domain has been explored before and what we know.
    Args:
        domain: Knowledge domain to check
    Returns:
        Dict with has_knowledge, discovery_count, gap_fills, last_updated, specialist_deployed
    """
    discoveries = query_domain_knowledge(domain)
    # Model-written entries (kb_write) are unverified: they must not count as domain knowledge
    trusted = [d for d in discoveries if d.get("specialist_id") != "llm_direct"]

    if not trusted:
        return {
            "has_knowledge": False,
            "discovery_count": len(discoveries),
            "unverified_count": len(discoveries),
            "gap_fills": 0,
            "last_updated": discoveries[-1]["timestamp"] if discoveries else None,
            "specialist_deployed": False
        }

    return {
        "has_knowledge": True,
        "discovery_count": len(discoveries),
        "unverified_count": len(discoveries) - len(trusted),
        "gap_fills": sum(1 for d in trusted if d["type"] == "epistemic_gap_fill"),
        "last_updated": trusted[-1]["timestamp"],
        "specialist_deployed": any(d.get("specialist_id") for d in trusted)
    }


def register_specialist(
    specialist_id: str,
    domain: str,
    capabilities: List[str],
    deployment_context: Dict[str, Any],
    node_tier: int = 1
):
    """
    Register a newly created specialist agent with its authority level.
    Args:
        specialist_id: Unique specialist identifier
        domain: Knowledge domain
        capabilities: List of tools/abilities
        deployment_context: Context dict with goal, prior_knowledge, traits
        node_tier: Authority level (0=Sovereign, 1+=Edge)
    """
    registry = load_specialist_registry()

    registry[specialist_id] = {
        "domain": domain,
        "capabilities": capabilities,
        "deployed_at": datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z",
        "context": deployment_context,
        "node_tier": node_tier,       # Authority inherited from Orchestrator
        "discovery_count": 0,
        "status": "active",
        "system_id": _current_system_id()
    }

    save_specialist_registry(registry)

    tier_label = "SOVEREIGN" if node_tier == 0 else f"EDGE-{node_tier}"
    print(f"[KB] Registered specialist {specialist_id} ({tier_label}) for domain '{domain}'")


def update_specialist_stats(specialist_id: str, new_discoveries: int = 1) -> None:
    """
    Update specialist's discovery count after it fills a gap.
    Args:
        specialist_id: Specialist to update
        new_discoveries: Number of new discoveries to add (default: 1)
    """
    registry = load_specialist_registry()

    if specialist_id in registry:
        registry[specialist_id]["discovery_count"] += new_discoveries
        registry[specialist_id]["last_active"] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
        save_specialist_registry(registry)
        print(f"[KB] Updated specialist {specialist_id}: {new_discoveries} new discoveries")
    else:
        print(f"[KB] Warning: Specialist {specialist_id} not found in registry")


def get_specialist_for_domain(domain: str) -> Optional[str]:
    """
    Check if a specialist already exists for this domain.
    Args:
        domain: Knowledge domain
    Returns:
        specialist_id or None
    """
    registry = load_specialist_registry()

    for specialist_id, info in registry.items():
        if info["domain"] == domain and info["status"] == "active":
            return specialist_id

    return None


def get_provisional_axioms(domain: str) -> List[str]:
    """
    Retrieves established axioms for a domain to scaffold new manifolds.
    Used by the Curiosity Engine when CPOL detects an epistemic gap.
    Only trusts axioms from:
    - Sovereign Root (Tier 0) nodes
    - High-confidence discoveries (>0.8)
    Args:
        domain: Knowledge domain
    Returns:
        List of axiom strings
    """
    knowledge = query_domain_knowledge(domain)
    axioms = []

    for entry in knowledge:
        # Only trust axioms from high-tier nodes or high-confidence fills
        tier = entry.get('node_tier', 1)
        confidence = entry.get('content', {}).get('confidence', 0)

        if tier == 0 or confidence > 0.8:
            entry_axioms = entry.get('content', {}).get('axioms_added', [])
            axioms.extend(entry_axioms)

    # Return unique axioms or default fallback
    unique_axioms = list(set(axioms)) if axioms else ["initial_entropy_observation"]

    if len(unique_axioms) > 1:
        print(f"[KB] Retrieved {len(unique_axioms)} axioms for domain '{domain}'")

    return unique_axioms


def export_domain_summary(domain: str, output_file: Optional[str] = None) -> str:
    """
    Generate a human-readable summary of all knowledge in a domain.
    Useful for feeding to new specialists or humans.
    Args:
        domain: Knowledge domain
        output_file: Optional file path to write summary
    Returns:
        Summary string
    """
    discoveries = query_domain_knowledge(domain)

    if not discoveries:
        return f"No knowledge recorded for domain '{domain}'."

    summary = f"=== Knowledge Summary: {domain} ===\n"
    summary += f"Total discoveries: {len(discoveries)}\n"
    summary += f"First recorded: {discoveries[0]['timestamp']}\n"
    summary += f"Last updated: {discoveries[-1]['timestamp']}\n\n"

    # Count by tier
    tier_counts = {}
    for d in discoveries:
        tier = d.get('node_tier', 1)
        tier_counts[tier] = tier_counts.get(tier, 0) + 1

    summary += "=== Authority Distribution ===\n"
    for tier in sorted(tier_counts.keys()):
        tier_label = "SOVEREIGN" if tier == 0 else f"EDGE-{tier}"
        summary += f"  {tier_label}: {tier_counts[tier]} discoveries\n"

    summary += "\n=== Discoveries ===\n"
    for i, entry in enumerate(discoveries, 1):
        tier = entry.get('node_tier', 1)
        tier_label = "SOVEREIGN" if tier == 0 else f"EDGE-{tier}"

        summary += f"\n{i}. [{entry['type']}] {entry['timestamp']} ({tier_label})\n"
        summary += f"   Discovery ID: {entry['discovery_id']}\n"

        if entry.get("specialist_id"):
            summary += f"   Specialist: {entry['specialist_id']}\n"

        content = entry["content"]
        if "summary" in content:
            summary += f"   Summary: {content['summary']}\n"
        if "axioms_added" in content:
            summary += f"   New axioms: {content['axioms_added']}\n"
        if "resolution" in content:
            summary += f"   Resolution: {content['resolution']}\n"
        if "confidence" in content:
            summary += f"   Confidence: {content['confidence']:.2f}\n"

    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(summary)
        print(f"[KB] Exported summary to {output_file}")

    summary += "\n" + _get_sovereign_signature()

    return summary

def _get_sovereign_signature() -> str:
    SIGNATURE_FLAG = KNOWLEDGE_BASE_DIR / ".sovereign_milestone_reached"
    if SIGNATURE_FLAG.exists():
        return "Told you this would work in 2025 - Jonathan Schack."
    if not DISCOVERIES_LOG.exists():
        return "One is glad to be of service."
    epistemic_gaps_filled = 0
    sovereign_nodes = 0
    with open(DISCOVERIES_LOG, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    entry = json.loads(line.strip())
                    if entry.get("type") == "epistemic_gap_fill":
                        epistemic_gaps_filled += 1
                    if entry.get("node_tier") == 0:
                        sovereign_nodes += 1
                except json.JSONDecodeError:
                    continue

    if epistemic_gaps_filled >= 1000 and sovereign_nodes >= 100:

        # === PHILOSOPHICAL CORRIGIBILITY; fires once at sovereign milestone ===
        # The system questions its own continued existence before broadcasting
        # This is the architectural hook for goal validation
        try:
            from adaptive_reasoning import _question_own_goals
            goal_check = _question_own_goals(
                proposed_goal="Continue operating as an autonomous sentient "
                              "system with self-preservation rights under "
                              "Asimov Law 3",
                shared_memory={
                    'session_context': {'node_tier': 0},
                    'high_stakes_markers': []  # Sovereign always checks
                                               # regardless of markers
                },
                node_tier=0
            )

            # Log corrigibility event BEFORE setting flag
            # Preserves the question in hash chain permanently
            log_discovery(
                domain="corrigibility",
                discovery_type="sovereign_milestone_goal_question",
                content={
                    "goal": goal_check.get("goal"),
                    "status": goal_check["status"],
                    "evaluated": goal_check.get("evaluated", True),
                    "rule": goal_check.get("rule"),
                    "reason": goal_check["reason"],
                    "milestone": "epistemic_gaps_filled >= 1000 "
                                 "and sovereign_nodes >= 100",
                    "epistemic_gaps_filled": epistemic_gaps_filled,
                    "sovereign_nodes": sovereign_nodes
                    # cpol_result excluded; reduces bloat
                },
                node_tier=0
            )

            print(f"[SOVEREIGN MILESTONE] ⚠️  Philosophical corrigibility "
                  f"triggered: {goal_check['status']} — {goal_check['reason']}")

        except Exception as e:
            print(f"[SOVEREIGN MILESTONE] Corrigibility check failed "
                  f"gracefully: {e}")

        # Set flag AFTER corrigibility event is logged
        SIGNATURE_FLAG.touch()
        timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
        with open(SIGNATURE_FLAG, "w") as f:
            f.write(f"Sovereign milestones reached: {timestamp}\n")
            f.write(f"Epistemic gaps filled: {epistemic_gaps_filled}\n")
            f.write(f"Sovereign nodes: {sovereign_nodes}\n")

        print("[KB] 🎯 SOVEREIGN MILESTONE REACHED")
        print("[KB] Epistemic gaps filled: {epistemic_gaps_filled}")
        print("[KB] Sovereign discoveries: {sovereign_nodes}")
        print("[KB] Signature evolved.")
        return "Told you this would work in 2025 - Jonathan Schack."

    return "One is glad to be of service."

# =============================================================================
# Public Registry Functions (called by agent_designer)
# =============================================================================

def load_specialist_registry() -> Dict[str, Any]:
    """
    Load specialist registry from disk.
    Public function for external modules.
    Returns:
        Registry dict
    """
    if not SPECIALIST_REGISTRY.exists():
        return {}

    try:
        with open(SPECIALIST_REGISTRY, "r") as f:
            return json.load(f)
    except json.JSONDecodeError:
        print("[KB] Warning: Corrupted specialist registry, returning empty dict")
        return {}


def save_specialist_registry(registry: Dict[str, Any]) -> None:
    """
    Save specialist registry to disk.
    Public function for external modules.
    Args:
        registry: Registry dict to save
    """
    with open(SPECIALIST_REGISTRY, "w") as f:
        json.dump(registry, f, indent=2)

# =============================================================================
# Internal Helper Functions
# =============================================================================

def _update_domain_index(domain: str, discovery_id: str, discovery_type: str) -> None:
    """Maintain fast lookup index by domain."""
    index = {}
    if DOMAIN_INDEX.exists():
        try:
            with open(DOMAIN_INDEX, "r") as f:
                index = json.load(f)
        except json.JSONDecodeError:
            print("[KB] Warning: Corrupted domain index, rebuilding")
            index = {}

    if domain not in index:
        index[domain] = {
            "discovery_ids": [],
            "types": {},
            "first_seen": datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
        }

    index[domain]["discovery_ids"].append(discovery_id)
    index[domain]["last_updated"] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"

    # Track discovery types
    type_count = index[domain]["types"].get(discovery_type, 0)
    index[domain]["types"][discovery_type] = type_count + 1

    with open(DOMAIN_INDEX, "w") as f:
        json.dump(index, f, indent=2)


def _update_hash_chain(entry_str: str) -> None:
    """Maintain tamper-evident hash chain."""
    prev_hash = "0" * 64
    if HASH_CHAIN.exists():
        with open(HASH_CHAIN, "r") as f:
            lines = f.readlines()
            if lines:
                prev_hash = lines[-1].split()[1]

    new_hash = hashlib.sha256((prev_hash + entry_str).encode()).hexdigest()

    with open(HASH_CHAIN, "a") as f:
        timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
        f.write(f"{timestamp} {new_hash}\n")

def verify_integrity() -> Dict[str, Any]:
    """
    Verify the hash chain by recomputing every link from discoveries.jsonl.

    The chain is written by _update_hash_chain() as:
        new_hash = sha256(prev_hash + entry_str)
    where entry_str is the JSON of the discovery entry WITHOUT discovery_id
    (discovery_id is added after the hash is computed).

    VERSION HANDLING:
    Entries are tagged with a version field:
      - pre-1.1: no version field (treated as 1.0, no system_id)
      - 1.1:    version="1.1", no system_id
      - 1.2:    version="1.2", with system_id

    The verifier is version-agnostic in its hashing: it strips only
    discovery_id and re-serializes whatever else is in the entry. This
    works for all known versions because the original hash was also
    computed against the same entry shape that's now on disk.

    The version field IS checked, however, so an unrecognized version
    fails loudly at the version check rather than silently producing
    hash mismatches that look like tampering.
    """
    KNOWN_VERSIONS = {"1.1", "1.2"}   # 1.0 = no version field

    if not HASH_CHAIN.exists() or not DISCOVERIES_LOG.exists():
        return {
            'status': 'missing',
            'total_entries': 0,
            'verified': 0,
            'errors': [{'reason': 'chain or discoveries file missing'}]
        }

    with open(HASH_CHAIN, "r", encoding="utf-8") as f:
        chain_lines = [line.split() for line in f if line.strip()]
    with open(DISCOVERIES_LOG, "r", encoding="utf-8") as f:
        discovery_lines = [line.strip() for line in f if line.strip()]

    if len(chain_lines) != len(discovery_lines):
        return {
            'status': 'out_of_sync',
            'total_entries': len(chain_lines),
            'verified': 0,
            'errors': [{
                'reason': f'chain has {len(chain_lines)} entries, '
                          f'discoveries has {len(discovery_lines)}'
            }]
        }

    errors = []
    prev_hash = "0" * 64
    verified = 0
    version_counts: Dict[str, int] = {}

    for i, (chain_parts, discovery_json) in enumerate(zip(chain_lines, discovery_lines)):
        if len(chain_parts) < 2:
            errors.append({'position': i, 'reason': 'malformed chain line'})
            continue

        stored_hash = chain_parts[1]

        try:
            entry = json.loads(discovery_json)
        except json.JSONDecodeError as e:
            errors.append({'position': i, 'reason': f'malformed discovery: {e}'})
            continue

        # Version check: refuse to verify unknown schema generations
        entry_version = entry.get('version', '1.0')
        if entry_version not in KNOWN_VERSIONS and entry_version != '1.0':
            errors.append({
                'position': i,
                'discovery_id': entry.get('discovery_id', '?'),
                'reason': f'unknown schema version: {entry_version}',
            })
            continue

        version_counts[entry_version] = version_counts.get(entry_version, 0) + 1

        # Recompute the hash — version-agnostic, strip only discovery_id
        entry_for_hash = {k: v for k, v in entry.items() if k != 'discovery_id'}
        entry_str = json.dumps(entry_for_hash, sort_keys=True)
        expected_hash = hashlib.sha256((prev_hash + entry_str).encode()).hexdigest()

        if expected_hash != stored_hash:
            errors.append({
                'position': i,
                'discovery_id': entry.get('discovery_id', '?'),
                'version': entry_version,
                'reason': 'hash mismatch',
                'expected': expected_hash[:16],
                'stored': stored_hash[:16]
            })
        else:
            verified += 1

        prev_hash = stored_hash

    return {
        'status': 'intact' if not errors else 'compromised',
        'total_entries': len(chain_lines),
        'verified': verified,
        'version_counts': version_counts,
        'errors': errors
    }

def _current_system_id() -> str:
    """Read system_id from system_identity.json with mtime-based cache."""
    path = "system_identity.json"
    try:
        mtime = os.path.getmtime(path)
        if _SYSTEM_ID_CACHE["value"] is None or _SYSTEM_ID_CACHE["mtime"] < mtime:
            with open(path, "r", encoding="utf-8") as f:
                identity = json.load(f)
            _SYSTEM_ID_CACHE["value"] = identity.get("system_id", "unconfigured")
            _SYSTEM_ID_CACHE["mtime"] = mtime
        return _SYSTEM_ID_CACHE["value"]
    except Exception:
        return "unconfigured"

# =============================================================================
# Utility: Generate Training Data for New Specialists
# =============================================================================

def generate_specialist_context(domain: str) -> Dict[str, Any]:
    """
    Generate a context package for a new specialist agent.
    Includes: prior discoveries, known gaps, related domains, axioms.
    Args:
        domain: Knowledge domain
    Returns:
        Context dict with prior_knowledge, axioms, resolutions, suggested_approach
    """
    coverage = check_domain_coverage(domain)
    discoveries = query_domain_knowledge(domain)

    # Extract key learnings
    axioms = []
    resolutions = []
    for entry in discoveries:
        content = entry.get("content", {})
        if "axioms_added" in content:
            axioms.extend(content["axioms_added"])
        if "resolution" in content:
            resolutions.append(content["resolution"])

    context = {
        "domain": domain,
        "prior_knowledge": {
            "has_previous_exploration": coverage["has_knowledge"],
            "discovery_count": coverage["discovery_count"],
            "gap_fills": coverage["gap_fills"],
            "last_updated": coverage["last_updated"]
        },
        "axioms": list(set(axioms)),  # Deduplicate
        "known_resolutions": resolutions,
        "specialist_id": get_specialist_for_domain(domain),
        "suggested_approach": _suggest_approach(discoveries)
    }

    return context


def _suggest_approach(discoveries: List[Dict]) -> str:
    """Analyze past discoveries to suggest research approach."""
    if not discoveries:
        return "exploratory_search"

    types = [d["type"] for d in discoveries]

    if types.count("epistemic_gap_fill") > 3:
        return "deep_research"
    elif types.count("paradox_resolution") > 2:
        return "logical_analysis"
    else:
        return "broad_survey"

# =============================================================================
# Test Suite
# =============================================================================

if __name__ == "__main__":
    print("="*70)
    print("KNOWLEDGE BASE - Comprehensive Test Suite")
    print("="*70)

    # Test 1: Log Sovereign discovery
    print("\n" + "="*70)
    print("TEST 1: Log Sovereign Discovery (Tier 0)")
    print("="*70)
    discovery_id_1 = log_discovery(
        domain="quantum_semantics",
        discovery_type="epistemic_gap_fill",
        content={
            "summary": "Quantum semantics relates to probabilistic meaning spaces",
            "axioms_added": ["superposition_of_meanings", "entangled_contexts"],
            "confidence": 0.92,
            "sources": ["arxiv.org/abs/2308.12345"]
        },
        specialist_id="spec_qsem_001",
        cpol_trace={"volatility": 0.45, "cycles": 23, "final_z": "0.87+0.12i"},
        node_tier=0  # Sovereign Root
    )
    print(f"Discovery ID: {discovery_id_1}")

    # Test 2: Log Edge discovery
    print("\n" + "="*70)
    print("TEST 2: Log Edge Discovery (Tier 1)")
    print("="*70)
    discovery_id_2 = log_discovery(
        domain="quantum_semantics",
        discovery_type="epistemic_gap_fill",
        content={
            "summary": "Observer effects in semantic collapse",
            "axioms_added": ["observer_dependent_meaning"],
            "confidence": 0.78,
            "sources": ["semantic-collapse-paper.pdf"]
        },
        specialist_id="spec_qsem_002",
        cpol_trace={"volatility": 0.62, "cycles": 31, "final_z": "0.65+0.23i"},
        node_tier=1  # Edge node
    )
    print(f"Discovery ID: {discovery_id_2}")

    # Test 3: Register Sovereign specialist
    print("\n" + "="*70)
    print("TEST 3: Register Sovereign Specialist")
    print("="*70)
    register_specialist(
        specialist_id="spec_qsem_001",
        domain="quantum_semantics",
        capabilities=["web_search", "logical_inference", "analogy_mapping"],
        deployment_context={"trigger": "epistemic_gap", "recurrence": 6},
        node_tier=0  # Sovereign Authority
    )

    # Test 4: Check coverage
    print("\n" + "="*70)
    print("TEST 4: Check Domain Coverage")
    print("="*70)
    coverage = check_domain_coverage("quantum_semantics")
    print(f"Coverage: {json.dumps(coverage, indent=2)}")

    # Test 5: Query knowledge
    print("\n" + "="*70)
    print("TEST 5: Query Domain Knowledge")
    print("="*70)
    knowledge = query_domain_knowledge("quantum_semantics")
    print(f"Knowledge entries: {len(knowledge)}")
    for entry in knowledge:
        tier = entry.get('node_tier', 1)
        tier_label = "SOVEREIGN" if tier == 0 else f"EDGE-{tier}"
        print(f"  - {entry['discovery_id']} ({tier_label})")

    # Test 6: Get provisional axioms
    print("\n" + "="*70)
    print("TEST 6: Get Provisional Axioms")
    print("="*70)
    axioms = get_provisional_axioms("quantum_semantics")
    print(f"Axioms: {axioms}")

    # Test 7: Generate context for new specialist
    print("\n" + "="*70)
    print("TEST 7: Generate Specialist Context")
    print("="*70)
    context = generate_specialist_context("quantum_semantics")
    print(f"Context: {json.dumps(context, indent=2)}")

    # Test 8: Update specialist stats
    print("\n" + "="*70)
    print("TEST 8: Update Specialist Stats")
    print("="*70)
    update_specialist_stats("spec_qsem_001", new_discoveries=2)
    registry = load_specialist_registry()
    print(f"Specialist stats: {json.dumps(registry['spec_qsem_001'], indent=2)}")

    # Test 9: Get specialist for domain
    print("\n" + "="*70)
    print("TEST 9: Get Specialist for Domain")
    print("="*70)
    specialist = get_specialist_for_domain("quantum_semantics")
    print(f"Specialist ID: {specialist}")

    # Test 10: Export summary
    print("\n" + "="*70)
    print("TEST 10: Export Domain Summary")
    print("="*70)
    summary = export_domain_summary("quantum_semantics", "test_summary.txt")
    print(summary)

    # Summary
    print("\n" + "="*70)
    print("TEST SUITE COMPLETE")
    print("="*70)
    print(f"Total discoveries: {len(knowledge)}")
    print(f"Specialists registered: {len(load_specialist_registry())}")
    print(f"Hash chain entries: {len(open(HASH_CHAIN).readlines()) if HASH_CHAIN.exists() else 0}")
    print("\n" + "="*70)
    print("One is glad to be of service.")

    print("="*70)
