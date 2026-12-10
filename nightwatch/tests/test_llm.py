"""AI fallback: off without a key; used only for unresolved rules; replies are validated; failures are harmless."""
import asyncio
import types

from app import compiler, llm

UNSURE = "If the customer's mood score is 7 or more, decline it as mule activity, and keep checking the rest."
CLEAR = "If the amount is 50000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."


def _rs(*texts):
    return {"version": "T", "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{"id": f"R{i}", "priority": i, "enabled": True, "text": t} for i, t in enumerate(texts)]}


class FakeClient:
    def __init__(self, reply, delay=0.0, stop="end_turn"):
        self.calls, self.reply, self.delay, self.stop = [], reply, delay, stop
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        self.calls.append(kw["messages"][0]["content"])
        await asyncio.sleep(self.delay)
        return types.SimpleNamespace(stop_reason=self.stop,
                                     content=[types.SimpleNamespace(type="text", text=self.reply)])


def _run(monkeypatch, client, *texts):
    monkeypatch.setattr(llm, "ENABLED", True)
    monkeypatch.setattr(llm, "_client", client)
    monkeypatch.setattr(llm, "_cache", {})
    return asyncio.run(compiler.compile_ruleset(_rs(*texts)))


def test_off_without_key_changes_nothing(monkeypatch):
    monkeypatch.setattr(llm, "ENABLED", False)
    rs = asyncio.run(compiler.compile_ruleset(_rs(UNSURE)))
    assert rs["rules"][0]["when"]["fact"] == "x.unknown"


def test_only_unresolved_rules_are_sent_and_valid_reply_is_used(monkeypatch):
    c = FakeClient('{"when": {"fact": "f.out_count_10m", "op": "gte", "value": 7}}')
    rs = _run(monkeypatch, c, CLEAR, UNSURE)
    assert c.calls == [UNSURE]
    assert rs["rules"][0]["when"] == {"fact": "event.amount", "op": "gte", "value": 50000}
    assert rs["rules"][1]["when"] == {"fact": "f.out_count_10m", "op": "gte", "value": 7}
    assert rs["rules"][1]["then"] == {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False}


def test_invented_keyword_is_rejected(monkeypatch):
    c = FakeClient('{"when": {"fact": "customer.mood_score", "op": "gte", "value": 7}}')
    rs = _run(monkeypatch, c, UNSURE)
    assert rs["rules"][0]["when"]["fact"] == "x.unknown"


def test_bad_json_refusal_and_timeout_keep_compiler_result(monkeypatch):
    for client in (FakeClient("not json"), FakeClient("{}", stop="refusal"), FakeClient("{}", delay=1.0)):
        monkeypatch.setattr(llm, "BUDGET_S", 0.2)
        rs = _run(monkeypatch, client, UNSURE)
        assert rs["rules"][0]["when"]["fact"] == "x.unknown"


def test_validation():
    assert llm.valid({"all": [{"fact": "event.amount", "op": "gte", "value": 1},
                              {"not": {"fact": "event.memo", "op": "is_missing", "value": None}}]})
    assert not llm.valid({"fact": "event.amount", "op": "gte", "value": "1"})
    assert not llm.valid({"fact": "event.amount", "op": "between", "value": 1})
    assert not llm.valid({"fact": "event.memo", "op": "contains_any", "value": "gift"})


class FakeHttp:
    def __init__(self, content):
        self.content, self.sent = content, []

    async def post(self, url, headers=None, json=None):
        self.sent.append((url, headers, json))
        content = self.content
        return types.SimpleNamespace(raise_for_status=lambda: None,
                                     json=lambda: {"choices": [{"message": {"content": content}}]})


def test_hugging_face_provider(monkeypatch):
    h = FakeHttp('Here: {"when": {"fact": "f.out_count_10m", "op": "gte", "value": 7}}')
    monkeypatch.setattr(llm, "PROVIDER", "hf")
    monkeypatch.setattr(llm, "HF_TOKEN", "hf_test")
    monkeypatch.setattr(llm, "HF_URL", "https://router.huggingface.co/v1/chat/completions")
    monkeypatch.setattr(llm, "_http", h)
    rs = _run(monkeypatch, None, UNSURE)
    assert rs["rules"][0]["when"] == {"fact": "f.out_count_10m", "op": "gte", "value": 7}
    url, headers, body = h.sent[0]
    assert url.endswith("/chat/completions") and headers["Authorization"] == "Bearer hf_test"
    assert body["temperature"] == 0 and body["messages"][1]["content"] == UNSURE
