#V12012026
# =============================================================================
# CAIOS PROJECT ANDREW: Tool rounds for system and agents
# CPOL-gated bounded multi-round tool use for CAIOS (read -> edit -> report in one request)
# Copyright (c) 2025 Jonathan Schack. License: GPL-3.0 -See LICENSE for details- Contact: X @el_xaber or cai-os.com
#
# The old flow ran the model's tool tags once and then asked for a final answer with the tool syntax hidden, so the
# model could never act on what it had just read. Here the model is asked again WITH the tool syntax, runs the new tags,
# and so on, for at most max_rounds dispatch rounds. Every call still goes through ToolDispatcher -> OSController, so
#
# Used from orchestrator.py:   from tool_rounds import run_tool_rounds
#
# =============================================================================

import json
import re
from typing import Callable, Dict, List

_BLOCK = re.compile(r'\[TOOL:(?:write_block|edit_block)[^\]]*\].*?(?:\[/TOOL\]|\Z)', re.DOTALL | re.IGNORECASE)
_TAG = re.compile(r'\[TOOL:\w+[^\]]*\]', re.IGNORECASE)

ANTI_FABRICATION = (
    "Report only what the tool results above actually say. If a result says failed, denied, blocked, not found or "
    "error, state that plainly. Never describe file contents, sizes, dates or paths that are not in the results."
)


def strip_tool_syntax(text: str) -> str:
    """Final answers must not contain executable-looking tags (or the code bodies of block tags)."""
    return _TAG.sub('', _BLOCK.sub('', text or '')).replace('[/TOOL]', '').strip()


def _signature(result: Dict) -> str:
    """What a round did, ignoring bodies' whitespace; used to stop a model that repeats itself."""
    calls = [(r['tool'], sorted((k, str(v).strip()) for k, v in r['attrs'].items()))
             for r in result.get('tool_results', [])]
    return json.dumps(calls, sort_keys=True)


def _results_text(transcript: List[str], max_chars: int) -> str:
    """Newest rounds win when the transcript is too long."""
    kept, total = [], 0
    for chunk in reversed(transcript):
        if total + len(chunk) > max_chars and kept:
            kept.append("[earlier tool results omitted]")
            break
        kept.append(chunk)
        total += len(chunk)
    return "\n\n".join(reversed(kept))


def _followup_prompt(user_input: str, transcript: List[str], final_only: bool, max_chars: int) -> str:
    if final_only:
        instruction = ("No more tool calls are available. Write your final answer to the user now: say what was "
                       "done and what failed. If a result contains a launch_command, artifact_id or next steps "
                       "meant for the user, repeat them verbatim. Do not use tool tags.")
    else:
        instruction = ("If more tool calls are needed to finish the request (for example, edit a file after reading "
                       "it), emit them now using the tag syntax, one step at a time, with nothing after a block. "
                       "If the request is complete, write the final answer to the user with NO tool tags.")
    return (f"[TOOL RESULTS — internal context; summarize or cite only what is relevant, do not reproduce verbatim]\n"
            f"{_results_text(transcript, max_chars)}\n"
            f"[END TOOL RESULTS]\n\n"
            f"{ANTI_FABRICATION}\n{instruction}\n\n"
            f"The user's original request:\n{user_input}")


def run_tool_rounds(first_response: str,
                    user_input: str,
                    dispatcher,
                    query_fn: Callable[[str, str], str],
                    tool_addendum: str,
                    max_rounds: int = 3,
                    max_chars: int = 12000,
                    final_after: tuple = ('apply_edits',)) -> Dict:
    """
    first_response: the model's first reply (may contain tool tags).
    query_fn(prompt, addendum) -> str: asks the model; addendum is the tool syntax text ('' = tools hidden).
    final_after: tools that hand control back to the user (apply_edits ends with a launch command the USER must act
    on), so the round after them is forced to be a final answer.
    Returns {'final', 'tools_called', 'rounds', 'raw', 'stopped'}; stopped is one of
    'done', 'max_rounds', 'repeat', 'handoff', 'query_failed'.
    """
    response, rounds = first_response, 0
    transcript: List[str] = []
    tools_called: List[str] = []
    seen = set()
    stopped = 'done'

    while True:
        result = dispatcher.process(response)
        if not result['has_tool_calls']:
            final = response                  # no tags: this reply is the answer
            break
        rounds += 1
        sig = _signature(result)
        repeated = sig in seen
        seen.add(sig)
        tools_called += result['tools_called']
        transcript.append(f"[round {rounds}]\n{result['output']}")

        handoff = any(t in final_after for t in result['tools_called'])
        final_only = rounds >= max_rounds or repeated or handoff
        if repeated:
            stopped = 'repeat'
        elif handoff:
            stopped = 'handoff'          # the user has to act next (e.g. relaunch a server)
        elif rounds >= max_rounds:
            stopped = 'max_rounds'
        try:
            response = query_fn(_followup_prompt(user_input, transcript, final_only, max_chars),
                                '' if final_only else tool_addendum)
        except Exception as e:
            print(f"[TOOL_ROUNDS] follow-up failed: {e} — returning raw tool results")
            response, stopped, final_only = _results_text(transcript, max_chars), 'query_failed', True
        if final_only:
            final = response
            break

    return {'final': strip_tool_syntax(final), 'tools_called': tools_called, 'rounds': rounds,
            'raw': "\n\n".join(transcript), 'stopped': stopped}
