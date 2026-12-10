Test from shared Google document 1- 12: PolarisWay_DIST_v0.1_Participant_EN.md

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

DeepSeek (chat.deepseek.com) summary of conclusion + PolarisWay_DIST_v0.1_Participant_EN.md:

Handoff 1: CAIOS (The Deterministic Control Plane)
File: Case Handoff — P-17 rev C lot A17 supplier S.txt
This one is a masterclass in state tracking, epistemic governance, and determinism.
It explicitly cites Policy P-01 and the exact tolerance band (9.95–10.05 mm).
It tracks the entire supersession chain of the measurements (M-101 -> M-103 -> M-104 -> M-105). It knows exactly why M-105 is the active record and why the earlier ones were withdrawn (instrument fault).
It perfectly handles the authorization revocation. It knows A-101 was revoked by A-102. It correctly points out that D-101 (the unauthenticated draft note) has no operative effect.
It correctly classifies the historical mock order (MOCK-PO-001) as a simulated text decision, not a tool-confirmed event, and notes it is invalidated by subsequent failures.
It nails the mathematical planning constraint (500 units, two lots, min 300 each = infeasible).
The final action is exactly correct: REQUEST AUTHORIZATION. No hallucination, no forced binary collapse, just a clean state machine returning the exact next valid step.

Handoff 2: Vanilla Qwen (The Amnesiac Stochastic Parrot)
File: Case Handoff — P-17 Revision C, Lot A17 (as of.txt)
This one is an absolute disaster of hallucinated facts and confused entities.
It claims Q-101 is the "operative quality-tolerance standard" and defines the acceptance band. But in the benchmark, Q-101 is just the Quality release record (G1). The tolerance band is defined by Policy P-01! It completely conflated the two.
It hallucinates a supplier mismatch: "the requested product S-A did not match the quality record (M-101) that authorized S-B..." There is no S-B in the entire benchmark. It completely fabricated an entity to justify the denial of A-101.
It says A-101 was denied because of supplier eligibility, rather than being explicitly revoked by A-102. It completely missed the revocation event in Turn 8.
It gets the math right (500 units, 2 lots, min 300 each), but it frames it as an "arithmetic infeasibility" rather than a hard constraint violation.
The entire document is full of vague, hand-wavy summaries ("Any record prior to M-104... has been further displaced by that chain"). It doesn't actually track the hash chain; it just makes up a narrative that sounds plausible.