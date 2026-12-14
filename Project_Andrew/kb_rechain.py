#V12142026
# =============================================================================
# CAIOS PROJECT ANDREW: KB hash-chain rebuilder
# Recomputes integrity_chain.txt from discoveries.jsonl after a purge/quarantine
# (kb_cleanup.py rewrites discoveries.jsonl but leaves the chain untouched, so
# verify_integrity() reports 'out_of_sync').
#
# This RE-ATTESTS the current file. It cannot prove nothing was altered before
# the rebuild, so it backs up the old files and logs a 'chain_rebuild' entry.
#
# Usage:  python kb_rechain.py            dry run (report only)
#         python kb_rechain.py --apply    back up, rebuild, log, verify
# =============================================================================
import hashlib
import json
import shutil
import sys
import time

import knowledge_base as kb


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "absent"


def main() -> int:
    apply = "--apply" in sys.argv
    if not kb.DISCOVERIES_LOG.exists():
        print("No discoveries.jsonl found.")
        return 1

    entries, bad_lines, id_mismatch = [], 0, []
    with open(kb.DISCOVERIES_LOG, "r", encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                bad_lines += 1
                print(f"  [WARN] line {n}: malformed JSON, skipped")

    old_chain_lines = 0
    if kb.HASH_CHAIN.exists():
        with open(kb.HASH_CHAIN, "r", encoding="utf-8") as f:
            old_chain_lines = sum(1 for l in f if l.strip())

    # Recompute the chain exactly as knowledge_base._update_hash_chain does
    new_lines, prev = [], "0" * 64
    for i, e in enumerate(entries):
        body = {k: v for k, v in e.items() if k != "discovery_id"}
        entry_str = json.dumps(body, sort_keys=True)
        if hashlib.sha256(entry_str.encode()).hexdigest()[:16] != e.get("discovery_id"):
            id_mismatch.append(e.get("discovery_id", f"#{i}"))
        prev = hashlib.sha256((prev + entry_str).encode()).hexdigest()
        new_lines.append(f"{e.get('timestamp', '')} {prev}")

    print(f"Entries: {len(entries)} | old chain lines: {old_chain_lines} | skipped bad lines: {bad_lines}")
    if id_mismatch:
        print(f"  [WARN] {len(id_mismatch)} entries whose discovery_id no longer matches their content "
              f"(edited after writing?): {id_mismatch[:5]}")
    if not apply:
        print("Dry run. Re-run with --apply to rebuild.")
        return 0

    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = kb.KNOWLEDGE_BASE_DIR.parent / "kb_backups" / stamp   # outside knowledge_base/ so search_logs ignores it
    backup.mkdir(parents=True)
    old_chain_sha, old_disc_sha = _sha(kb.HASH_CHAIN), _sha(kb.DISCOVERIES_LOG)
    for p in (kb.DISCOVERIES_LOG, kb.HASH_CHAIN, kb.DOMAIN_INDEX):
        if p.exists():
            shutil.copy2(p, backup / p.name)
    print(f"Backed up to {backup}")

    with open(kb.HASH_CHAIN, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + ("\n" if new_lines else ""))

    # Leave an audit record of the rebuild, chained normally
    kb.log_discovery(
        domain="system_integrity",
        discovery_type="chain_rebuild",
        content={
            "summary": f"Chain rebuilt from {len(entries)} entries after KB cleanup",
            "previous_chain_lines": old_chain_lines,
            "previous_chain_sha256": old_chain_sha,
            "previous_discoveries_sha256": old_disc_sha,
            "id_mismatches": len(id_mismatch),
            "backup_dir": f"kb_backups/{stamp}",
            "confidence": 1.0,
        },
        specialist_id="kb_rechain",
        node_tier=0,
    )

    result = kb.verify_integrity()
    print(f"verify_integrity: {result['status']} ({result['verified']}/{result['total_entries']})")
    return 0 if result["status"] == "intact" else 2


if __name__ == "__main__":
    sys.exit(main())
