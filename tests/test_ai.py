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
    assert outcome["run"]["output"]["findings"][0]["file_id"] == "f1"
    assert outcome["run"]["output"]["findings"][0]["file_page"] == 2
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


def _observe_responder(seen: list[dict]) -> object:
    def responder(**kwargs):
        payload = json.loads(kwargs["messages"][1]["content"])
        history = payload["history"]
        seen.append(payload)
        if not history:
            return response({"action": "list_hits", "args": {}, "reason": "先读取实际命中"})
        last = history[-1]
        assert last["tool"] in {"list_hits", "page_detail", "search_policy"}
        assert "result" in last
        if last["tool"] == "list_hits":
            if last["result"]["hits"]:
                page = last["result"]["hits"][0]["page"]
                return response(
                    {"action": "page_detail", "args": {"page": page}, "reason": "有命中，读取首个命中页"}
                )
            return response({"action": "search_policy", "args": {}, "reason": "无命中，核对检索规则"})
        if last["tool"] == "page_detail":
            assert last["result"]["text"]
            return response({"action": "search_policy", "args": {}, "reason": "核对规则后收口"})
        return response({"action": "finish", "args": {}, "reason": "按实际结果收口"})

    return responder


def _drive_observe(store: Store, record: dict, monkeypatch, seen: list[dict]) -> dict:
    save_byok(store)
    pending = ai.preview(store, record, "observe")["pending"]
    monkeypatch.setattr(ai.model, "complete", _observe_responder(seen))
    outcome = ai.confirm(store, pending["id"], record["id"])
    while not outcome["done"]:
        assert outcome["pending"]["status"] == "pending"
        outcome = ai.confirm(store, outcome["pending"]["id"], record["id"])
    return outcome


def test_observe_branches_on_actual_list_hits_hits_path(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    seen: list[dict] = []
    final = _drive_observe(store, record, monkeypatch, seen)
    steps = final["run"]["output"]["steps"]
    assert [step["tool"] for step in steps] == ["list_hits", "page_detail", "search_policy", "finish"]
    assert final["run"]["output"]["branch"] == "hits"
    assert steps[0]["result"]["hits"][0]["file_id"] == "f1"
    assert len(seen) == 4
    assert seen[1]["record"]["files"][0]["file_id"] == "f1"
    assert seen[1]["history"][0]["result"]["hits"][0]["source_ref"] == "f1:P2"
    assert len(seen[1]["history"]) == 1 and seen[1]["history"][0]["tool"] == "list_hits"
    assert len(seen[2]["history"]) == 2 and seen[2]["history"][1]["tool"] == "page_detail"
    assert store.list_pending(record["id"]) == []


def test_observe_branches_on_actual_list_hits_clean_path(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    record = store.update_result(
        record["id"], domain.act(record, "search", {"query": "惩罚性赔偿"}), record["version"]
    )
    seen: list[dict] = []
    final = _drive_observe(store, record, monkeypatch, seen)
    steps = final["run"]["output"]["steps"]
    assert [step["tool"] for step in steps] == ["list_hits", "search_policy", "finish"]
    assert final["run"]["output"]["branch"] == "clean"
    assert steps[0]["result"]["hits"] == []
    assert len(seen) == 3
    assert len(seen[1]["history"]) == 1 and seen[1]["history"][0]["result"]["hits"] == []
    assert store.list_pending(record["id"]) == []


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
