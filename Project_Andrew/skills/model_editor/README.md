# model_editor (optional CAIOS add-on)

Lets the driver model in CAIOS (for example Qwen 27B in Ollama) help you find and test single-neuron
steering fixes for a smaller **target** model (for example Qwen3.5-4B), exported as llama.cpp control vectors.

The driver proposes and reads results. **You** apply each edit by relaunching the steered server.
Nothing in this add-on starts, stops or restarts a server.

Built on [metrovoc/neuron-steering](https://github.com/metrovoc/neuron-steering) (probing and export) and
llama.cpp (control vectors).

## What you need

- CAIOS (Project Andrew) with the `tool_dispatcher.py` that includes the model-editor hooks is located in this directory (skills/model_editor).
    Rename the tool_dispatcher.py in /CAIOS to something else and copy the tool_dispatcher.py from here to that directory.
- A checkout of neuron-steering with `uv` (the folder is `neuron-steering`; the Python package is `neuron_steering`).
- The target model: HF weights (downloaded on first use) and a matching GGUF for llama-server.
- Ollama with a driver model, and llama.cpp's `llama-server`.

## Install

1. Copy this folder to `skills/model_editor/` inside your CAIOS folder (should already be there).
2. Set these environment variables (Windows `set`, or put them in your launch script):

| Variable | Meaning | Default |
|---|---|---|
| `CAIOS_NEURON_STEERING_DIR` | your neuron-steering checkout, e.g. `C:\neuron-steering` | required |
| `CAIOS_EDIT_BASE_GGUF` | target GGUF, used to print the launch command | required |
| `CAIOS_PROBE_URL` | the neuron-steering GUI server | `http://127.0.0.1:8787` |
| `CAIOS_EDIT_HF_MODEL` | HF id of the target | `Qwen/Qwen3.5-4B` |
| `CAIOS_EDIT_BASE_PORT` / `CAIOS_EDIT_STEERED_PORT` | target servers | `8081` / `8082` |
| `CAIOS_EDIT_N_LAYERS` | layers of the target | `32` |
| `CAIOS_EDIT_N_NEURONS` | MLP width (optional range check) | unchecked |
| `CAIOS_EDIT_RESID_NORMS` | cached norms file | `working/model_edits/resid_norms.json` |
| `CAIOS_EXPORT_BACKEND` / `CAIOS_EXPORT_CMD` / `CAIOS_EXPORT_HINT` | other export tools (advanced) | `neuron_steering` |

3. **One time:** record the residual norms so exports skip a slow model load:

```
cd C:\neuron-steering
uv run python C:\CAIOS\skills\model_editor\record_norms.py
```

Run the target on ports 8081/8082, not 8080, so CAIOS does not mistake it for its own backend.

## Start-up order (each session)

1. **Ollama** with the driver model.
2. **neuron-steering GUI server** (used by the probe tools):
   `cd C:\neuron-steering` then `uv run python app/server.py`
3. **Base target server** (unsteered):
   `llama-server.exe -m "<target.gguf>" --port 8081 --ctx-size 8192 -ngl 99 --chat-template chatml`
4. **CAIOS bridge**: `cd C:\CAIOS`, set `CAIOS_BACKEND=ollama`, run `python caios_bridge.py`, open http://localhost:5000
   and pick the Ollama driver model.

Memory is tight with a 27B driver, a bf16 target and the GUI server all loaded. The GUI server and
`record_norms.py` each load their own copy of the target; stop what you are not using.

## A session

1. Tell Andrew what is wrong, for example:
   *"Load the model_editor skill. The target model on port 8081 says seventeen has 3 e's when asked for just the
   number. Help me find a steering fix."*
2. Andrew probes (`probe_model`), explains candidates, and proposes a small edit.
3. When it runs `apply_edits`, **a confirmation prompt appears in the bridge terminal** (auto-denies after 30 s).
   The baseline is captured from port 8081, the control vector is exported, and Andrew gives you a
   `launch_command`.
4. Stop the 8081 server if you need the memory, run the launch command (steered target on 8082), and tell
   Andrew "steered server is up".
5. Andrew runs `check_steered`, reads the before/after answers, and either keeps the fix or proposes another.
   Stop after a few attempts; some failures have no clean single-neuron fix.

Test the plumbing without the driver: `python skills\model_editor\try_apply.py apply` and then `... check`.

## Tools

| Tool | Purpose |
|---|---|
| `probe_model mode="contrast"` | neurons more or less active on failure prompts than on controls |
| `probe_model mode="logit_lens"` | tokens a neuron promotes or suppresses |
| `probe_model mode="search"` | neurons whose lens contains a word |
| `probe_model mode="concept"` | neurons whose output means a phrase (runs the CLI) |
| `probe_model mode="hub"` | what drives a neuron and what it feeds |
| `apply_edits` | validate, baseline, export `.cvec.gguf`, return launch command |
| `check_steered` | run the same prompts on the steered server and score the change |

## Safety limits

Layers 1 to 31 only (llama.cpp cannot steer layer 0), at most 4 edits per artifact, |dose| at most 2
(a dose of 1 is as large as the typical residual at that layer), at least one failing target prompt and one control,
no regex written by the model, base files never modified, every probe and check logged under `working/model_edits/`.

## Limits worth knowing

- Probes read the prompt's own tokens, not the model's generated answer, so they can miss neurons that act while
  the answer is being written.
- `apply_edits` refuses targets that already pass on the unsteered model. Ask for "only the number" so the answer is
  short and the automatic check is reliable.
- The pass/fail check is a heuristic. Read the raw answers it returns.
- A counting or spelling error is often a tokenization problem; there may be no clean single-neuron fix.
- VRAM: the 27B plus a bf16 4B plus a second 4B copy is a lot. Suggest stopping the 8081 server once the baseline is captured (it’s stored in the manifest), or running the 4B quantized if memory is tight. The export itself also loads the HF model briefly.

## Updating CAIOS

`update.bat` / `update.sh` overwrite `tool_dispatcher.py` from GitHub. Remove it from the manifest in
`update_helper.py` (and `update.bat`) if you keep the version with the editor hooks.

## TIP:

Because the tool_dispatcher is checked from update.bat.sh and the update_helper.py and may get overwritten, I left a tool_dispatcher.bak in the skills/model_editor directory which is a copy. If the updater switches the tool_dispatcher back to the default, check the repo directory for the new version of the tool_dispatcher for model editing manually at: https://github.com/ELXaber/chaos-persona/tree/main/Project_Andrew/skills/model_editor