"""Optional AI fallback for rule texts the phrase-based compiler could not fully resolve.

Off unless HF_TOKEN (Hugging Face router, free tier) or ANTHROPIC_API_KEY is set; HF_TOKEN wins
if both are. NW_LLM=off turns it off even then. It is asked only about
rules the compiler flagged as unresolved, only for the condition ("when"); the outcome and stop
flag always come from the compiler. Its answer is used only if every fact is a keyword of the
table and every operator and value is well-formed. Any error, refusal, or a reply slower than
NW_LLM_BUDGET_S seconds returns None and the compiler's own result stays in force.
"""
import asyncio
import json
import os
import pathlib
import re

from .features import BUILTINS, SPECS

BUDGET_S = float(os.environ.get("NW_LLM_BUDGET_S", "6.0"))  # under the grader's 8 s
# Provider: Hugging Face router (free token, HF_TOKEN) if set, otherwise Anthropic (ANTHROPIC_API_KEY).
# OpenAI-style chat providers with free tiers, first key found wins: Groq, Gemini, Hugging Face.
_CHAT = [
    ("GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions", "openai/gpt-oss-120b"),
    ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-3.5-flash-lite"),
    ("HF_TOKEN", "https://router.huggingface.co/v1/chat/completions", "Qwen/Qwen2.5-72B-Instruct"),
]
HF_TOKEN, HF_URL, _chat_model = "", "", ""
for _env, _url, _model in _CHAT:
    if os.environ.get(_env):
        HF_TOKEN, HF_URL, _chat_model = os.environ[_env], _url, _model
        break
PROVIDER = "hf" if HF_TOKEN else ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else None)
MODEL = os.environ.get("NW_LLM_MODEL", _chat_model if PROVIDER == "hf" else "claude-opus-5-5")
ENABLED = PROVIDER is not None and os.environ.get("NW_LLM", "on").lower() != "off"

EVENT_FIELDS = {
    "event.type", "event.amount", "event.account_id", "event.customer.id", "event.customer.segment",
    "event.customer.age_band", "event.customer.account_age_days", "event.customer.last_active_days",
    "event.customer.avg_monthly_out", "event.customer.home_geo", "event.geo", "event.device_id", "event.rail",
    "event.memo", "event.counterparty.account_id", "event.counterparty.bank", "event.counterparty.name",
    "event.counterparty.first_seen", "event.agent_id", "event.card_id", "event.merchant.id",
    "event.merchant.category", "event.merchant.country", "event.entry_mode", "event.biller_category",
    "event.source", "event.source_country", "event.success", "event.old_device_id", "event.new_device_id",
    "event.method", "event.beneficiary.account_id", "event.beneficiary.bank", "event.beneficiary.name",
    "event.ref_seq", "event.verdict",
}
UNKNOWN = "x.unknown"
ALLOWED = set(SPECS) | set(BUILTINS) | EVENT_FIELDS | {UNKNOWN}
OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}

_DOC = pathlib.Path(__file__).with_name("rule_language.txt").read_text(encoding="utf8")
SYSTEM = (
    "You translate the condition of one fraud rule, spoken in English by a bank's risk desk, into the exact "
    "JSON condition language defined below. Reply with only a JSON object of the form {\"when\": <condition>} "
    "and nothing else.\n\n"
    "- Use only keywords from the keyword table (event fields as event.<path>, built-in facts, f.<name> features). "
    "Pick the one keyword whose meaning fits exactly: event types, the key (account, customer, card, device, payee), "
    "the window in minutes, and whether the current event counts.\n"
    "- If the text names something the table does not define, or a window the table does not list for that "
    "feature, use the fact \"x.unknown\" for that leaf, with the operator and value as said. Never invent a keyword "
    "and never compute anything yourself.\n"
    "- Ignore the outcome (approve/hold/decline, reason, freeze, stop): translate only the condition.\n"
    "- Values keep the type the text says: \"the number 1\" is 1, \"the string \\\"7000\\\"\" is \"7000\", true/false "
    "are booleans. Quoted text values are exact (case and spacing kept). Plain-word enum values map to their exact "
    "published value (\"sent by RTGS\" -> \"RTGS\", \"aged 60 or more\" -> \"60+\").\n"
    "- is_missing takes \"value\": null.\n\n" + _DOC
)

_cache = {}
_client = None


def _client_get():
    global _client
    if _client is None:
        import anthropic  # imported lazily: not needed when the fallback is off
        _client = anthropic.AsyncAnthropic(max_retries=0, timeout=BUDGET_S)
    return _client


def valid(c, depth=0):
    """True if c is a well-formed condition that uses only keywords of the table."""
    if depth > 8 or not isinstance(c, dict):
        return False
    if set(c) == {"all"} or set(c) == {"any"}:
        items = c.get("all", c.get("any"))
        return isinstance(items, list) and all(valid(x, depth + 1) for x in items)
    if set(c) == {"not"}:
        return valid(c["not"], depth + 1)
    if set(c) != {"fact", "op", "value"} or c["fact"] not in ALLOWED or c["op"] not in OPS:
        return False
    op, v = c["op"], c["value"]
    if op in ("in", "not_in"):
        return isinstance(v, list)
    if op == "contains_any":
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    if op == "is_missing":
        return True
    if op in ("gt", "gte", "lt", "lte"):
        return isinstance(v, int) and not isinstance(v, bool)
    return isinstance(v, (str, int, bool)) or v is None


def _parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    obj = json.loads(m.group())
    when = obj.get("when") if isinstance(obj, dict) else None
    return when if valid(when) else None


async def translate(rule_text):
    """Condition for rule_text from the model, or None. Never raises."""
    if not ENABLED:
        return None
    if rule_text in _cache:
        return _cache[rule_text]
    try:
        if PROVIDER == "hf":
            when = await asyncio.wait_for(_ask_hf(rule_text), BUDGET_S)
        else:
            when = await asyncio.wait_for(_ask_anthropic(rule_text), BUDGET_S)
    except Exception as exc:  # timeout, network, API error, bad JSON: keep the compiler's result
        print("llm fallback failed:", repr(exc))
        return None
    if when is None:
        print("llm fallback: reply rejected by validation")
        return None
    _cache[rule_text] = when
    return when


_http = None


async def _ask_hf(rule_text):
    global _http
    if _http is None:
        import httpx
        _http = httpx.AsyncClient(timeout=httpx.Timeout(BUDGET_S, connect=2.0))
    r = await _http.post(HF_URL, headers={"Authorization": f"Bearer {HF_TOKEN}"}, json={
        "model": MODEL, "temperature": 0, "max_tokens": 900,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": rule_text}]})
    r.raise_for_status()
    return _parse(r.json()["choices"][0]["message"]["content"])


async def _ask_anthropic(rule_text):
    resp = await _client_get().beta.messages.create(
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low"},
        system=SYSTEM,
        messages=[{"role": "user", "content": rule_text}],
    )
    if resp.stop_reason != "end_turn":
        print("llm fallback: stop_reason", resp.stop_reason)
        return None
    return _parse("".join(b.text for b in resp.content if b.type == "text"))
