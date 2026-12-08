import http.client
import json
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

import pytest

from app import ai, domain, server
from app.model import ModelResult
from app.store import Store


def request(port, method, path, data=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data)
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    raw = response.read()
    result = response.status, dict(response.getheaders()), raw
    conn.close()
    return result


def request_multipart(port, path, fields, files):
    boundary = "----document-route-test"
    lines = []
    for key, value in fields.items():
        lines.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
    for key, filename, content in files:
        lines.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"; filename=\"{filename}\"\r\n"
            "Content-Type: text/plain\r\n\r\n".encode()
            + content
            + b"\r\n"
        )
    body = b"".join(lines) + f"--{boundary}--\r\n".encode()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", path, body=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    response = conn.getresponse()
    raw = response.read()
    result = response.status, dict(response.getheaders()), raw
    conn.close()
    return result


@pytest.fixture
def live(tmp_path):
    store = Store(tmp_path / "app.db")
    server.STORE = store
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_port, store
    httpd.shutdown()
    httpd.server_close()
    server.STORE = None


def create_set(port, query="违约 赔偿"):
    status, headers, body = request(
        port,
        "POST",
        "/app/sets/create",
        {
            "title": "2026 供应商合同汇编",
            "supplier": "华东仓储",
            "pages": "第 1 页 付款周期 30 日。\n---\n第 2 页 逾期付款构成违约，应支付违约金。",
            "query": query,
        },
    )
    assert status == 303, body[:300]
    return headers["Location"].rsplit("/", 1)[-1]


def test_health_landing_help_and_version(live):
    port, _ = live
    status, _, body = request(port, "GET", "/api/health")
    assert status == 200
    assert b'"schema_version": 3' in body
    status, _, body = request(port, "GET", "/")
    assert status == 200 and b"Document Route" in body
    assert b"Document Route 0.4.0" in body
    status, _, body = request(port, "GET", "/help")
    assert status == 200 and "键盘".encode() in body
    status, _, body = request(port, "GET", "/app/settings")
    assert status == 200 and "设置".encode() in body
    status, _, body = request(port, "GET", "/app/me")
    assert status == 200 and "罗之之".encode() in body


def test_create_detail_pages_and_export_without_key(live):
    port, _ = live
    rid = create_set(port)
    status, _, body = request(port, "GET", f"/app/sets/{rid}")
    assert status == 200
    assert "2026 供应商合同汇编".encode() in body
    assert b"id=\"page-2\"" in body
    assert "违约金".encode() in body
    status, headers, body = request(port, "GET", f"/app/sets/{rid}/export")
    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert b'"key_material_included": false' in body
    assert b"sk-" not in body


def test_multipart_import_queue_and_retry(live):
    port, store = live
    fields = {"title": "批量合同", "supplier": "供应商甲", "query": "违约 赔偿"}
    files = [
        ("files", "合同甲.txt", "付款 30 日\n---\n逾期构成违约，支付违约金".encode()),
        ("files", "合同甲.txt", "赔偿全部损失".encode()),
        ("files", "扫描件.pdf", b"%PDF-1.7 synthetic"),
    ]
    status, headers, body = request_multipart(port, "/app/sets/import", fields, files)
    assert status == 303, body[:500]
    rid = headers["Location"].rsplit("/", 1)[-1]
    record = store.get(rid)
    result = record["result"]
    assert result["import_mode"] == "batch"
    assert result["file_summary"]["total"] == 3
    assert result["file_summary"]["failed"] == 1
    assert [item["file_id"] for item in result["files"]] == ["f1", "f2", "f3"]
    assert result["files"][0]["name"] == "合同甲.txt"
    assert result["files"][1]["name"] == "合同甲.txt"
    assert result["hits"][0]["source_ref"] == "f1:P2"
    status, _, page = request(port, "GET", f"/app/sets/{rid}")
    assert status == 200
    assert "文件队列".encode() in page
    assert "扫描件.pdf".encode() in page
    assert "不支持".encode() in page
    assert "合同甲.txt · 第 2 页".encode() in page
    status, _, exported = request(port, "GET", f"/app/sets/{rid}/export")
    assert b'"retry_b64"' not in exported
    assert b'"queued_pages"' not in exported
    assert b'"file_id": "f1"' in exported
    status, headers, body = request_multipart(
        port,
        f"/app/sets/{rid}/retry",
        {"file_id": "f3"},
        [("file", "修正.txt", "违约赔偿已补充".encode())],
    )
    assert status == 303, body[:500]
    fixed = store.get(rid)["result"]
    assert fixed["file_summary"]["failed"] == 0
    assert fixed["files"][2]["name"] == "修正.txt"
    assert {hit["file_id"] for hit in fixed["hits"]} == {"f1", "f2", "f3"}


def test_retry_rejects_successful_file(live):
    port, store = live
    fields = {"title": "批量合同", "supplier": "供应商甲", "query": "违约"}
    status, headers, _ = request_multipart(
        port,
        "/app/sets/import",
        fields,
        [("files", "a.txt", "违约赔偿".encode())],
    )
    assert status == 303
    rid = headers["Location"].rsplit("/", 1)[-1]
    status, _, body = request_multipart(port, f"/app/sets/{rid}/retry", {"file_id": "f1"}, [])
    assert status == 400
    assert "只有失败文件".encode() in body


def test_form_validation_returns_400(live):
    port, _ = live
    status, _, body = request(
        port,
        "POST",
        "/app/sets/create",
        {"title": "x", "supplier": "s", "pages": "", "query": "违约"},
    )
    assert status == 400
    assert "至少需要一页".encode() in body


def test_local_ai_is_refused_and_memo_requires_model_route(live):
    port, store = live
    rid = create_set(port)
    status, _, body = request(
        port,
        "POST",
        "/app/settings/ai",
        {
            "mode": "local",
            "base_url": "https://example.invalid/v1",
            "model_name": "local-rules",
            "timeout_seconds": "5",
            "max_output_tokens": "128",
            "daily_limit": "3",
        },
    )
    assert status == 200 and "设置已保存".encode() in body
    status, _, body = request(port, "POST", f"/app/sets/{rid}/ai/judge", {})
    assert status == 400
    assert "本地规则".encode() in body
    assert store.list_runs(rid) == []
    assert store.get(rid)["result"]["status"] == "awaiting_model"
    status, _, body = request(port, "POST", f"/app/sets/{rid}/memo", {"memo": "第 2 页需法务复核"})
    assert status == 400
    assert "模型路由".encode() in body


def test_byok_route_confirmation_writes_official_record_and_unlocks_memo(live, monkeypatch):
    port, store = live
    rid = create_set(port)
    status, _, body = request(
        port,
        "POST",
        "/app/settings/ai",
        {
            "mode": "byok",
            "base_url": "https://example.invalid/v1",
            "model_name": "synthetic-model",
            "timeout_seconds": "5",
            "max_output_tokens": "256",
            "daily_limit": "20",
            "api_key": "sk-test-secret",
        },
    )
    assert status == 200
    status, headers, body = request(port, "POST", f"/app/sets/{rid}/ai/judge", {})
    assert status == 303, body[:300]
    pending_id = headers["Location"].rsplit("/", 1)[-1]
    payload = {
        "title": "违约条款模型路由",
        "verdict": "needs_review",
        "risk": "high",
        "confidence": 0.9,
        "summary": "模型只把第 2 页违约金条款送入正式复核。",
        "findings": [{"page": 2, "finding": "第 2 页逾期违约金需要法务核对"}],
        "excluded": [],
        "missing": [],
        "next_action": "核对第 2 页原文。",
    }
    monkeypatch.setattr(
        ai.model,
        "complete",
        lambda **kwargs: ModelResult(
            content=json.dumps(payload, ensure_ascii=False),
            input_tokens=2,
            output_tokens=3,
            latency_ms=4,
        ),
    )
    status, headers, body = request(port, "POST", f"/app/ai/pending/{pending_id}/confirm", {"record_id": rid})
    assert status == 303, body[:300]
    run_id = headers["Location"].rsplit("/", 1)[-1]
    fresh = store.get(rid)
    assert fresh["result"]["status"] == "routed"
    assert fresh["result"]["review_run_id"] == run_id
    assert fresh["result"]["review"]["findings"][0]["page"] == 2
    status, _, body = request(port, "POST", f"/app/sets/{rid}/memo", {"memo": "第 2 页需法务复核"})
    assert status == 303, body[:300]
    assert store.get(rid)["result"]["memo"] == "第 2 页需法务复核"


def test_byok_key_is_never_rendered(live):
    port, store = live
    create_set(port)
    status, _, body = request(
        port,
        "POST",
        "/app/settings/ai",
        {
            "mode": "byok",
            "base_url": "https://example.invalid/v1",
            "model_name": "synthetic",
            "timeout_seconds": "5",
            "max_output_tokens": "128",
            "daily_limit": "3",
            "api_key": "sk-ui-test-secret",
        },
    )
    assert status == 200
    assert b"sk-ui-test-secret" not in body
    settings = store.public_settings()
    assert settings["has_key"] is True
    assert settings["key_fingerprint"]


def test_404_and_unknown_record(live):
    port, _ = live
    status, _, body = request(port, "GET", "/app/sets/notfound")
    assert status == 404
    assert "不存在".encode() in body
    status, _, body = request(port, "GET", "/app/nope")
    assert status == 404


def test_research_action_uses_query(live):
    port, store = live
    rid = create_set(port)
    status, _, _ = request(port, "POST", f"/app/sets/{rid}/act", {"action": "search", "query": "付款"})
    assert status == 303
    assert store.get(rid)["result"]["query"] == "付款"
    assert store.get(rid)["result"]["status"] == "awaiting_model"


def test_ui_contains_responsive_and_keyboard_rules(live):
    port, _ = live
    _, _, body = request(port, "GET", "/")
    text = body.decode("utf-8")
    assert "@media(max-width:950px)" in text
    assert "@media(max-width:680px)" in text
    assert "@media(max-width:380px)" in text
    assert "focus-visible" in text
    assert "outline:3px" in text
    assert 'aria-label="主导航"' in text
    assert "min-height:44px" in text


def test_workbench_empty(live):
    port, _ = live
    status, _, body = request(port, "GET", "/app")
    assert status == 200
    assert "还没有合同汇编".encode() in body
    assert domain.KIND.encode() not in body
