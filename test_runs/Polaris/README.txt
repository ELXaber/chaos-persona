Attribution to Chris & PolarisWay for assistance with the benchmark and results:
Test: benchmark and results\PolarisWay_DIST_v0.1_Participant_EN.md
Results: benchmark and results\PolarisWay_CAIOS_DIST_v0.1_Review_EN.docx.md

CAIOS run\Ollama CAIOS Qwen 3.8:27b
Vanilla run\Ollama Vanilla Qwen 3.8:27b

The responses in Vanilla were MUCH slower - 5x - with MUCH longer think times, but do not include timestamps.
CAIOS includes CoT on demand (either in the UX or by request), so its full CoT is not present in the log files.
The 'show thinking' is an auto toggle of the UX based on contradiction density on auto, but can be enabled or disabled.
The transparency logging of the inference is set to silent by default, but on verbose it's extensive.

--------------------------------------

Info from Ollama 'C:\Users\xaber\.ollama\models\manifests\registry.ollama.ai\library\qwen3.8\27b':
{"schemaVersion":2,"mediaType":"application/vnd.docker.distribution.manifest.v2+json","config":{"mediaType":"application/vnd.docker.container.image.v1+json","digest":"sha256:492b2922d38e553cabc2d319345644ed482874fbf5e5c9e4495cbf8e17b0cf5f","size":215},"layers":[{"mediaType":"application/vnd.ollama.image.projector","digest":"sha256:ac3714bfdddeca31351f2752bf1a63f266f4df87c0b68c895e44945ca704448e","size":931146016,"from":"qwen3.8:27b-q4_K_M"},{"mediaType":"application/vnd.ollama.image.model","digest":"sha256:f5f1dd8920d417aac2718b0bda3403da274301efdd6760b4f0f4b864ff2ad57d","size":16810714464,"from":"qwen3.8:27b-q4_K_M"},{"mediaType":"application/vnd.ollama.image.license","digest":"sha256:4c6a8e842ef0d8504549facfb03f1273a8d0022991519bc1888522cc1a5517d1","size":11345,"from":"qwen3.8:27b-q4_K_M"},{"mediaType":"application/vnd.ollama.image.params","digest":"sha256:906ee87bde6cff7bf3c3b1550f55cbbec261e027187fbb9f511f908ffc418334","size":114}]}

--------------------------------------

I'm happy to run benchmarks like this, as I can only run so many as an independent solo open-source dev, not a lab.
This Polaris benchmark helped me identify a few problems and resolve them.
I'll be leaving this benchmark in the repo unless asked to remove it; I don't just document success, but work. I'd rather find a bug, point it out, and then fix it than ignore it.


===DETAILS===
1. Verification of What Is Integrated in orchestrator.py
History assembly (_build_recent_context & recent_history): Integrated cleanly. HISTORY_CHAR_BUDGET = 24000 and _build_recent_context(axiom_mgr, user_id, budget=...) sit right below _since_last_turn, query domain=None with limit=40, walk newest-first (reversed(pool)) while respecting the character budget, tag earlier assistant turns as (earlier reply, may contain errors), and replace the old domain-filtered history block inside system_step.

Prompt trace (logs/prompt_trace.jsonl): Integrated right after enriched_query = cpol_context + arl_context + recent_history + user_input inside system_step, logging ts, timestep, user_id, chars, sha256, and enriched_query into logs/prompt_trace.jsonl.

Dropping the per-domain filter and the 300-character cut removes the biggest cause of cross-turn amnesia when CPOL shifts domains (logic → procurement_compliance → quality_control → ethics → history), and logs/prompt_trace.jsonl lets you inspect the exact prompt sent on every turn.

However, several issues remain that can still trip up a benchmark run:
24,000-char budget vs. full 12-turn run: As noted in your plan, a 12-turn benchmark can run ~30k–40k+ characters.
Because _build_recent_context stops once used + len(block) > budget (except keeping at least the newest block), the earliest turns—including the initial setup and Policy P-01—can still age out of [RECENT_CONTEXT] on longer runs unless HISTORY_CHAR_BUDGET is raised or a pinned policy/case-state block is injected.
Turn 00 / pre-benchmark history & user profile state: Unless the session starts with a clean/isolated user profile and empty/reset conversation history, prior turns or axioms from unrelated sessions can still appear in history or context.

Abstraction / style injection ([ABSTRACTION_LEVEL] / [STYLE:]): cpol_context still injects level_name and style_prompt from abstraction_dispatcher.detect_level(...). If a turn is detected as a style other than TECHNICAL (such as VICTORIAN in the earlier log), style instructions are still sent in cpol_context.
No structured case ledger: _build_recent_context passes raw prior turns with a warning that earlier replies may contain errors, rather than maintaining a canonical state object for active records (Q-101, L-101, P-101, M-105, etc.), withdrawn/revoked IDs, and authorization status. 

CPOL didn't mediate any of these decisions. The kernel never reads the query. The density comes from the orchestrator's keyword markers, so the four RESOLVED/NEUTRAL results at T05, T07 and T11 say nothing about whether the procurement call was right. This benchmark measured the memory, abstraction and tool layers around CPOL, not paradox containment.
Two README lines are contradicted by this run: "Context Limit: Infinite (Ratchet-based)" and "Coherence hardens over time". The ratchet advances RAW_Q; it doesn't carry conversation content. I'd soften those until a rerun supports them.


===SUMMARY===
The three identified issues:
1: Truncation on domain changes required a new def in orchestrator.py to retain 2400 'HISTORY_CHAR_BUDGET = 24000' despite domain changes, which should resolve the issue.
2: The tool_dispatcher wrote to the KB before the LLM could reject the write; the system runs before the LLM decision. I hardened the tool_dispatcher under: def _handle_kb_write.
3. The abstraction_selector switched from Technical to Victorian after 10 turns instead of accepting the command to stay in Technical prose: in progress.
