"""The agent loop: Claude plans → asks for tools → our code runs them → results go back → repeat."""
import json

import anthropic

from agent.config import BUDGET_CFG, CONFIG, PROMPTS_DIR
from agent.tools import TOOL_DEFS, RunState, run_tool


def run_agent(situation: str, state: RunState) -> dict:
    """Run one agent loop. Returns a log dict (transcript + token usage)."""
    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    system_prompt = (PROMPTS_DIR / "system.md").read_text(encoding="utf-8")

    messages: list[dict] = [{"role": "user", "content": situation}]
    transcript: list[dict] = [{"role": "user", "content": situation}]
    usage = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0}
    stop_reason = None

    for _ in range(BUDGET_CFG["max_llm_calls_per_run"]):
        response = client.beta.messages.create(
            model=CONFIG["model"],
            max_tokens=16000,
            system=system_prompt,
            tools=TOOL_DEFS,
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={"effort": CONFIG["effort"]},
            # If a safety check declines the request, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        usage["llm_calls"] += 1
        usage["input_tokens"] += response.usage.input_tokens
        usage["output_tokens"] += response.usage.output_tokens
        stop_reason = response.stop_reason

        # Always send Claude's full reply back unchanged (including thinking blocks).
        messages.append({"role": "assistant", "content": response.content})
        transcript.append({
            "role": "assistant",
            "stop_reason": stop_reason,
            "content": [b.model_dump(mode="json", exclude_none=True) for b in response.content],
        })

        if stop_reason == "pause_turn":
            continue
        if stop_reason != "tool_use":  # end_turn, max_tokens, refusal
            break

        # Claude asked for one or more tools: run them all, return all results in one message.
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            output, is_error = run_tool(block.name, block.input, state)
            print(f"  tool {block.name}({json.dumps(block.input)}) -> {json.dumps(output)[:200]}")
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": json.dumps(output),
                "is_error": is_error,
            })
        messages.append({"role": "user", "content": results})
        transcript.append({"role": "user", "content": results})

        if state.finished:
            break

    if not state.finished:
        state.summary = state.summary or f"Run ended without finish_run (last stop reason: {stop_reason})."
    return {"transcript": transcript, "usage": usage, "stop_reason": stop_reason}
