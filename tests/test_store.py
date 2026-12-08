import json
import sqlite3

import pytest

from app import ai, domain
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
    return store.save(
        domain.KIND,
        {"title": "供应商合同汇编", "supplier": "华东仓储", "query": "违约 赔偿"},
        result,
    )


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


def test_record_roundtrip_and_version_conflict(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    assert store.get(item["id"])["result"]["hit_count"] == 1
    next_result = domain.act(item, "search", {"query": "付款"})
    updated = store.update_result(item["id"], next_result, item["version"])
    assert updated["version"] == item["version"] + 1
    with pytest.raises(RuntimeError, match="其他操作"):
        store.update_result(item["id"], next_result, item["version"])


def test_settings_encrypt_key_and_bump_generation(tmp_path):
    store = Store(tmp_path / "app.db")
    saved = save_byok(store)
    assert saved["has_key"] is True
    assert saved["key_fingerprint"]
    assert store.api_key() == "sk-test-secret"
    assert "sk-test-secret" not in json.dumps(store.public_settings(), ensure_ascii=False)
    first_generation = saved["generation"]
    saved = save_byok(store, model_name="another-model")
    assert saved["generation"] > first_generation


def test_capture_is_consistent_and_context_digest_changes(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    before = store.capture(item["id"])
    assert before["record"]["id"] == item["id"]
    assert before["config"]["mode"] == "local"
    assert before["context_digest"] == store.context_digest()
    make_record(store)
    after = store.capture(item["id"])
    assert after["context_digest"] != before["context_digest"]


def test_pending_rejects_config_drift_and_marks_error(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    pending = ai.preview(store, item, "judge")["pending"]
    save_byok(store, model_name="changed-model")
    with pytest.raises(RuntimeError, match="配置"):
        store.claim_pending(pending["id"], item["id"], include_key=True)
    assert store.get_pending(pending["id"])["status"] == "error"


def test_claim_freezes_key_and_finalize_is_idempotent(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    pending = ai.preview(store, item, "judge")["pending"]
    claimed = store.claim_pending(pending["id"], item["id"], include_key=True)
    assert claimed["status"] == "running"
    assert claimed["_claim_key"] == "sk-test-secret"
    run = store.finalize_pending(
        claimed["id"],
        claimed["claim_token"],
        item["id"],
        input_data={},
        output={"title": "判断"},
        provider="byok",
        model=claimed["config_snapshot"]["model_name"],
    )
    again = store.finalize_pending(
        claimed["id"],
        claimed["claim_token"],
        item["id"],
        input_data={},
        output={"title": "重复"},
        provider="byok",
        model=claimed["config_snapshot"]["model_name"],
    )
    assert again["id"] == run["id"]
    assert len(store.list_runs(item["id"])) == 1


def test_finalize_with_builder_updates_record_atomically(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    pending = ai.preview(store, item, "judge")["pending"]
    claimed = store.claim_pending(pending["id"], item["id"], include_key=True)

    def builder(result: dict, run_id: str) -> dict:
        return {**result, "status": "routed", "model_routed": True, "review_run_id": run_id}

    run = store.finalize_pending(
        claimed["id"],
        claimed["claim_token"],
        item["id"],
        input_data={},
        output={"title": "模型路由"},
        provider="byok",
        model=claimed["config_snapshot"]["model_name"],
        result_builder=builder,
    )
    fresh = store.get(item["id"])
    assert fresh["result"]["status"] == "routed"
    assert fresh["result"]["review_run_id"] == run["id"]
    assert fresh["version"] == item["version"] + 1


def test_finalize_with_builder_refuses_stale_record_snapshot(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    pending = ai.preview(store, item, "judge")["pending"]
    claimed = store.claim_pending(pending["id"], item["id"], include_key=True)
    current = store.get(item["id"])
    store.update_result(item["id"], {**current["result"], "memo": "并发手工修改"}, current["version"])

    with pytest.raises(RuntimeError, match="预览后已更新|记录快照"):
        store.finalize_pending(
            claimed["id"],
            claimed["claim_token"],
            item["id"],
            input_data={},
            output={"title": "模型路由"},
            provider="byok",
            model=claimed["config_snapshot"]["model_name"],
            result_builder=lambda result, run_id: {**result, "status": "routed"},
        )
    assert store.list_runs(item["id"]) == []
    assert store.get(item["id"])["result"]["status"] == "awaiting_model"
    assert store.get_pending(pending["id"])["status"] == "error"


def test_duplicate_claim_is_rejected_and_attempt_counted_once(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    pending = ai.preview(store, item, "judge")["pending"]
    store.claim_pending(pending["id"], item["id"], include_key=True)
    with pytest.raises(RuntimeError, match="正在调用"):
        store.claim_pending(pending["id"], item["id"], include_key=True)
    assert store.remote_attempts_today() == 1


def test_daily_limit_zero_disables_remote_claim(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store, daily_limit="0")
    pending = ai.preview(store, item, "judge")["pending"]
    with pytest.raises(ValueError, match="禁用"):
        store.claim_pending(pending["id"], item["id"], include_key=True)
    assert store.remote_attempts_today() == 0


def test_cancel_and_expired_do_not_consume_attempts(tmp_path):
    store = Store(tmp_path / "app.db")
    item = make_record(store)
    save_byok(store)
    first = ai.preview(store, item, "judge")["pending"]
    store.cancel_pending(first["id"])
    second = ai.preview(store, item, "judge")["pending"]
    with sqlite3.connect(store.path) as conn:
        conn.execute("UPDATE ai_pending SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?", (second["id"],))
    with pytest.raises(RuntimeError, match="过期"):
        store.claim_pending(second["id"], item["id"], include_key=True)
    assert store.remote_attempts_today() == 0


def test_v1_database_is_migrated_to_version_3(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE records (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, "
            "result TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
    store = Store(path)
    assert store.public_settings()["schema_version"] == 3
    with sqlite3.connect(path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(records)")}
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"updated_at", "version"} <= columns
    assert {"ai_pending", "ai_attempts", "settings"} <= tables
