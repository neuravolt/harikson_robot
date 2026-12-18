"""AI providers for robot replies. The super admin picks one in the portal.

Keys come only from the server environment (/etc/harikson.env), never the
database or the portal: GEMINI_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY,
CUSTOM_LLM_API_KEY (optional, for a self-hosted OpenAI-compatible server such
as Ollama or vLLM).

stream_reply() yields text pieces as the model writes them, and
{"tool": name, "args": {...}} for each tool the model calls.
"""

import json
import os
import time
from typing import Iterator

import anthropic
import requests

import usage

PROVIDERS = ("gemini", "claude", "openai", "custom")
DEFAULT_MODELS = {
    "gemini": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
    "claude": "claude-opus-5-5",
    "openai": "gpt-4o-mini",
    "custom": "llama3.1",
}
KEY_ENV = {
    "gemini": "GEMINI_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "custom": "CUSTOM_LLM_API_KEY",
}
# Claude models that accept server-side refusal fallbacks
CLAUDE_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}
TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "12"))

HTTP = requests.Session()
_claude = None


def key_set(provider: str) -> bool:
    return bool(os.environ.get(KEY_ENV[provider]))


def _sse_json(r: requests.Response) -> Iterator[dict]:
    for line in r.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if not body or body == "[DONE]":
            continue
        try:
            yield json.loads(body)
        except json.JSONDecodeError:
            continue


def _tool_call(name, raw) -> dict:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "{}")
        except json.JSONDecodeError:
            raw = {}
    return {"tool": name, "args": raw if isinstance(raw, dict) else {}}


def _gemini(model, system, turns, max_tokens, tools, used) -> Iterator:
    contents = [{"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]} for t in turns]
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}, "maxOutputTokens": max_tokens},
    }
    if tools:
        payload["tools"] = [{"functionDeclarations": [
            {"name": t["name"], "description": t["description"], "parameters": t["parameters"]} for t in tools]}]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    with HTTP.post(url, json=payload, stream=True, timeout=(4, TIMEOUT),
                   headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")}) as r:
        r.raise_for_status()
        for chunk in _sse_json(r):
            if u := chunk.get("usageMetadata"):  # running totals
                used.update(i=u.get("promptTokenCount") or 0, o=(u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0))
            for cand in chunk.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if isinstance(part.get("text"), str):
                        yield part["text"]
                    elif part.get("functionCall"):
                        yield _tool_call(part["functionCall"].get("name", ""), part["functionCall"].get("args") or {})


def _claude_stream(model, system, turns, max_tokens, tools, used) -> Iterator:
    global _claude
    if _claude is None:
        _claude = anthropic.Anthropic(timeout=anthropic.Timeout(TIMEOUT, connect=4.0), max_retries=1)
    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=turns,
        output_config={"effort": "low"},  # spoken chat: fastest first word
    )
    if model in CLAUDE_FALLBACK_MODELS:
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    if tools:
        kwargs["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
    with _claude.beta.messages.stream(**kwargs) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()
    u = final.usage
    used.update(i=u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0), o=u.output_tokens)
    if final.stop_reason == "refusal":
        return
    for block in final.content:
        if block.type == "tool_use":
            yield _tool_call(block.name, block.input)


def _openai_compatible(base_url, key, model, system, turns, max_tokens, tools, used) -> Iterator:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    payload = {"model": model, "stream": True, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system}] + turns}
    if key and base_url.startswith("https://api.openai.com/"):  # a custom server may not know this option
        payload["stream_options"] = {"include_usage": True}
    if tools:
        payload["tools"] = [{"type": "function", "function": t} for t in tools]
    calls: dict[int, dict] = {}  # tool calls arrive in pieces, by index
    with HTTP.post(base_url.rstrip("/") + "/chat/completions", json=payload, headers=headers,
                   stream=True, timeout=(4, TIMEOUT)) as r:
        r.raise_for_status()
        for chunk in _sse_json(r):
            if u := chunk.get("usage"):
                used.update(i=u.get("prompt_tokens") or 0, o=u.get("completion_tokens") or 0)
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if isinstance(delta.get("content"), str):
                    yield delta["content"]
                for tc in delta.get("tool_calls") or []:
                    c = calls.setdefault(tc.get("index", 0), {"name": "", "args": ""})
                    fn = tc.get("function") or {}
                    c["name"] += fn.get("name") or ""
                    c["args"] += fn.get("arguments") or ""
    for c in calls.values():
        yield _tool_call(c["name"], c["args"])


def stream_reply(cfg: dict, system: str, turns: list[dict], tools: list[dict] | None = None) -> Iterator:
    """cfg: {"provider", "model", "base_url"}. turns: [{"role": "user"|"assistant", "content"}].
    tools: [{"name", "description", "parameters": JSON schema}] (same shape for every provider).
    Counts what it used, also when the reply is cut short (then estimated at 4 characters per token)."""
    used, said, failed = {}, 0, False
    try:
        for piece in _route(cfg, system, turns, tools, used):
            said += len(piece) if isinstance(piece, str) else 40
            yield piece
    except Exception:
        failed = True
        raise
    finally:
        heard = len(system) + sum(len(t["content"]) for t in turns) + len(json.dumps(tools or []))
        usage.record(cfg.get("model") or DEFAULT_MODELS.get(cfg["provider"], "?"),
                     used.get("i", 0 if failed else heard // 4), used.get("o", said // 4), failed)


def _route(cfg, system, turns, tools, used) -> Iterator:
    p, model = cfg["provider"], cfg.get("model") or DEFAULT_MODELS[cfg["provider"]]
    if p == "gemini":
        return _gemini(model, system, turns, 120, tools, used)
    if p == "claude":
        # thinking tokens count toward max_tokens; replies stay short via the prompt
        return _claude_stream(model, system, turns, 1024, tools, used)
    if p == "openai":
        return _openai_compatible("https://api.openai.com/v1", os.environ.get("OPENAI_API_KEY", ""), model, system, turns, 120, tools, used)
    if p == "custom":
        if not cfg.get("base_url"):
            raise ValueError("custom LLM needs a base URL")
        return _openai_compatible(cfg["base_url"], os.environ.get("CUSTOM_LLM_API_KEY", ""), model, system, turns, 120, tools, used)
    raise ValueError(f"unknown provider {p}")


def check_latency(cfg: dict) -> dict:
    """One short real request: time to first text and to the end, in ms."""
    t0 = time.monotonic()
    first = None
    text = ""
    try:
        for piece in stream_reply(cfg, "Reply in one short sentence.", [{"role": "user", "content": "Say hello."}]):
            if isinstance(piece, dict):
                continue
            if first is None and piece.strip():
                first = time.monotonic()
            text += piece
        return {"ok": True, "first_ms": round(((first or time.monotonic()) - t0) * 1000),
                "total_ms": round((time.monotonic() - t0) * 1000), "reply": text.strip()[:80]}
    except Exception as exc:  # report, never raise: this is a status check
        return {"ok": False, "error": str(exc)[:160], "total_ms": round((time.monotonic() - t0) * 1000)}
