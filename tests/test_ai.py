import json

import pytest

from app import ai, domain
from app.model import ModelResult
from app.store import Store


def make_record(store: Store, *, query: str = "违约 赔偿", pages: str | None = None) -> dict:
    result = domain.create(
        {
            "title": "供应商合同汇编",
            "supplier": "华东仓储",
            "pages": pages
            or "第 1 页 付款周期 30 日。\n---\n第 2 页 逾期付款构成违约，应支付违约金。",
            "query": query,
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


def route_payload(record: dict, selected: list[int] | None = None) -> dict:
    hits = record["result"].get("hits", [])
    selected_pages = selected if selected is not None else [int(hit["page"]) for hit in hits[:1]]
    findings = [
        {
            "page": int(hit["page"]),
            "finding": f"第 {hit['page']} 页的{hit.get('clause_type')}需要正式复核。",
        }
        for hit in hits
        if int(hit["page"]) in selected_pages
    ]
    excluded = [
        {"page": int(hit["page"]), "reason": "当前风险较低，只保留在候选命中中，不进入正式复核。"}
        for hit in hits
        if int(hit["page"]) not in selected_pages
    ]
    return {
        "title": "违约条款模型路由",
        "verdict": "needs_review" if selected_pages else "blocked",
        "risk": "high" if selected_pages else "medium",
        "confidence": 0.86,
        "summary": f"模型从 {len(hits)} 条候选命中中选定 {len(findings)} 页正式复核。",
        "findings": findings,
        "excluded": excluded,
        "missing": [] if hits else ["没有候选命中，不能声称合同不存在相关条款。"],
        "next_action": "人工核对正式复核页的原文、金额与期限。",
    }


def reviewed_record(store: Store, record: dict, selected: list[int] | None = None) -> dict:
    output = domain.validate_model_output("judge", route_payload(record, selected), record)
    result = domain.apply_review(
        record["result"], output, provider="byok", model="synthetic-model", run_id="setup-route"
    )
    return store.update_result(record["id"], result, record["version"])


def test_local_preview_refuses_to_fake_official_route(tmp_path):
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
    with pytest.raises(ValueError, match="本地规则"):
        ai.preview(store, record, "judge")
    assert store.list_runs(record["id"]) == []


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


def test_core_route_confirm_writes_record_and_run_together(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "judge")["pending"]
    payload = route_payload(record, [2])
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(payload))
    outcome = ai.confirm(store, pending["id"], record["id"])
    assert outcome["done"] is True
    run = outcome["run"]
    assert run["output"]["findings"][0]["page"] == 2
    assert run["output"]["findings"][0]["file_id"] == "f1"
    fresh = store.get(record["id"])
    assert fresh["result"]["status"] == "routed"
    assert fresh["result"]["model_routed"] is True
    assert fresh["result"]["review_run_id"] == run["id"]
    assert fresh["result"]["review"]["plan_digest"]
    assert fresh["version"] == record["version"] + 1
    assert store.remote_attempts_today() == 1


def test_two_valid_model_plans_change_the_official_route(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(
        store,
        query="付款 违约",
        pages="第 1 页 付款周期 30 日。\n---\n第 2 页 逾期付款构成违约，应支付违约金。",
    )
    assert {hit["page"] for hit in record["result"]["hits"]} == {1, 2}
    save_byok(store)
    first = ai.preview(store, record, "judge")["pending"]
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(route_payload(record, [2])))
    first_run = ai.confirm(store, first["id"], record["id"])["run"]
    after_first = store.get(record["id"])
    assert after_first["result"]["review"]["findings"][0]["page"] == 2
    assert after_first["result"]["review"]["excluded"][0]["page"] == 1
    second = ai.preview(store, after_first, "judge")["pending"]
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(route_payload(after_first, [1])))
    second_run = ai.confirm(store, second["id"], after_first["id"])["run"]
    after_second = store.get(record["id"])
    assert after_second["result"]["review"]["findings"][0]["page"] == 1
    assert after_second["result"]["review"]["excluded"][0]["page"] == 2
    assert after_second["result"]["review"]["plan_digest"] != after_first["result"]["review"]["plan_digest"]
    assert {first_run["output"]["findings"][0]["page"], second_run["output"]["findings"][0]["page"]} == {2, 1}
    assert len(store.list_runs(record["id"])) == 2


def test_confirm_rejects_unexplained_candidate_and_leaves_pending_error(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(
        store,
        query="付款 违约",
        pages="第 1 页 付款周期 30 日。\n---\n第 2 页 逾期付款构成违约，应支付违约金。",
    )
    save_byok(store)
    pending = ai.preview(store, record, "judge")["pending"]
    payload = route_payload(record, [2])
    payload["excluded"] = []
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(payload))
    with pytest.raises(ValueError, match="覆盖全部候选"):
        ai.confirm(store, pending["id"], record["id"])
    assert store.get_pending(pending["id"])["status"] == "error"
    assert store.list_runs(record["id"]) == []
    assert store.get(record["id"])["result"]["status"] == "awaiting_model"


def test_confirm_rejects_fabricated_page_and_leaves_pending_error(tmp_path, monkeypatch):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    pending = ai.preview(store, record, "judge")["pending"]
    payload = route_payload(record, [2])
    payload["findings"] = [{"page": 99, "finding": "不存在", "source_ref": "P99"}]
    payload["excluded"] = []
    monkeypatch.setattr(ai.model, "complete", lambda **kwargs: response(payload))
    with pytest.raises(ValueError, match="不存在的页码"):
        ai.confirm(store, pending["id"], record["id"])
    assert store.get_pending(pending["id"])["status"] == "error"
    assert store.list_runs(record["id"]) == []


def test_other_capabilities_are_gated_behind_core_route(tmp_path):
    store = Store(tmp_path / "app.db")
    record = make_record(store)
    save_byok(store)
    with pytest.raises(ValueError, match="模型路由"):
        ai.preview(store, record, "explain")
    routed = reviewed_record(store, record, [2])
    assert ai.preview(store, routed, "explain")["pending"]["status"] == "pending"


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
    record = reviewed_record(store, make_record(store), [2])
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
    clean = make_record(store, query="惩罚性赔偿", pages="第 1 页 交付地点为上海仓。\n---\n第 2 页 争议提交仲裁。")
    record = reviewed_record(store, clean, [])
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
    record = reviewed_record(store, make_record(store), [2])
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
