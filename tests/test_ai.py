import json

import pytest

from app import ai, domain
from app.model import ModelResult
from app.store import Store


def make_record(store: Store) -> dict:
    result = domain.create(
        {
            "title": "供应商合同汇编",
            "supplier": "华东仓储",
            "pages": "第 1 页 付款周期 30 日。\n---\n第 2 页 逾期付款构成违约，应支付违约金。",
            "query": "违约 赔偿",
        }
    )
    return store.save(domain.KIND, {"title": "供应商合同汇编", "supplier": "华东仓储"}, result)


def save_byok(store: Store, **overrides: str) -> dict:
    values = {
        "mode": "byok",
        "base_url": "https://example.invalid/v1",
        "model_name": "synthetic-model",
        "timeout_seconds": "5",
        "max_output_tokens": "256",
        "daily_limit": "20",
    }
    values.update(overrides)
    return store.save_settings(values, api_key="sk-test-secret")


def response(content: dict) -> ModelResult:
    return ModelResult(content=json.dumps(content, ensure_ascii=False), input_tokens=2, output_tokens=3, latency_ms=4)


def test_local_preview_creates_run_without_network(tmp_path):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    store.save_settings(
        {
            "mode": "local",
            "base_url": "https://example.invalid/v1",
            "model_name": "local-rules",
            "timeout_seconds": "5",
            "max_output_tokens": "128",
            "daily_limit": "3",
        }
    )
    outcome = ai.preview(store, record, "judge")
    assert outcome["mode"] == "local"
    assert outcome["run"]["provider"] == "local"
    assert outcome["run"]["output"]["verdict"] == "needs_review"
    assert store.remote_attempts_today() == 0


def test_byok_preview_is_pending_and_does_not_include_key(tmp_path):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    outcome = ai.preview(store, record, "judge")
    assert outcome["mode"] == "byok"
    pending = outcome["pending"]
    assert pending["status"] == "pending"
    assert pending["preview"]["message_count"] == 2
    assert "sk-test-secret" not in json.dumps(pending, ensure_ascii=False)
    assert store.remote_attempts_today() == 0


def test_byok_without_key_is_rejected(tmp_path):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    store.save_settings(
        {
            "mode": "byok",
            "base_url": "https://example.invalid/v1",
            "model_name": "synthetic",
            "timeout_seconds": "5",
            "max_output_tokens": "128",
            "daily_limit": "3",
        }
    )
    with pytest.raises(ValueError, match="API Key"):
        ai.preview(store, record, "judge")


def test_confirm_validates_model_json_and_writes_run(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "judge")["pending"]
    monkeypatch.setattr(
        ai.model,
        "complete",
        lambda **kwargs: response(
            {
                "title": "判断",
                "verdict": "needs_review",
                "risk": "high",
                "confidence": 0.9,
                "findings": [
                    {"page": 2, "clause_id": "P2", "finding": "第 2 页含违约金", "source_ref": "P2"}
                ],
                "missing": [],
                "next_action": "人工核对第 2 页",
            }
        ),
    )
    outcome = ai.confirm(store, pending["id"], record["id"])
    assert outcome["done"] is True
    assert outcome["run"]["output"]["findings"][0]["page"] == 2
    assert store.remote_attempts_today() == 1


def test_confirm_rejects_fabricated_page_and_leaves_pending_error(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "judge")["pending"]
    monkeypatch.setattr(
        ai.model,
        "complete",
        lambda **kwargs: response(
            {
                "verdict": "usable",
                "risk": "low",
                "confidence": 0.5,
                "findings": [{"page": 99, "finding": "不存在", "source_ref": "P99"}],
            }
        ),
    )
    with pytest.raises(ValueError, match="不存在的页码"):
        ai.confirm(store, pending["id"], record["id"])
    assert store.get_pending(pending["id"])["status"] == "error"
    assert store.list_runs(record["id"]) == []


def test_observe_runs_four_steps_and_records_tool_history(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "observe")["pending"]
    contents = [
        {"action": "list_hits", "args": {}, "reason": "先列命中"},
        {"action": "page_detail", "args": {"page": 2}, "reason": "读取首个命中页"},
        {"action": "search_policy", "args": {}, "reason": "核对规则"},
        {"action": "finish", "args": {}, "reason": "收口"},
    ]
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(contents.pop(0)))
    first = ai.confirm(store, pending["id"], record["id"])
    assert first["done"] is False
    second = ai.confirm(store, first["pending"]["id"], record["id"])
    assert second["done"] is False
    third = ai.confirm(store, second["pending"]["id"], record["id"])
    assert third["done"] is False
    final = ai.confirm(store, third["pending"]["id"], record["id"])
    assert final["done"] is True
    steps = final["run"]["output"]["steps"]
    assert [step["tool"] for step in steps] == ["list_hits", "page_detail", "search_policy", "finish"]
    assert final["run"]["output"]["branch"] == "hits"


def test_observe_rejects_unregistered_tool(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "observe")["pending"]
    monkeypatch.setattr(
        ai.model,
        "complete",
        lambda **kwargs: response({"action": "delete_everything", "args": {}, "reason": "越权"}),
    )
    with pytest.raises(ValueError, match="未登记"):
        ai.confirm(store, pending["id"], record["id"])
    assert store.get_pending(pending["id"])["status"] == "error"
    assert store.list_runs(record["id"]) == []


def test_unknown_capability_is_rejected(tmp_path):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    with pytest.raises(ValueError, match="未知模型能力"):
        ai.preview(store, record, "summarize")
