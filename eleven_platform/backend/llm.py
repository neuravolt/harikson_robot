"""AI providers for robot replies. The super admin picks one in the portal.

Keys come from the admin panel (Keys, stored encrypted) or /etc/harikson.env:
GEMINI_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY,
CUSTOM_LLM_API_KEY (optional, for a self-hosted OpenAI-compatible server such
as Ollama or vLLM).

stream_reply() yields text pieces as the model writes them, and
{"tool": name, "args": {...}} for each tool the model calls.
"""

import contextvars
import json
import os
import queue
import threading
import re
import time
from typing import Iterator

import anthropic
import requests

import settings
import usage

PROVIDERS = ("gemini", "claude", "openai", "custom")
DEFAULT_MODELS = {
    "gemini": os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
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
# How to ask Gemini not to think long before it speaks. It differs by model, so the next one is tried when Google refuses one.
GEMINI_THINKING = ({"thinkingLevel": "minimal"}, {"thinkingLevel": "low"}, {"thinkingBudget": 0}, None)
_thinking: dict[str, int] = {}  # model -> which of these worked


def key_set(provider: str) -> bool:
    return bool(settings.get(KEY_ENV[provider]))


def _raise(r) -> None:
    try:
        r.raise_for_status()
    except requests.HTTPError:
        r.content  # read it now: a streamed answer is closed before explain() looks at it
        raise


def explain(exc: Exception) -> str:
    """What went wrong, in words for the admin. Never has the key in it."""
    resp, said = getattr(exc, "response", None), ""
    if resp is None:
        return str(exc)[:160] if isinstance(exc, ValueError) and not isinstance(exc, requests.RequestException) else "No answer in time. Try again."
    try:
        said = resp.json()
        said = said[0] if isinstance(said, list) else said
        said = str(said["error"]["message"])
    except Exception:  # not the usual shape
        said = ""
    code = resp.status_code
    if code in (401, 403) or "api key" in said.lower():
        return "The key was not accepted. Copy it again, or make a new one."
    if code == 404:
        return "This model does not work with your key. Choose another one."
    if code == 429:
        return "The key is right, but its limit or credit is used up."
    if code >= 500:
        return "The service is busy. Try again in a minute."
    return f"Refused: {said[:160] or code}"


def models(provider: str, key: str) -> list[str]:
    """The models this key may use for talking, as the provider lists them."""
    if provider == "gemini":
        r = HTTP.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", headers={"x-goog-api-key": key}, timeout=(4, 15))
        _raise(r)
        ids = [m["name"].removeprefix("models/") for m in r.json().get("models", []) if "generateContent" in (m.get("supportedGenerationMethods") or [])]
        ids = [m for m in ids if m.startswith("gemini")]
    elif provider == "claude":
        r = HTTP.get("https://api.anthropic.com/v1/models?limit=1000", headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=(4, 15))
        _raise(r)
        return [m["id"] for m in r.json().get("data", [])]
    elif provider == "openai":
        r = HTTP.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=(4, 15))
        _raise(r)
        ids = [m["id"] for m in r.json().get("data", []) if re.match(r"gpt-|o\d|chatgpt", m["id"])]
    else:
        return []
    return sorted((m for m in ids if not re.search(r"image|tts|audio|live|embed|robotics|realtime|transcribe|instruct|search|codex|computer", m)), reverse=True)


def _sse_json(r: requests.Response) -> Iterator[dict]:
    r.encoding = "utf-8"  # without a charset requests takes Latin-1, and Hindi comes out broken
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


class Broke(RuntimeError):
    """The service stopped in the middle of an answer ("high demand"), after it had said that all is well."""


def _gemini(key, model, system, turns, tools, used) -> Iterator:
    contents = [{"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]} for t in turns]
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
    }
    if tools:
        payload["tools"] = [{"functionDeclarations": [
            {"name": t["name"], "description": t["description"], "parameters": t["parameters"]} for t in tools]}]
        if must := [t["name"] for t in tools if t.get("must")]:  # look it up, do not guess  # ponytail: Gemini and OpenAI, Claude follows the prompt
            payload["toolConfig"] = {"functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": must}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    for n in range(_thinking.get(model, 2 if "2.5" in model else 0), len(GEMINI_THINKING)):
        how = GEMINI_THINKING[n]
        # thinking counts toward the limit; replies stay short via the prompt
        payload["generationConfig"] = {"maxOutputTokens": 120, "thinkingConfig": how} if n == 2 else {"maxOutputTokens": 1024, **({"thinkingConfig": how} if how else {})}
        r = HTTP.post(url, json=payload, stream=True, timeout=(4, TIMEOUT), headers={"x-goog-api-key": key})
        try:
            _raise(r)
        except requests.HTTPError:
            r.close()
            if r.status_code == 400 and "think" in r.text.lower() and how:
                continue
            raise
        _thinking[model] = n
        break
    with r:
        for chunk in _sse_json(r):
            if chunk.get("error"):
                raise Broke(str(chunk["error"].get("message") if isinstance(chunk["error"], dict) else chunk["error"])[:200])
            if u := chunk.get("usageMetadata"):  # running totals
                used.update(i=u.get("promptTokenCount") or 0, o=(u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0))
            for cand in chunk.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if isinstance(part.get("text"), str):
                        yield part["text"]
                    elif part.get("functionCall"):
                        yield _tool_call(part["functionCall"].get("name", ""), part["functionCall"].get("args") or {})


def _claude_stream(key, model, system, turns, max_tokens, tools, used) -> Iterator:
    global _claude
    want = (key, TIMEOUT)
    if _claude is None or _claude[0] != want:  # a new key or waiting time from the admin panel works at once
        _claude = (want, anthropic.Anthropic(api_key=want[0] or None, timeout=anthropic.Timeout(TIMEOUT, connect=4.0), max_retries=1))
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
    with _claude[1].beta.messages.stream(**kwargs) as stream:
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
    payload = {"model": model, "stream": True, "max_completion_tokens" if base_url.startswith("https://api.openai.com/") else "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system}] + turns}
    if key and base_url.startswith("https://api.openai.com/"):  # a custom server may not know this option
        payload["stream_options"] = {"include_usage": True}
    if tools:
        payload["tools"] = [{"type": "function", "function": {k: v for k, v in t.items() if k != "must"}} for t in tools]
        if must := [t["name"] for t in tools if t.get("must")]:
            payload["tool_choice"] = {"type": "function", "function": {"name": must[0]}}
    calls: dict[int, dict] = {}  # tool calls arrive in pieces, by index
    with HTTP.post(base_url.rstrip("/") + "/chat/completions", json=payload, headers=headers,
                   stream=True, timeout=(4, TIMEOUT)) as r:
        _raise(r)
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


# A second model on the same key, with its own limit and its own queue at the provider
LIMIT_WAIT = 3
SECOND = {"gemini": ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")}


def quick_reply(cfg: dict, system: str, turns: list[dict], tools: list[dict] | None = None) -> Iterator:
    """stream_reply() for a person who is waiting: when the model is slow, busy or over its limit, a second one answers."""
    second = next((m for m in SECOND.get(cfg["provider"], ()) if m != cfg.get("model")), None)
    ask = lambda: first_of_two(lambda: stream_reply(cfg, system, turns, tools), second and (lambda: stream_reply({**cfg, "model": second}, system, turns, tools)))  # noqa: E731
    said = False
    try:
        for x in ask():
            said = True
            yield x
    except requests.HTTPError as exc:
        if said or exc.response is None or exc.response.status_code != 429:
            raise
        time.sleep(LIMIT_WAIT)  # both are over their limit for this minute: one more try beats no answer
        yield from ask()


def whole(cfg: dict, system: str, turns: list[dict]) -> str:
    """The full answer as one text; asked once more if it broke off."""
    for last in (False, True):
        try:
            return "".join(x for x in quick_reply(cfg, system, turns) if isinstance(x, str)).strip()
        except Broke:
            if last:
                raise


def first_of_two(make, other=None, after: float = 1.0) -> Iterator:
    """The answer of make(). If nothing came after `after` seconds, or it failed, other() is asked too, and whichever starts first
    is used. Asking has no effects: tools run only when the caller gets them."""
    q: queue.Queue = queue.Queue()
    end, won, failed = object(), [None], []

    def run(i, how):
        try:
            for x in how():
                if won[0] not in (None, i):
                    return
                q.put((i, x))
            q.put((i, end))
        except Exception as exc:
            q.put((i, exc))

    def go(i, how):
        threading.Thread(target=contextvars.copy_context().run, args=(run, i, how), daemon=True).start()
    go(0, make)
    running = 1
    try:
        while True:
            try:
                i, x = q.get(timeout=after if other and won[0] is None else None)
            except queue.Empty:
                go(1, other)
                other, running = None, running + 1
                continue
            if won[0] not in (None, i):
                continue
            if isinstance(x, Exception):
                running -= 1
                failed.append(x)
                if won[0] == i:
                    raise x  # half an answer: starting again would say it twice
                if other:
                    go(1, other)
                    other, running = None, running + 1
                elif not running:
                    raise failed[0]
                continue
            won[0] = i
            if x is end:
                return
            yield x
    finally:
        won[0] = -1


def stream_reply(cfg: dict, system: str, turns: list[dict], tools: list[dict] | None = None) -> Iterator:
    """cfg: {"provider", "model", "base_url"}, and "key" to try one that is not saved. turns: [{"role": "user"|"assistant", "content"}].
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
    key = cfg.get("key") or (settings.get(KEY_ENV[p]) if p in KEY_ENV else "")
    if p == "gemini":
        return _gemini(key, model, system, turns, tools, used)
    if p == "claude":
        # thinking tokens count toward max_tokens; replies stay short via the prompt
        return _claude_stream(key, model, system, turns, 1024, tools, used)
    if p == "openai":
        return _openai_compatible("https://api.openai.com/v1", key, model, system, turns, 120 if model.startswith("gpt-4") else 1024, tools, used)
    if p == "custom":
        if not cfg.get("base_url"):
            raise ValueError("custom LLM needs a base URL")
        return _openai_compatible(cfg["base_url"], key, model, system, turns, 120, tools, used)
    raise ValueError(f"unknown provider {p}")


def check_latency(cfg: dict, tools: list[dict] | None = None) -> dict:
    """One short real request: time to first text and to the end, in ms."""
    t0 = time.monotonic()
    first = None
    text = ""
    try:
        for piece in stream_reply(cfg, "Reply in one short sentence.", [{"role": "user", "content": "Say hello."}], tools):
            if isinstance(piece, dict):
                continue
            if first is None and piece.strip():
                first = time.monotonic()
            text += piece
        return {"ok": True, "first_ms": round(((first or time.monotonic()) - t0) * 1000),
                "total_ms": round((time.monotonic() - t0) * 1000), "reply": text.strip()[:80]}
    except Exception as exc:  # report, never raise: this is a status check
        return {"ok": False, "error": explain(exc), "total_ms": round((time.monotonic() - t0) * 1000)}
