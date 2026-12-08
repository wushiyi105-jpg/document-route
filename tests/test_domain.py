import pytest

from app import domain

PAGES = (
    "第 1 页 付款周期为 30 日。\n"
    "---\n"
    "第 2 页 逾期付款构成违约，按日支付违约金。\n"
    "---\n"
    "第 3 页 交付地点为上海仓。"
)


def make(**overrides):
    payload = {"title": "供应商合同汇编", "supplier": "华东仓储", "pages": PAGES, "query": "违约 赔偿"}
    payload.update(overrides)
    return domain.create(payload)


def test_page_number_is_preserved_and_hit_is_classified():
    result = make()
    assert result["page_count"] == 3
    assert result["hit_count"] == 1
    hit = result["hits"][0]
    assert hit["page"] == 2
    assert hit["source_ref"] == "f1:P2"
    assert hit["clause_type"] == "违约责任"
    assert hit["risk"] == "high"
    assert hit["confidence"] == 0.88
    assert "违约金" in hit["snippet"]
    assert result["status"] == "awaiting_model"
    assert result["checks"][0]["ok"] is True


def test_page_index_keeps_heading_and_character_count():
    result = make()
    assert result["pages"][1]["page"] == 2
    assert result["pages"][1]["heading"].startswith("第 2 页")
    assert result["pages"][1]["chars"] == len("第 2 页 逾期付款构成违约，按日支付违约金。")


def test_empty_page_is_rejected_and_trailing_separator_is_tolerated():
    with pytest.raises(ValueError, match="第 2 页为空"):
        domain.create({"title": "t", "supplier": "s", "pages": "a\n---\n---\nb", "query": "a"})
    result = domain.create({"title": "t", "supplier": "s", "pages": "a\n---\n", "query": "a"})
    assert result["page_count"] == 1


def test_no_hit_is_kept_as_awaiting_model_draft():
    result = make(query="惩罚性赔偿")
    assert result["hits"] == []
    assert result["status"] == "awaiting_model"
    hit_check = next(item for item in result["checks"] if item["key"] == "hits")
    assert hit_check["ok"] is False
    assert "未命中" in hit_check["detail"]
    route_check = next(item for item in result["checks"] if item["key"] == "model_route")
    assert route_check["ok"] is False


def test_research_preserves_pages_and_recomputes_hits():
    created = make()
    record = {"id": "abc123", "result": created}
    searched = domain.act(record, "search", {"query": "交付"})
    assert searched["status"] == "awaiting_model"
    assert searched["page_count"] == 3
    assert searched["hits"][0]["page"] == 3
    assert searched["hits"][0]["clause_type"] == "交付条款"
    assert searched["terms"] == ["交付"]


def route_payload(findings=None, excluded=None, *, summary="模型选定正式复核页"):
    return {
        "title": "违约条款模型路由",
        "verdict": "needs_review",
        "risk": "high",
        "confidence": 0.86,
        "summary": summary,
        "findings": findings
        if findings is not None
        else [{"page": 2, "finding": "第 2 页违约金需要法务核对"}],
        "excluded": excluded if excluded is not None else [],
        "missing": [],
        "next_action": "人工核对正式复核页",
    }


def reviewed(created, payload=None):
    result = domain.apply_review(
        created,
        domain.validate_model_output("judge", payload or route_payload(), {"id": "abc123", "result": created}),
        provider="byok",
        model="synthetic-model",
        run_id="run-route",
    )
    return {"id": "abc123", "version": 1, "result": result}


def test_memo_requires_model_route_and_is_bounded():
    record = {"id": "abc123", "result": make()}
    with pytest.raises(ValueError, match="模型路由"):
        domain.save_memo(record, {"memo": "第 2 页需要法务复核。"})
    routed = reviewed(make())
    saved = domain.save_memo(routed, {"memo": "  第 2 页需要法务复核。  "})
    assert saved["memo"] == "第 2 页需要法务复核。"
    with pytest.raises(ValueError, match="5000"):
        domain.save_memo(routed, {"memo": "x" * 5001})


def test_model_route_is_written_into_official_record():
    created = make()
    validated = domain.validate_model_output("judge", route_payload(), {"id": "abc123", "result": created})
    routed = domain.apply_review(
        created,
        validated,
        provider="byok",
        model="synthetic-model",
        run_id="run-route",
    )
    assert routed["status"] == "routed"
    assert routed["model_routed"] is True
    assert routed["review"]["findings"][0]["page"] == 2
    assert routed["review"]["findings"][0]["file_id"] == "f1"
    assert routed["review"]["run_id"] == "run-route"
    assert routed["review"]["plan_digest"]
    assert routed["review"]["review_digest"]
    route_check = next(item for item in routed["checks"] if item["key"] == "model_route")
    assert route_check["ok"] is True


def test_model_route_must_explain_all_unselected_candidates():
    created = make(query="付款 违约")
    record = {"id": "abc123", "result": created}
    candidates = {hit["page"] for hit in created["hits"]}
    assert candidates == {1, 2}
    payload = route_payload(
        findings=[{"page": 2, "finding": "违约金条款"}],
        excluded=[{"page": 1, "reason": "只是正常付款周期，没有违约或赔偿表述"}],
    )
    validated = domain.validate_model_output("judge", payload, record)
    assert {item["page"] for item in validated["findings"]} == {2}
    assert {item["page"] for item in validated["excluded"]} == {1}
    with pytest.raises(ValueError, match="覆盖全部候选"):
        domain.validate_model_output(
            "judge",
            route_payload(findings=[{"page": 2, "finding": "违约金"}], excluded=[]),
            record,
        )
    with pytest.raises(ValueError, match="舍弃理由"):
        domain.validate_model_output(
            "judge",
            route_payload(
                findings=[{"page": 2, "finding": "违约金"}],
                excluded=[{"page": 1, "reason": "  "}],
            ),
            record,
        )


def test_no_hit_route_can_explicitly_route_nothing():
    created = make(query="惩罚性赔偿")
    validated = domain.validate_model_output(
        "judge",
        route_payload(findings=[], excluded=[], summary="没有候选命中，不能声称合同不存在该条款"),
        {"id": "abc123", "result": created},
    )
    assert validated["findings"] == []
    assert validated["excluded"] == []
    routed = domain.apply_review(
        created, validated, provider="byok", model="synthetic-model", run_id="run-empty"
    )
    assert routed["status"] == "needs_review"


def test_tools_are_registered_and_page_bounds_are_checked():
    record = {"id": "abc123", "result": make()}
    detail = domain.run_tool(record, "page_detail", {"page": 2})
    assert detail["page"] == 2
    assert detail["hits"][0]["page"] == 2
    with pytest.raises(ValueError, match="未登记"):
        domain.run_tool(record, "delete_everything")
    with pytest.raises(ValueError, match="页码不存在"):
        domain.run_tool(record, "page_detail", {"page": 99})


def test_model_output_validation_rejects_fabricated_pages():
    record = {"id": "abc123", "result": make()}
    valid = {
        "title": "判断",
        "verdict": "needs_review",
        "risk": "high",
        "confidence": 0.8,
        "summary": "第 2 页违约金需要复核",
        "findings": [{"page": 2, "clause_id": "P2", "finding": "第 2 页含违约金", "source_ref": "P2"}],
        "excluded": [],
        "missing": [],
        "next_action": "人工核对",
    }
    assert domain.validate_model_output("judge", valid, record)["findings"][0]["page"] == 2
    invalid = {
        **valid,
        "findings": [{"page": 99, "finding": "不存在", "source_ref": "P99"}],
        "excluded": [],
    }
    with pytest.raises(ValueError, match="不存在的页码"):
        domain.validate_model_output("judge", invalid, record)


def test_pack_context_and_demo_are_end_to_end():
    created = make()
    context = domain.pack_context([{"id": "a", "kind": domain.KIND, "result": created}])
    assert context["total"] == 1
    assert context["pages"] == 3
    assert context["hits"] == 1
    assert context["high_risk"] == 1
    demo = domain.demo()
    assert demo["created"]["hit_count"] == 1
    assert demo["action"]["query"] == "解除 终止"


def _uploads():
    return [
        {"filename": "c:\\fake\\供应商甲.txt", "content": "付款 30 日\n---\n逾期构成违约，支付违约金".encode()},
        {"filename": "供应商甲.txt", "content": "赔偿全部损失，解除合同".encode()},
        {"filename": "扫描件.pdf", "content": b"%PDF-1.7 fake"},
    ]


def test_batch_import_keeps_same_name_identity_and_partial_failure():
    result = domain.create_batch(
        {"title": "批量汇编", "supplier": "供应商甲", "query": "违约 赔偿 解除"}, _uploads()
    )
    assert result["import_mode"] == "batch"
    assert result["status"] == "awaiting_model"
    summary = result["file_summary"]
    assert (summary["total"], summary["parsed"], summary["failed"], summary["pages"]) == (3, 2, 1, 3)
    assert summary["statuses"] == {"parsed": 2, "unsupported": 1}
    assert summary["bytes"] == sum(len(item["content"]) for item in _uploads())
    assert [item["file_id"] for item in result["files"]] == ["f1", "f2", "f3"]
    assert [item["name"] for item in result["files"]] == ["供应商甲.txt", "供应商甲.txt", "扫描件.pdf"]
    assert result["files"][2]["status"] == "unsupported"
    assert result["files"][2]["error"]
    refs = {(hit["file_id"], hit["file_page"], hit["source_ref"]) for hit in result["hits"]}
    assert ("f1", 2, "f1:P2") in refs
    assert ("f2", 1, "f2:P1") in refs
    assert all(hit["file_name"] == "供应商甲.txt" for hit in result["hits"])
    assert result["queued_pages"]["f3"] == []
    assert "retry_b64" not in domain.export_result(result)["files"][2]


def test_batch_decode_error_and_retry_with_replacement():
    uploads = [
        {"filename": "ok.txt", "content": "违约赔偿条款".encode()},
        {"filename": "bad.md", "content": b"\xff\xfe\x00broken"},
    ]
    result = domain.create_batch({"title": "重试汇编", "supplier": "供应商乙", "query": "违约"}, uploads)
    assert result["files"][1]["status"] == "decode_error"
    record = {"id": "batch1", "result": result}
    with pytest.raises(ValueError, match="只有失败文件"):
        domain.retry_file(record, "f1", None)
    fixed = domain.retry_file(record, "f2", {"filename": "bad.md", "content": "补充违约赔偿".encode()})
    assert fixed["file_summary"]["parsed"] == 2
    assert fixed["file_summary"]["failed"] == 0
    assert fixed["files"][1]["sha256"] != result["files"][1]["sha256"]
    assert {hit["file_id"] for hit in fixed["hits"]} == {"f1", "f2"}
    assert "queued_pages" not in domain.export_result(fixed)


def test_batch_limits_and_all_failed_are_rejected():
    with pytest.raises(ValueError, match="最多导入 20"):
        domain.create_batch(
            {"title": "t", "supplier": "s", "query": "x"},
            [{"filename": f"{i}.txt", "content": b"x"} for i in range(21)],
        )
    with pytest.raises(ValueError, match="没有可索引"):
        domain.create_batch(
            {"title": "t", "supplier": "s", "query": "x"},
            [{"filename": "a.pdf", "content": b"x"}, {"filename": "b.docx", "content": b"x"}],
        )
    too_large = domain.create_batch(
        {"title": "t", "supplier": "s", "query": "x"},
        [{"filename": "big.txt", "content": b"x" * 65537}, {"filename": "ok.txt", "content": b"x"}],
    )
    assert too_large["files"][0]["status"] == "too_large"
    assert too_large["files"][1]["status"] == "parsed"
