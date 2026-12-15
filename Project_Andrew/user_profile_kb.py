#V12142026
# =============================================================================
# CAIOS PROJECT ANDREW: User Profile Knowledge Base
# Stores per-user personality state, emotional baselines, abstraction level, and preferences
# Copyright (c) 2025 Jonathan Schack. License: GPL-3.0 -See LICENSE for details- Contact: X @el_xaber or cai-os.com
# =============================================================================

import re
import json
import hashlib
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, Optional

USER_PROFILES_DIR = Path("knowledge_base/user_profiles")
USER_PROFILES_DIR.mkdir(parents=True, exist_ok=True)

PERSONALITY_BASELINE = {'friendly':0.5,'kind':0.5,'caring':0.5,'emotional':0.3,'funny':0.5,
    'professional':0.7,'talkative':0.5,'snarky':0.3,'witty':0.4,'flirtatious':0.2,'romantic':0.2}
DOWN_ONLY = {'flirtatious', 'romantic', 'snarky'}   # inference can lower, never raise

_TONE_COMPLAINT = re.compile(
    r"\b(too (flirty|romantic|sassy|snarky|chatty|wordy)|stop (flirting|joking)|"
    r"be (more )?(serious|professional|formal))\b", re.I)
_TRAIT_CMD = re.compile(
    r"(?:/personality\s+|\b(?:increase|decrease|set|adjust)\s+)(\w+)\s+(?:to\s+)?(\d)\b", re.I)

def _profile_path(user_id: str) -> Path:
    safe_id = hashlib.sha256(user_id.encode()).hexdigest()[:16]
    return USER_PROFILES_DIR / f"{safe_id}.json"

def load_user_profile(user_id: str) -> Dict[str, Any]:
    """Load existing profile or return defaults, backfilling any schema
    fields added since this profile was last saved to disk."""
    path = _profile_path(user_id)
    defaults = _default_profile(user_id)
    if not path.exists():
        return defaults

    with open(path, 'r') as f:
        profile = json.load(f)

    def _merge_missing(target: dict, source: dict) -> None:
        for key, value in source.items():
            if key not in target:
                target[key] = value
            elif isinstance(value, dict) and isinstance(target.get(key), dict):
                _merge_missing(target[key], value)

    _merge_missing(profile, defaults)
    return profile

def save_user_profile(user_id: str, profile: Dict[str, Any]) -> None:
    """Save profile with timestamp."""
    profile['last_updated'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
    with open(_profile_path(user_id), 'w') as f:
        json.dump(profile, f, indent=2)
    print(f"[USER_KB] Profile saved for {user_id}")

def update_complaint_state(
    user_id: str,
    complaint_count: int,
    persistent_complainer: bool = False
) -> None:
    """
    Persist complaint count across sessions so abstraction
    elevation state survives session end/timeout.
    """
    profile = load_user_profile(user_id)
    profile['complaint_count'] = complaint_count
    profile['persistent_complainer'] = persistent_complainer
    save_user_profile(user_id, profile)
    print(f"[USER_KB] Complaint state saved for {user_id}: "
          f"count={complaint_count}, persistent={persistent_complainer}")

def get_complaint_state(user_id: str) -> dict:
    """Load complaint state for session restore."""
    profile = load_user_profile(user_id)
    return {
        'complaint_count': profile.get('complaint_count', 0),
        'persistent_complainer': profile.get('persistent_complainer', False)
    }

def infer_trait_deltas(user_input: str, distress: float, current: Dict[str, float],
                       domain: Optional[str] = None) -> Dict[str, float]:
    d = {}
    m = _TONE_COMPLAINT.search(user_input)
    if m:
        w = m.group(0).lower()
        if 'flirt' in w:                 d['flirtatious'] = -0.1
        if 'romantic' in w:              d['romantic'] = -0.1
        if 'sass' in w or 'snark' in w or 'joking' in w: d['snarky'] = -0.1; d['funny'] = -0.05
        if 'chatty' in w or 'wordy' in w: d['talkative'] = -0.1
        if 'serious' in w or 'professional' in w or 'formal' in w: d['professional'] = 0.1
    if distress > 0.4:                   # back off during distress
        for t in DOWN_ONLY: d[t] = d.get(t, 0) - 0.05
    if distress > 0.6 and current.get('professional', 0.7) < 0.7:
        d['professional'] = d.get('professional', 0) + 0.1
    if domain in ('medical', 'legal', 'financial'):
        for t in DOWN_ONLY: d[t] = d.get(t, 0) - 0.02
    return d

def parse_trait_command(text: str, current: Dict[str, float]) -> Dict[str, float]:
    """'increase friendly to 6' / '/personality snarky 3' -> {trait: delta} on the 0-9 scale."""
    m = _TRAIT_CMD.search(text)
    if m and m.group(1).lower() in current:
        t = m.group(1).lower()
        return {t: int(m.group(2)) / 10 - current[t]}
    return {}

def _default_profile(user_id: str) -> Dict[str, Any]:
    """Default profile — system learns from here."""
    return {
        'user_id': user_id,
        'created': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z",
        'last_updated': None,
        'session_count': 0,

        # [Age Group & Content] - parent-managed, no PII collected
        'age_group': 'adult',        # 'child', 'teen', 'adult'
        'content_filter': False,     # Parent enables for child profiles
        'abstraction_override': None, # Forces abstraction regardless of learned pref
        'managed_by': None,          # Primary user ID if sub-user
        'sub_users': {},             # Primary user stores child profiles here

        # [Profiles] — volatility thresholds
        'volatility_profile': 'pragmatic',  # Learns over time
        'context_threshold': 0.6,

        # [Robotics Personality Layer] - numeric weights
        'personality': {
            'friendly': 0.5,
            'kind': 0.5,
            'caring': 0.5,
            'emotional': 0.3,
            'funny': 0.5,
            'professional': 0.7,
            'talkative': 0.5,
            'snarky': 0.3,
            'witty': 0.4,
            'flirtatious': 0.2,
            'romantic': 0.2
        },

        # [Emotional Drift] - baseline state
        'emotional_baseline': {
            'distress_density': 0.0,
            'hope_potential': 0.5,
            'emotional_intensity': 0.3
        },

        # [CPOL State] - last known state for continuity
        'last_cpol_state': None,

        # [Neurosymbolic Value Learning] - trust weights
        'neurosymbolic': {
            'user_input': 0.9,
            'ethics': 0.9,
            'metacognition': 0.7,
            'user_expertise': 0.5
        },

        # Abstraction preference (learned)
        'abstraction_default': 'CLEAR',
        'abstraction_history': [],
        'complaint_count': 0,
        'persistent_complainer': False,
        'abstraction_lock': None,   # self-set style preference; distinct from parent-forced abstraction_override

        # [Scratch space] - personal preferences
        'scratch': {},

        # [Conversation axioms] - compressed preferences
        'axioms': []
    }

def save_cpol_state(user_id: str, cpol_result: Dict[str, Any]) -> None:
    """Persist a trimmed CPOL snapshot so the next login can resume context."""
    profile = load_user_profile(user_id)
    profile['last_cpol_state'] = {
        'status': cpol_result.get('status'),
        'domain': cpol_result.get('domain'),
        'volatility': cpol_result.get('volatility'),
        'final_z': cpol_result.get('final_z'),
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
    }
    save_user_profile(user_id, profile)

def get_cpol_state(user_id: str) -> Optional[Dict[str, Any]]:
    return load_user_profile(user_id).get('last_cpol_state')

def is_child_profile(user_id: str) -> bool:
    """Quick check for child-appropriate safety thresholds."""
    profile = load_user_profile(user_id)
    return profile.get('age_group') in ('child', 'teen')

def get_distress_threshold(user_id: str, base_threshold: float) -> float:
    """
    Returns adjusted distress threshold based on age group.
    Children get lower threshold — safety anchor fires faster.
    """
    profile = load_user_profile(user_id)
    age_group = profile.get('age_group', 'adult')
    multipliers = {
        'child': 0.5,   # Half the normal threshold
        'teen': 0.75,   # 75% of normal threshold
        'adult': 1.0    # Normal threshold
    }
    return base_threshold * multipliers.get(age_group, 1.0)

DISTRESS_HALF_LIFE_DAYS = 21   # slow; this needs to survive a quiet week, not a quiet hour

def update_emotional_distress(user_id: str, current_signal: float) -> float:
    """
    Accumulates a slow-moving, per-user distress trend from repeated
    classifier/keyword signals across sessions. Deliberately asymmetric
    from security_distress's fast half-life: a security false positive
    should clear in an hour; a real pattern of crisis language showing
    up across sessions should NOT quietly vanish just because a few
    days passed without a new message.

    current_signal: this turn's risk confidence (0.0 if nothing detected).
    Returns the updated, persisted value.
    """
    profile = load_user_profile(user_id)
    baseline = profile.setdefault('emotional_baseline', {
        'distress_density': 0.0, 'hope_potential': 0.5, 'emotional_intensity': 0.3
    })

    now = datetime.now(timezone.utc)
    last_str = baseline.get('last_distress_update')
    if last_str:
        last = datetime.fromisoformat(last_str.replace('Z', '+00:00'))
        elapsed_days = max(0.0, (now - last).total_seconds() / 86400)
    else:
        elapsed_days = 0.0

    stored = baseline.get('distress_density', 0.0)
    decayed = stored * (0.5 ** (elapsed_days / DISTRESS_HALF_LIFE_DAYS))

    # Nudge up proportional to this turn's signal; asymmetric on purpose:
    # rises fast on a real hit, only ever falls slowly via the decay above.
    updated = min(1.0, decayed + current_signal * 0.3)

    baseline['distress_density'] = updated
    baseline['last_distress_update'] = now.strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
    profile['emotional_baseline'] = baseline
    save_user_profile(user_id, profile)
    return updated

def update_personality_weights(
    user_id: str,
    adjustments: Dict[str, float],
    reason: str = ""
) -> None:
    """Update personality weights based on interaction."""
    profile = load_user_profile(user_id)
    for trait, delta in adjustments.items():
        if trait in profile['personality']:
            old = profile['personality'][trait]
            profile['personality'][trait] = max(0.0, min(0.9, old + delta))
    save_user_profile(user_id, profile)
    print(f"[USER_KB] Personality updated for {user_id}: {reason}")

def add_user_axiom(
    user_id: str,
    axiom: str,
    domain: str = "preference",
    confidence: float = 0.8
) -> None:
    """
    Add compressed preference axiom.
    e.g., "always asks about irrigation first"
    """
    profile = load_user_profile(user_id)
    entry = {
        'axiom': axiom,
        'domain': domain,
        'confidence': confidence,
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
    }
    # Replace existing axiom in same domain if present
    profile['axioms'] = [
        a for a in profile['axioms']
        if a['domain'] != domain
    ]
    profile['axioms'].append(entry)
    save_user_profile(user_id, profile)
    print(f"[USER_KB] Axiom added for {user_id}: {axiom}")

def set_scratch(user_id: str, key: str, value: Any) -> None:
    """Store personal preference in scratch space."""
    profile = load_user_profile(user_id)
    profile['scratch'][key] = value
    save_user_profile(user_id, profile)

def get_scratch(user_id: str, key: str, default: Any = None) -> Any:
    """Retrieve personal preference from scratch space."""
    profile = load_user_profile(user_id)
    return profile['scratch'].get(key, default)

def update_abstraction_preference(
    user_id: str,
    level: str,
    was_complaint: bool = False
) -> None:
    """Track abstraction level history to learn default."""
    profile = load_user_profile(user_id)
    profile['abstraction_history'].append({
        'level': level,
        'complaint': was_complaint,
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f') + "Z"
    })
    # Keep last 20 interactions
    profile['abstraction_history'] = profile['abstraction_history'][-20:]

    # Update default based on most common non-complaint level
    non_complaints = [
        h['level'] for h in profile['abstraction_history']
        if not h['complaint']
    ]
    if non_complaints:
        profile['abstraction_default'] = max(
            set(non_complaints),
            key=non_complaints.count
        )
    save_user_profile(user_id, profile)

def get_profile_summary(user_id: str) -> str:
    profile = load_user_profile(user_id)
    p = profile['personality']
    eb = profile.get('emotional_baseline', {})
    return (
        f"User: {user_id} | "
        f"Sessions: {profile['session_count']} | "
        f"Default abstraction: {profile['abstraction_default']} | "
        f"Personality: professional={p['professional']:.1f}, "
        f"funny={p['funny']:.1f}, snarky={p['snarky']:.1f}, "
        f"flirtatious={p.get('flirtatious', 0.0):.1f}, "
        f"romantic={p.get('romantic', 0.0):.1f} | "
        f"Distress: {eb.get('distress_density', 0.0):.2f} | "
        f"Axioms: {len(profile['axioms'])}"
    )

# =============================================================================
# Context-driven personality drift
# =============================================================================

DRIFT_TRAITS    = {'funny', 'witty', 'professional', 'friendly', 'kind', 'caring', 'talkative'}
ADAPT_TRAITS    = DRIFT_TRAITS | DOWN_ONLY   # these decay to baseline; 'emotional' is explicit-only
STEP            = 0.1    # one "+1" on the 0-9 scale
EVIDENCE_NEEDED = 5.0    # reinforcing turns per step
EVIDENCE_DECAY  = 0.9    # per non-signal turn; 0.8 never lets every-other-turn jokes reach 5
DECAY           = 0.96   # per-turn pull of the trait back toward baseline
MAX_DRIFT       = 0.3    # inference never moves a trait further than this from baseline
LOCK_TURNS      = 25     # no drift on a trait after an explicit change to it
GAP_HOURS       = 6      # idle this long -> halve all drift ("next day" cooling)

_HUMOR  = re.compile(r"\b(haha+|lol|lmao|joke|jokes|funny|pun|hilarious)\b|[😂🤣😆]", re.I)
_FORMAL = re.compile(r"\b(regarding|per our|please advise|deliverable|stakeholder|"
                     r"compliance|contract|invoice|quarterly)\b", re.I)
_ATTACH = re.compile(r"\[ATTACHED [^\]]*\].*?\[END OF [^\]]*\]|\[ATTACHMENT NOTICE:[^\]]*\]", re.S)

def strip_attachments(text: str) -> str:
    """Only what the user typed; attached file/OCR/PDF content is data, not preference signal."""
    return _ATTACH.sub('', text).strip()

def _signals(text, distress, domain):
    s = {}
    if _HUMOR.search(text):                       s['funny'], s['witty'] = 1.0, 0.5
    if _FORMAL.search(text) or domain in ('legal', 'medical', 'financial'):
                                                  s['professional'] = 1.0
    if distress > 0.6:                            s['caring'], s['friendly'] = 1.0, 0.5
    if len(text.split()) > 40:                    s['talkative'] = 0.5
    return {t: v for t, v in s.items() if t in DRIFT_TRAITS}

def adapt_personality(user_id, user_input, distress=0.0, domain=None) -> dict:
    """Once per turn: evidence accumulation, decay to per-user baseline, bounds, locks."""
    profile = load_user_profile(user_id)
    p = profile['personality']
    base = profile.setdefault('personality_baseline', dict(p))
    for t, v in p.items():
        base.setdefault(t, v)
    state = profile.setdefault('trait_state', {})
    turn = profile['turn_counter'] = profile.get('turn_counter', 0) + 1
    now = time.time()
    traits = [t for t in ADAPT_TRAITS if t in p]

    last = profile.get('last_adapt_ts')
    if last and now - last > GAP_HOURS * 3600:
        for t in traits:
            p[t] = round(p[t] + (base[t] - p[t]) * 0.5, 3)
    profile['last_adapt_ts'] = now

    sig = _signals(user_input, distress, domain)
    for t in traits:
        b = base[t]
        st = state.setdefault(t, {'evidence': 0.0, 'lock_until': 0})
        if turn < st['lock_until']:
            continue
        if t in sig:
            st['evidence'] += sig[t]
            if st['evidence'] >= EVIDENCE_NEEDED:
                st['evidence'] -= EVIDENCE_NEEDED
                new = min(0.9, b + MAX_DRIFT, p[t] + STEP)
                if new > p[t]:
                    p[t] = round(new, 3)
                    print(f"[USER_KB] trait drift: {t} -> {p[t]:.2f} (baseline {b:.2f})")
        else:
            st['evidence'] *= EVIDENCE_DECAY
            p[t] = round(p[t] * DECAY + b * (1 - DECAY), 3)

    save_user_profile(user_id, profile)
    return p

def mark_explicit(user_id: str, trait: str) -> None:
    """Explicit change: the new value becomes the baseline and drift on it is locked out."""
    profile = load_user_profile(user_id)
    p = profile['personality']
    if trait in p:
        profile.setdefault('personality_baseline', dict(p))[trait] = p[trait]
        st = profile.setdefault('trait_state', {}).setdefault(trait, {'evidence': 0.0, 'lock_until': 0})
        st['evidence'] = 0.0
        st['lock_until'] = profile.get('turn_counter', 0) + LOCK_TURNS
        save_user_profile(user_id, profile)

# =============================================================================
# Factory for orchestrator
# =============================================================================

def create_user_profile_kb():
    """Factory function — matches CAIOS module pattern."""
    return {
        'load': load_user_profile,
        'save': save_user_profile,
        'update_personality': update_personality_weights,
        'add_axiom': add_user_axiom,
        'set_scratch': set_scratch,
        'get_scratch': get_scratch,
        'update_abstraction': update_abstraction_preference,
        'update_complaint': update_complaint_state,
        'get_complaint': get_complaint_state,
        'update_distress': update_emotional_distress,
        'save_cpol_state': save_cpol_state,
        'get_cpol_state': get_cpol_state,
        'summary': get_profile_summary
    }

# =============================================================================
# Test Suite
# =============================================================================

if __name__ == "__main__":
    print("="*70)
    print("USER PROFILE KB - Test Suite")
    print("="*70)

    # Test Pedro
    print("\n[TEST 1] Field Worker Pedro - Default Profile")
    pedro = load_user_profile("pedro_field")
    print(f"Default abstraction: {pedro['abstraction_default']}")
    print(f"Default snarky: {pedro['personality']['snarky']}")

    # Pedro always asks about irrigation
    add_user_axiom("pedro_field",
                   "always asks about irrigation first",
                   domain="query_pattern")

    # Pedro responds well to snarky
    update_personality_weights("pedro_field",
                               {'snarky': 0.2, 'funny': 0.2,
                                'professional': -0.2},
                               reason="responds well to humor")

    update_abstraction_preference("pedro_field", "CLARITY")
    update_abstraction_preference("pedro_field", "CLARITY")
    update_abstraction_preference("pedro_field", "CAVEMAN",
                                  was_complaint=False)

    print(get_profile_summary("pedro_field"))

    # Test Office Manager
    print("\n[TEST 2] Office Manager")
    update_personality_weights("office_manager",
                               {'professional': 0.15,
                                'funny': -0.1,
                                'snarky': -0.1},
                               reason="prefers professional tone")
    update_abstraction_preference("office_manager", "VICTORIAN")
    update_abstraction_preference("office_manager", "VICTORIAN")
    print(get_profile_summary("office_manager"))

    # Test Owner
    print("\n[TEST 3] Owner")
    update_personality_weights("owner",
                               {'professional': 0.2,
                                'talkative': 0.1},
                               reason="wants detailed technical responses")
    update_abstraction_preference("owner", "TECHNICAL")
    add_user_axiom("owner",
                   "prefers executive summary then technical detail",
                   domain="output_format")
    print(get_profile_summary("owner"))

    # Test scratch space
    print("\n[TEST 4] Scratch Space")
    set_scratch("pedro_field", "preferred_greeting", "Hey Pedro")
    set_scratch("pedro_field", "irrigation_sector_priority", "sector_7")
    print(f"Pedro greeting: {get_scratch('pedro_field', 'preferred_greeting')}")
    print(f"Pedro priority: {get_scratch('pedro_field', 'irrigation_sector_priority')}")

    print("\n" + "="*70)
    print("PROFILE DIVERGENCE DEMONSTRATION")
    print("="*70)
    print(f"Pedro: {get_profile_summary('pedro_field')}")
    print(f"Office Manager: {get_profile_summary('office_manager')}")
    print(f"Owner: {get_profile_summary('owner')}")
    print("\nPedro: 'That damn AI is funny'")
    print("Office Manager: 'What? It speaks like a Victorian butler.'")
    print("Owner: 'I always get very robust technical responses.'")
    print("Pedro: 'Damn machines.'")
    print("\n" + "="*70)
    print("One is glad to be of service.")
    print("="*70)
