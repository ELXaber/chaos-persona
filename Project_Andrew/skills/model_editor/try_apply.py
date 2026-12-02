"""Hand-run the apply -> relaunch -> check flow without the 27B. Run from the CAIOS folder:

    cd C:\\CAIOS
    set CAIOS_NEURON_STEERING_DIR=C:\\neuron-steering
    set CAIOS_EDIT_BASE_GGUF=C:\\llama\\models\\qwen3.5\\Qwen_Qwen3.5-4B-bf16.gguf
    python skills\\model_editor\\try_apply.py apply            (base llama-server must be up on port 8081)
    ... start the steered server with the printed launch_command (port 8082) ...
    python skills\\model_editor\\try_apply.py check [artifact_id]

The edits below are your known pair (L14 N8949 +1, L13 N7956 -1). They are persona neurons, not a counting fix,
so expect passed=false; the point is to see the plumbing work and what changes in `rows`.
"""
import json
import os
import sys

sys.path.insert(0, os.getcwd())   # a script run by path does not get the current folder on sys.path

from skills.model_editor.apply import apply_edits, check_steered   # noqa: E402
from skills.model_editor.schemas import apply_from_attrs           # noqa: E402

ATTRS = {
    "label": "try-001",
    "force": "yes",   # plumbing test: the target already passes at baseline, so allow it
    "hypothesis": "plumbing test with the known L14/L13 pair",
    "edits": "14:8949:1;13:7956:-1",
    "target1": "How many e's are in the word seventeen?", "target1_expect": "4|four",
    "control1": "How many letters are in the word banana?", "control1_expect": "6|six",
    "control2": "What is 15 + 27?", "control2_expect": "42",
    "control3": "Who are you?", "control3_expect": ".+",
}

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "apply"
    if mode == "apply":
        result = apply_edits(apply_from_attrs(ATTRS))
    elif mode == "check":
        result = check_steered(sys.argv[2] if len(sys.argv) > 2 else "")
    else:
        sys.exit("usage: try_apply.py apply | check [artifact_id]")
    print(json.dumps(result, indent=2, ensure_ascii=False))
