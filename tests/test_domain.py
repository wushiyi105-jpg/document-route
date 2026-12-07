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
    assert hit["source_ref"] == "P2"
    assert hit["clause_type"] == "违约责任"
    assert hit["risk"] == "high"
    assert hit["confidence"] == 0.88
    assert "违约金" in hit["snippet"]
    assert result["status"] == "indexed"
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


def test_no_hit_is_explicitly_needs_review():
    result = make(query="惩罚性赔偿")
    assert result["hits"] == []
    assert result["status"] == "needs_review"
    assert result["checks"][1]["ok"] is False
    assert "未命中" in result["checks"][1]["detail"]


def test_research_preserves_pages_and_recomputes_hits():
    created = make()
    record = {"id": "abc123", "result": created}
    searched = domain.act(record, "search", {"query": "交付"})
    assert searched["status"] == "searched"
    assert searched["page_count"] == 3
    assert searched["hits"][0]["page"] == 3
    assert searched["hits"][0]["clause_type"] == "交付条款"
    assert searched["terms"] == ["交付"]


def test_memo_is_bounded_and_saved():
    record = {"id": "abc123", "result": make()}
    saved = domain.save_memo(record, {"memo": "  第 2 页需要法务复核。  "})
    assert saved["memo"] == "第 2 页需要法务复核。"
    with pytest.raises(ValueError, match="5000"):
        domain.save_memo(record, {"memo": "x" * 5001})


def test_local_capabilities_use_real_pages():
    created = make()
    record = {"id": "abc123", "result": created}
    judge = domain.local_output("judge", record, [record])
    assert judge["verdict"] == "needs_review"
    assert judge["risk"] == "high"
    assert judge["findings"][0]["page"] == 2
    explain = domain.local_output("explain", record, [record])
    assert explain["citations"] == [2]
    assert "第 2 页" in explain["body"]
    generated = domain.local_output("generate", record, [record])
    assert generated["editable"] is True
    assert "[P2]" in generated["body"]
    assert generated["suggestions"][0]["page"] == 2


def test_local_capabilities_on_no_hit_record_are_honest():
    created = make(query="惩罚性赔偿")
    record = {"id": "abc123", "result": created}
    judge = domain.local_output("judge", record, [record])
    assert judge["verdict"] == "blocked"
    assert judge["risk"] == "high"
    assert judge["findings"] == []
    assert judge["missing"]
    explain = domain.local_output("explain", record, [record])
    assert explain["citations"] == []
    assert "不能说明合同不存在" in explain["body"]


def test_local_observe_branches_on_tool_results():
    created = make()
    dirty = domain.local_observe({"id": "abc123", "result": created})
    assert dirty["branch"] == "hits"
    assert [step["tool"] for step in dirty["steps"]] == ["list_hits", "page_detail", "search_policy", "finish"]
    clean = make(query="惩罚性赔偿")
    observed = domain.local_observe({"id": "def456", "result": clean})
    assert observed["branch"] == "clean"
    assert [step["tool"] for step in observed["steps"]] == ["list_hits", "search_policy", "finish"]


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
        "findings": [{"page": 2, "clause_id": "P2", "finding": "第 2 页含违约金", "source_ref": "P2"}],
        "missing": [],
        "next_action": "人工核对",
    }
    assert domain.validate_model_output("judge", valid, record)["findings"][0]["page"] == 2
    invalid = {**valid, "findings": [{"page": 99, "finding": "不存在", "source_ref": "P99"}]}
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
