"""Contract-page routing rules: page index, breach-clause hits and source-bound AI."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

TITLE = "Document Route"
TAGLINE = "把供应商合同里的违约条款定位到页码，把判断依据留在同一条记录里。"
VERSION = "0.3.0"
KIND = "document_set"

STATUS_LABEL = {
    "indexed": "已索引",
    "searched": "已重检",
    "needs_review": "待核对",
}

FIELDS = [
    {
        "name": "title",
        "label": "合同汇编名称",
        "type": "text",
        "required": True,
        "placeholder": "2026 年度供应商合同汇编",
    },
    {
        "name": "supplier",
        "label": "供应商",
        "type": "text",
        "required": True,
        "placeholder": "华东仓储服务有限公司",
    },
    {
        "name": "pages",
        "label": "合同页（每页之间用单独一行 --- 分隔）",
        "type": "textarea",
        "required": True,
        "placeholder": "第 1 页：付款周期为 30 日。\n---\n第 2 页：逾期付款构成违约，应支付违约金。",
    },
    {
        "name": "query",
        "label": "要找的条款",
        "type": "text",
        "required": True,
        "placeholder": "违约 赔偿 解除",
    },
]
ACTIONS = [{"value": "search", "label": "按新检索词重检"}]
CAPABILITIES = [
    {"key": "judge", "label": "判断", "hint": "判断命中是否确为违约条款、风险高低与待核实项"},
    {"key": "explain", "label": "解释", "hint": "用页码和原文解释每条命中为什么成立"},
    {"key": "generate", "label": "生成", "hint": "生成可编辑、可保存、可导出的条款定位说明"},
    {"key": "observe", "label": "观察", "hint": "按工具返回结果逐步核对命中页与检索规则"},
]

_ID = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_MAX_PAGES = 120
_MAX_PAGE_CHARS = 20_000
_MAX_TOTAL_CHARS = 400_000
_MAX_TERMS = 12
_MAX_HITS = 80
_MAX_FILES = 20
_MAX_FILE_BYTES = 65_536
_SUPPORTED_EXTENSIONS = {".txt", ".md"}
_BREACH_WORDS = ("违约", "赔偿", "违约金", "损失", "责任")
_TERMINATION_WORDS = ("解除", "终止")
_PAYMENT_WORDS = ("付款", "货款", "账期", "发票", "结算")
_DELIVERY_WORDS = ("交付", "供货", "验收", "发货")


def digest(value: Any) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text(value: Any, label: str, limit: int) -> str:
    text = str(value or "").strip()
    if not 1 <= len(text) <= limit:
        raise ValueError(f"{label}必须在 1 到 {limit} 个字符之间")
    return text


def _page_number(value: Any) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("页码必须是整数") from exc
    if number < 1:
        raise ValueError("页码必须大于 0")
    return number


def _pages(raw: Any) -> list[dict[str, Any]]:
    text = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = re.split(r"(?m)^\s*---\s*$", text)
    while parts and not parts[0].strip():
        parts.pop(0)
    while parts and not parts[-1].strip():
        parts.pop()
    pages: list[dict[str, Any]] = []
    total = 0
    for index, part in enumerate(parts, start=1):
        body = part.strip()
        if not body:
            raise ValueError(f"第 {index} 页为空；请删除多余的分页线或补入正文")
        if len(body) > _MAX_PAGE_CHARS:
            raise ValueError(f"第 {index} 页超过 {_MAX_PAGE_CHARS} 个字符")
        total += len(body)
        if total > _MAX_TOTAL_CHARS:
            raise ValueError(f"全部页面合计超过 {_MAX_TOTAL_CHARS} 个字符")
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        heading = lines[0] if lines else f"第 {index} 页"
        if len(heading) > 80:
            heading = heading[:77] + "…"
        pages.append({"page": index, "heading": heading, "text": body})
    if not pages:
        raise ValueError("至少需要一页合同正文")
    if len(pages) > _MAX_PAGES:
        raise ValueError(f"合同不能超过 {_MAX_PAGES} 页")
    return pages


def _file_pages(text: str, file_id: str, name: str) -> list[dict[str, Any]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    parts = re.split(r"(?m)^\s*---\s*$", normalized)
    while parts and not parts[0].strip():
        parts.pop(0)
    while parts and not parts[-1].strip():
        parts.pop()
    if not parts:
        raise ValueError("文件没有可索引正文")
    pages: list[dict[str, Any]] = []
    total = 0
    for index, part in enumerate(parts, start=1):
        body = part.strip()
        if not body:
            raise ValueError(f"文件内第 {index} 页为空；请删除多余分页线")
        if len(body) > _MAX_PAGE_CHARS:
            raise ValueError(f"文件内第 {index} 页超过 {_MAX_PAGE_CHARS} 个字符")
        total += len(body)
        if total > _MAX_TOTAL_CHARS:
            raise ValueError(f"单个文件合计超过 {_MAX_TOTAL_CHARS} 个字符")
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        heading = lines[0] if lines else f"第 {index} 页"
        if len(heading) > 80:
            heading = heading[:77] + "…"
        pages.append(
            {
                "file_id": file_id,
                "file_name": name,
                "file_page": index,
                "heading": heading,
                "text": body,
            }
        )
    return pages


def _safe_name(value: str) -> str:
    name = PureWindowsPath(PurePosixPath(str(value or "")).name).name.strip()
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    if not name:
        return "未命名文件"
    return name[:120]


def _file_summary(files: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for item in files:
        status = str(item.get("status", "parse_error"))
        counts[status] = counts.get(status, 0) + 1
    return {
        "total": len(files),
        "parsed": counts.get("parsed", 0),
        "failed": sum(value for key, value in counts.items() if key != "parsed"),
        "pages": sum(int(item.get("pages") or 0) for item in files),
        "bytes": sum(int(item.get("bytes") or 0) for item in files),
        "statuses": counts,
    }


def _file_public(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if key not in {"retry_b64", "queued_pages"}}


def _queue_item(
    file_id: str,
    name: str,
    raw: bytes,
    *,
    status: str,
    pages: int = 0,
    error: str = "",
    retry_b64: str = "",
) -> dict[str, Any]:
    return {
        "file_id": file_id,
        "name": name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "status": status,
        "pages": pages,
        "error": error,
        "retryable": status != "parsed",
        "retry_b64": retry_b64,
    }


def _parse_upload(file_id: str, name: str, raw: bytes) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if len(raw) > _MAX_FILE_BYTES:
        item = _queue_item(file_id, name, raw, status="too_large", error=f"文件超过 {_MAX_FILE_BYTES} 字节上限")
        return item, []
    suffix = PurePosixPath(name).suffix.lower()
    if suffix not in _SUPPORTED_EXTENSIONS:
        supported = "、".join(sorted(_SUPPORTED_EXTENSIONS))
        item = _queue_item(
            file_id,
            name,
            raw,
            status="unsupported",
            error=f"不支持的文件类型 {suffix or '(无扩展名)'}；仅支持 {supported}",
        )
        return item, []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        item = _queue_item(file_id, name, raw, status="decode_error", error=f"不是 UTF-8 文本：{exc}")
        return item, []
    try:
        pages = _file_pages(text, file_id, name)
    except ValueError as exc:
        item = _queue_item(file_id, name, raw, status="parse_error", error=str(exc))
        return item, []
    item = _queue_item(
        file_id,
        name,
        raw,
        status="parsed",
        pages=len(pages),
        retry_b64="",
    )
    return item, pages


def _saved_pages(result: dict[str, Any]) -> list[dict[str, Any]]:
    metas = result.get("page_files", [])
    pages: list[dict[str, Any]] = []
    for index, text in enumerate(result.get("pages_content", []), start=1):
        meta = metas[index - 1] if index - 1 < len(metas) else {}
        pages.append(
            {
                "page": index,
                "file_id": str(meta.get("file_id", "f1")),
                "file_name": str(meta.get("file_name", "粘贴正文")),
                "file_page": int(meta.get("file_page", index)),
                "heading": str(meta.get("heading") or f"第 {index} 页"),
                "text": str(text),
            }
        )
    return pages


def _terms(query: Any) -> list[str]:
    text = str(query or "").strip()
    if not 1 <= len(text) <= 200:
        raise ValueError("检索词必须在 1 到 200 个字符之间")
    terms: list[str] = []
    for raw in re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]{2,}", text.lower()):
        term = raw.strip()
        if term and term not in terms:
            terms.append(term)
    if not terms:
        raise ValueError("检索词至少需要一个中文词或英文单词")
    if len(terms) > _MAX_TERMS:
        raise ValueError(f"检索词不能超过 {_MAX_TERMS} 个")
    return terms


def _clause_type(text: str) -> str:
    if any(word in text for word in _BREACH_WORDS):
        return "违约责任"
    if any(word in text for word in _TERMINATION_WORDS):
        return "合同解除"
    if any(word in text for word in _PAYMENT_WORDS):
        return "付款条款"
    if any(word in text for word in _DELIVERY_WORDS):
        return "交付条款"
    return "相关条款"


def _risk(text: str) -> str:
    if any(word in text for word in ("违约金", "解除合同", "全部损失", "连带", "无限", "双倍")):
        return "high"
    if any(word in text for word in ("赔偿", "逾期", "违约", "滞纳")):
        return "medium"
    return "low"


def _snippet(text: str, positions: list[int], width: int = 150) -> str:
    start = max(0, (min(positions) if positions else 0) - 36)
    end = min(len(text), start + width)
    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet += "…"
    return snippet


def _search(pages: list[dict[str, Any]], terms: list[str]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for page in pages:
        low = str(page["text"]).lower()
        matched: list[dict[str, Any]] = []
        positions: list[int] = []
        score = 0
        for term in terms:
            count = low.count(term)
            if count:
                matched.append({"term": term, "count": count})
                score += count
                positions.append(low.find(term))
        if not matched:
            continue
        text = str(page["text"])
        clause_type = _clause_type(text)
        risk = _risk(text)
        confidence = 0.55 + min(score, 4) * 0.08
        if clause_type != "相关条款":
            confidence += 0.12
        if risk == "high":
            confidence += 0.05
        hits.append(
            {
                "clause_id": f"{page.get('file_id', 'f1')}-P{page.get('file_page', page['page'])}",
                "page": page["page"],
                "file_id": page.get("file_id", "f1"),
                "file_name": page.get("file_name", "粘贴正文"),
                "file_page": int(page.get("file_page", page["page"])),
                "heading": page["heading"],
                "clause_type": clause_type,
                "risk": risk,
                "score": score,
                "confidence": round(min(0.97, confidence), 2),
                "matched_terms": matched,
                "snippet": _snippet(text, positions),
                "source_ref": f"{page.get('file_id', 'f1')}:P{page.get('file_page', page['page'])}",
            }
        )
    hits.sort(key=lambda item: (-int(item["score"]), int(item["page"])))
    return hits[:_MAX_HITS]


def _page_index(pages: list[dict[str, Any]], terms: list[str]) -> list[dict[str, Any]]:
    index: list[dict[str, Any]] = []
    for page in pages:
        low = str(page["text"]).lower()
        index.append(
            {
                "page": page["page"],
                "file_id": page.get("file_id", "f1"),
                "file_name": page.get("file_name", "粘贴正文"),
                "file_page": int(page.get("file_page", page["page"])),
                "heading": page["heading"],
                "chars": len(str(page["text"])),
                "matched_terms": [term for term in terms if term in low],
                "breach_terms": [word for word in _BREACH_WORDS if word in str(page["text"])],
            }
        )
    return index


def _checks(result: dict[str, Any]) -> list[dict[str, Any]]:
    hits = result.get("hits", [])
    pages = result.get("pages", [])
    page_numbers = {int(item["page"]) for item in pages}
    return [
        {
            "key": "page_index",
            "label": "每页可回到原文",
            "ok": all(int(item.get("page", 0)) in page_numbers for item in hits),
            "detail": f"{len(pages)} 页建立索引",
        },
        {
            "key": "files",
            "label": "每个文件可追溯",
            "ok": bool(result.get("files")) and all(item.get("status") == "parsed" for item in result.get("files", [])),
            "detail": f"{result.get('file_summary', {}).get('parsed', 0)}/{result.get('file_summary', {}).get('total', 0)} 个文件已解析",
        },
        {
            "key": "hits",
            "label": "命中条款",
            "ok": bool(hits),
            "detail": f"{len(hits)} 条命中" if hits else "未命中，建议换词或补页",
        },
        {
            "key": "risk",
            "label": "高风险提示",
            "ok": not any(item.get("risk") == "high" for item in hits),
            "detail": f"{sum(1 for item in hits if item.get('risk') == 'high')} 条高风险",
        },
    ]


def _result(
    title: str,
    supplier: str,
    query: str,
    terms: list[str],
    pages: list[dict[str, Any]],
    hits: list[dict[str, Any]],
    *,
    status: str = "indexed",
    memo: str = "",
    files: list[dict[str, Any]] | None = None,
    import_mode: str = "paste",
) -> dict[str, Any]:
    page_files = [
        {
            "page": page["page"],
            "file_id": page.get("file_id", "f1"),
            "file_name": page.get("file_name", "粘贴正文"),
            "file_page": int(page.get("file_page", page["page"])),
            "heading": page["heading"],
        }
        for page in pages
    ]
    queue = files or [
        {
            "file_id": "f1",
            "name": "粘贴正文",
            "bytes": len("\n".join(page["text"] for page in pages).encode("utf-8")),
            "sha256": digest([page["text"] for page in pages]),
            "status": "parsed",
            "pages": len(pages),
            "error": "",
            "retryable": False,
        }
    ]
    summary = _file_summary(queue)
    result: dict[str, Any] = {
        "title": title,
        "supplier": supplier,
        "query": query,
        "terms": terms,
        "page_count": len(pages),
        "pages": _page_index(pages, terms),
        "pages_content": [page["text"] for page in pages],
        "page_files": page_files,
        "files": queue,
        "file_summary": summary,
        "import_mode": import_mode,
        "hits": hits,
        "hit_count": len(hits),
        "status": status,
        "summary": f"{title}: {summary['total']} 个文件 / {len(pages)} 页，{len(hits)} 条条款线索",
        "memo": memo,
    }
    result["checks"] = _checks(result)
    return result


def create(payload: dict[str, Any], existing: Any = None) -> dict[str, Any]:
    del existing
    title = _text(payload.get("title", ""), "汇编名称", 120)
    supplier = _text(payload.get("supplier", ""), "供应商", 120)
    query = _text(payload.get("query", ""), "检索词", 200)
    terms = _terms(query)
    pages = _pages(payload.get("pages", ""))
    for index, page in enumerate(pages, start=1):
        page["file_id"] = "f1"
        page["file_name"] = "粘贴正文"
        page["file_page"] = index
    hits = _search(pages, terms)
    return _result(title, supplier, query, terms, pages, hits, status="indexed" if hits else "needs_review")


def create_batch(payload: dict[str, Any], uploads: list[dict[str, Any]]) -> dict[str, Any]:
    title = _text(payload.get("title", ""), "汇编名称", 120)
    supplier = _text(payload.get("supplier", ""), "供应商", 120)
    query = _text(payload.get("query", ""), "检索词", 200)
    terms = _terms(query)
    if not uploads:
        raise ValueError("请选择至少一个 .txt 或 .md 文件")
    if len(uploads) > _MAX_FILES:
        raise ValueError(f"一次最多导入 {_MAX_FILES} 个文件")
    files: list[dict[str, Any]] = []
    queued: dict[str, list[dict[str, Any]]] = {}
    pages: list[dict[str, Any]] = []
    for index, upload in enumerate(uploads, start=1):
        file_id = f"f{index}"
        name = _safe_name(str(upload.get("filename") or ""))
        raw = upload.get("content")
        if not isinstance(raw, bytes):
            raw = bytes(raw or b"")
        item, file_pages = _parse_upload(file_id, name, raw)
        if item["status"] != "parsed" and len(raw) <= _MAX_FILE_BYTES:
            item["retry_b64"] = base64.b64encode(raw).decode("ascii")
        files.append(item)
        queued[file_id] = file_pages
        for page in file_pages:
            pages.append(
                {
                    **page,
                    "page": len(pages) + 1,
                }
            )
    if not pages:
        raise ValueError("没有可索引的文件；请修正失败文件后重试")
    hits = _search(pages, terms)
    failed = any(item["status"] != "parsed" for item in files)
    result = _result(
        title,
        supplier,
        query,
        terms,
        pages,
        hits,
        status="needs_review" if failed or not hits else "indexed",
        files=files,
        import_mode="batch",
    )
    result["queued_pages"] = queued
    return result


def retry_file(
    record: dict[str, Any],
    file_id: str,
    replacement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = record["result"]
    files = [dict(item) for item in result.get("files", [])]
    target = next((item for item in files if item.get("file_id") == file_id), None)
    if target is None:
        raise ValueError(f"文件不存在：{file_id}")
    if target.get("status") == "parsed":
        raise ValueError("只有失败文件可以重试；成功文件不会重复导入")
    if replacement is not None:
        raw = replacement.get("content")
        if not isinstance(raw, bytes):
            raw = bytes(raw or b"")
        name = _safe_name(str(replacement.get("filename") or target.get("name", "")))
    else:
        raw = base64.b64decode(target.get("retry_b64") or "")
        name = str(target.get("name", "未命名文件"))
    if not raw:
        raise ValueError("没有可重试的文件内容；请重新选择文件")
    parsed, pages = _parse_upload(file_id, name, raw)
    if parsed["status"] != "parsed":
        target.update({key: value for key, value in parsed.items() if key != "retry_b64"})
        target["retry_b64"] = base64.b64encode(raw).decode("ascii") if len(raw) <= _MAX_FILE_BYTES else ""
        result["files"] = files
        result["file_summary"] = _file_summary(files)
        result["checks"] = _checks(result)
        result["status"] = "needs_review"
        result["summary"] = (
            f"{result.get('title')}: {result['file_summary']['total']} 个文件 / "
            f"{int(result.get('page_count') or 0)} 页，{len(result.get('hits', []))} 条条款线索"
        )
        return result
    target.update(
        {
            "name": name,
            "bytes": parsed["bytes"],
            "sha256": parsed["sha256"],
            "status": "parsed",
            "pages": len(pages),
            "error": "",
            "retryable": False,
            "retry_b64": "",
        }
    )
    queued = {key: [dict(page) for page in value] for key, value in result.get("queued_pages", {}).items()}
    queued[file_id] = pages
    all_pages: list[dict[str, Any]] = []
    for item in files:
        if item.get("status") != "parsed":
            continue
        for page in queued.get(str(item["file_id"]), []):
            all_pages.append({**page, "page": len(all_pages) + 1})
    terms = _terms(result.get("query", ""))
    hits = _search(all_pages, terms)
    updated = _result(
        str(result.get("title", "")),
        str(result.get("supplier", "")),
        str(result.get("query", "")),
        terms,
        all_pages,
        hits,
        status="searched" if hits else "needs_review",
        memo=str(result.get("memo", "")),
        files=files,
        import_mode=str(result.get("import_mode", "batch")),
    )
    updated["queued_pages"] = queued
    return updated


def act(record: dict[str, Any], action: str, form: dict[str, Any]) -> dict[str, Any]:
    if action != "search":
        raise ValueError("未知操作")
    query = str(form.get("query") or form.get("note") or record["result"].get("query", "")).strip()
    terms = _terms(query)
    results = record["result"]
    pages = _saved_pages(results)
    hits = _search(pages, terms)
    updated = _result(
        str(results.get("title", "")),
        str(results.get("supplier", "")),
        query,
        terms,
        pages,
        hits,
        status="searched" if hits else "needs_review",
        memo=str(results.get("memo", "")),
        files=[dict(item) for item in results.get("files", [])],
        import_mode=str(results.get("import_mode", "paste")),
    )
    updated["queued_pages"] = results.get("queued_pages", {})
    return updated


def save_memo(record: dict[str, Any], form: dict[str, Any]) -> dict[str, Any]:
    memo = str(form.get("memo", "")).strip()
    if len(memo) > 5_000:
        raise ValueError("定位说明不能超过 5000 个字符")
    result = dict(record["result"])
    result["memo"] = memo
    return result


def export_result(result: dict[str, Any]) -> dict[str, Any]:
    clean = json.loads(json.dumps(result, ensure_ascii=False))
    clean.pop("queued_pages", None)
    clean["files"] = [_file_public(item) for item in clean.get("files", [])]
    return clean


def snapshot(result: dict[str, Any]) -> dict[str, Any]:
    pages_content = result.get("pages_content", [])
    return {
        "title": result.get("title"),
        "supplier": result.get("supplier"),
        "query": result.get("query"),
        "terms": result.get("terms", []),
        "page_count": result.get("page_count"),
        "pages": result.get("pages", []),
        "pages_content": pages_content,
        "page_files": result.get("page_files", []),
        "files": [_file_public(item) for item in result.get("files", [])],
        "file_summary": result.get("file_summary", {}),
        "import_mode": result.get("import_mode", "paste"),
        "page_digest": digest(pages_content),
        "hits": result.get("hits", []),
        "hit_count": result.get("hit_count"),
        "status": result.get("status"),
        "checks": result.get("checks", []),
        "memo": result.get("memo", ""),
    }


def pack_context(records: list[dict[str, Any]]) -> dict[str, Any]:
    items = [item for item in records if item.get("kind", KIND) == KIND]
    pages = sum(int(item.get("result", {}).get("page_count") or 0) for item in items)
    hits = sum(int(item.get("result", {}).get("hit_count") or 0) for item in items)
    files = sum(int(item.get("result", {}).get("file_summary", {}).get("total") or 0) for item in items)
    failed_files = sum(
        int(item.get("result", {}).get("file_summary", {}).get("failed") or 0) for item in items
    )
    high = sum(
        1
        for item in items
        for hit in item.get("result", {}).get("hits", [])
        if hit.get("risk") == "high"
    )
    statuses: dict[str, int] = {}
    for item in items:
        status = str(item.get("result", {}).get("status", "indexed"))
        statuses[status] = statuses.get(status, 0) + 1
    return {
        "total": len(items),
        "pages": pages,
        "files": files,
        "failed_files": failed_files,
        "hits": hits,
        "high_risk": high,
        "statuses": statuses,
        "recent": [
            {
                "id": item["id"],
                "title": item.get("result", {}).get("title"),
                "supplier": item.get("result", {}).get("supplier"),
                "status": item.get("result", {}).get("status"),
                "page_count": item.get("result", {}).get("page_count"),
                "hit_count": item.get("result", {}).get("hit_count"),
                "high_risk": sum(
                    1 for hit in item.get("result", {}).get("hits", []) if hit.get("risk") == "high"
                ),
            }
            for item in sorted(items, key=lambda value: str(value.get("created_at", "")), reverse=True)[:6]
        ],
    }


def model_context(record: dict[str, Any], records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    result = record["result"]
    hits = result.get("hits", [])
    wanted = {int(item["page"]) for item in hits[:20]}
    if not wanted:
        wanted = {1, 2, 3}
    page_texts = []
    metas = result.get("page_files", [])
    for index, text in enumerate(result.get("pages_content", []), start=1):
        if index in wanted or len(result.get("pages_content", [])) <= 8:
            meta = metas[index - 1] if index - 1 < len(metas) else {}
            page_texts.append(
                {
                    "page": index,
                    "file_id": meta.get("file_id", "f1"),
                    "file_name": meta.get("file_name", "粘贴正文"),
                    "file_page": meta.get("file_page", index),
                    "text": str(text)[:6000],
                }
            )
    return {
        "record": {
            "id": record.get("id"),
            "version": record.get("version", 0),
            "title": result.get("title"),
            "supplier": result.get("supplier"),
            "query": result.get("query"),
            "terms": result.get("terms", []),
            "page_count": result.get("page_count"),
            "pages": result.get("pages", []),
            "files": [_file_public(item) for item in result.get("files", [])],
            "file_summary": result.get("file_summary", {}),
            "import_mode": result.get("import_mode", "paste"),
            "hits": hits,
            "checks": result.get("checks", []),
            "memo": result.get("memo", ""),
        },
        "page_texts": page_texts,
        "context": pack_context(records or [record]),
    }


def _hit_label(hit: dict[str, Any]) -> str:
    return f"{hit.get('file_name', '粘贴正文')} · 第 {hit.get('file_page', hit.get('page'))} 页"


def local_output(capability: str, record: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    result = record["result"]
    hits = result.get("hits", [])
    high = [hit for hit in hits if hit.get("risk") == "high"]
    context = pack_context(records)
    if capability == "judge":
        if not hits:
            verdict, risk = "blocked", "high"
        elif high:
            verdict, risk = "needs_review", "high"
        elif any(hit.get("risk") == "medium" for hit in hits):
            verdict, risk = "needs_review", "medium"
        else:
            verdict, risk = "usable", "low"
        findings = [
            {
                "page": int(hit["page"]),
                "file_id": hit.get("file_id"),
                "file_name": hit.get("file_name"),
                "file_page": int(hit.get("file_page", hit["page"])),
                "clause_id": str(hit.get("clause_id", f"P{hit['page']}")),
                "finding": f"{_hit_label(hit)}命中 {'、'.join(item['term'] for item in hit.get('matched_terms', []))}，归类为{hit.get('clause_type')}，风险 {hit.get('risk')}。",
                "source_ref": str(hit.get("source_ref", f"P{hit['page']}")),
            }
            for hit in hits[:8]
        ]
        missing = []
        if not hits:
            missing.append("没有命中任何检索词，需换词、补页或确认合同是否包含违约责任。")
        if int(result.get("page_count") or 0) > 20 and len(hits) < 3:
            missing.append("长篇汇编只命中少量页，建议抽检未命中的付款、交付和解除条款。")
        return {
            "title": "违约条款判断",
            "verdict": verdict,
            "risk": risk,
            "confidence": 0.82 if hits else 0.62,
            "findings": findings,
            "missing": missing,
            "next_action": "先核对高风险页的原文与相邻页，再由业务或法务确认处理口径。",
            "body": f"共 {int(result.get('page_count') or 0)} 页、{result.get('file_summary', {}).get('total', 0)} 个文件，命中 {len(hits)} 条，高风险 {len(high)} 条。",
        }
    if capability == "explain":
        lines = [
            f"《{result.get('title')}》（{result.get('supplier')}）按检索词 {'、'.join(result.get('terms', []))} 建立页级索引。",
            f"当前 {result.get('file_summary', {}).get('total', 0)} 个文件、{int(result.get('page_count') or 0)} 页，命中 {len(hits)} 条；风险分布：高 {len(high)}、中 {sum(1 for hit in hits if hit.get('risk') == 'medium')}、低 {sum(1 for hit in hits if hit.get('risk') == 'low')}。",
        ]
        for hit in hits[:8]:
            lines.append(
                f"{_hit_label(hit)}（{hit.get('heading')}）命中 {'、'.join(item['term'] for item in hit.get('matched_terms', []))}，归类为{hit.get('clause_type')}；原文片段：{hit.get('snippet')}"
            )
        if not hits:
            lines.append("没有页面命中该组检索词，当前结论只能说明“未检索到”，不能说明合同不存在相关条款。")
        lines.append(f"当前工作区共有 {context['total']} 个汇编、{context['hits']} 条命中，判断只针对本条记录的页码和原文。")
        return {
            "title": "为什么这些页被定位",
            "body": "\n".join(lines),
            "citations": sorted({int(hit["page"]) for hit in hits})[:20],
            "uncertainties": [
                "页码来自各文件内用户粘贴或文本分页的页序，未与原始 PDF 的打印页码或 OCR 结果做自动对齐。",
                "不支持的文件只会进入失败队列，不会被伪造成已索引页面。",
                "关键词命中不等于法律结论，仍需人工阅读上下文。",
            ],
        }
    if capability == "generate":
        lines = [f"# {result.get('title')} · 违约条款定位说明", ""]
        lines.append(f"- 供应商：{result.get('supplier')}")
        lines.append(f"- 检索词：{'、'.join(result.get('terms', []))}")
        lines.append(f"- 范围：{result.get('file_summary', {}).get('total', 0)} 个文件、{int(result.get('page_count') or 0)} 页，命中 {len(hits)} 条")
        lines.append("")
        lines.append("## 命中清单")
        if hits:
            for hit in hits[:20]:
                lines.append(
                    f"- [{hit.get('source_ref')}] {_hit_label(hit)} · {hit.get('clause_type')} · 风险 {hit.get('risk')}：{hit.get('snippet')}"
                )
        else:
            lines.append("- 当前检索词未命中，建议补充“违约、赔偿、解除、逾期”等词后重检。")
        lines.append("")
        lines.append("## 复核建议")
        lines.append("1. 先打开高风险页，核对违约金比例、赔偿范围和解除条件。")
        lines.append("2. 再抽检未命中的付款、交付页，确认是否存在间接违约表述。")
        suggestions = [
            {
                "page": int(hit["page"]),
                "file_id": hit.get("file_id"),
                "file_name": hit.get("file_name"),
                "file_page": int(hit.get("file_page", hit["page"])),
                "text": f"核对 {_hit_label(hit)} {hit.get('clause_type')} 的完整上下文与金额/期限。",
            }
            for hit in (high or hits)[:8]
        ]
        if not suggestions:
            suggestions.append({"page": 1, "text": "补充检索词或上传完整合同页后重新生成。"})
        return {
            "title": "违约条款定位说明",
            "body": "\n".join(lines),
            "suggestions": suggestions,
            "editable": True,
        }
    raise ValueError("未知模型能力")


TOOL_SPECS = [
    {"name": "list_hits", "description": "列出当前汇编的命中文件、文件内页、汇编页、条款类型与风险", "args": {}},
    {"name": "page_detail", "description": "读取某一汇编页的文件身份、标题、原文和该页命中", "args": {"page": "integer"}},
    {"name": "search_policy", "description": "读取检索词、文件队列摘要、页级索引和命中规则", "args": {}},
    {"name": "finish", "description": "结束观察并给出可核对结论", "args": {}},
]


def _page_by_number(result: dict[str, Any], page: int) -> dict[str, Any]:
    for index, text in enumerate(result.get("pages_content", []), start=1):
        if index == page:
            heading = f"第 {page} 页"
            for item in result.get("pages", []):
                if int(item.get("page", 0)) == page:
                    heading = str(item.get("heading", heading))
                    return {
                        "page": page,
                        "file_id": item.get("file_id", "f1"),
                        "file_name": item.get("file_name", "粘贴正文"),
                        "file_page": int(item.get("file_page", page)),
                        "heading": heading,
                        "text": str(text),
                    }
            return {"page": page, "file_id": "f1", "file_name": "粘贴正文", "file_page": page, "heading": heading, "text": str(text)}
    raise ValueError(f"页码不存在：{page}")


def run_tool(record: dict[str, Any], tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    args = args or {}
    result = record["result"]
    if tool == "list_hits":
        return {
            "tool": tool,
            "count": len(result.get("hits", [])),
            "hits": [
                {
                    "page": hit.get("page"),
                    "file_id": hit.get("file_id"),
                    "file_name": hit.get("file_name"),
                    "file_page": hit.get("file_page"),
                    "clause_id": hit.get("clause_id"),
                    "clause_type": hit.get("clause_type"),
                    "risk": hit.get("risk"),
                    "source_ref": hit.get("source_ref"),
                }
                for hit in result.get("hits", [])[:20]
            ],
        }
    if tool == "page_detail":
        page = _page_number(args.get("page"))
        detail = _page_by_number(result, page)
        detail["hits"] = [hit for hit in result.get("hits", []) if int(hit.get("page", 0)) == page]
        return {"tool": tool, **detail}
    if tool == "search_policy":
        return {
            "tool": tool,
            "terms": result.get("terms", []),
            "files": [_file_public(item) for item in result.get("files", [])],
            "file_summary": result.get("file_summary", {}),
            "rules": [
                "检索词按中文词组或英文单词匹配，至少一个词命中才进入结果。",
                "命中必须保留文件身份、文件内页码、汇编页序、原文片段和来源引用。",
                "检索命中可以回到正确文件与文件内页码；失败文件不会被伪造成已索引。",
                "违约责任、合同解除、付款、交付按页面关键词归类。",
                "命中不等于法律结论，高风险页必须人工核对原文。",
                "观察只读取已保存的页码和原文，不新增外发资料。",
            ],
        }
    if tool == "finish":
        high = sum(1 for hit in result.get("hits", []) if hit.get("risk") == "high")
        return {
            "tool": tool,
            "summary": f"{result.get('file_summary', {}).get('total', 0)} 个文件 / {int(result.get('page_count') or 0)} 页，{len(result.get('hits', []))} 条命中，{high} 条高风险。",
            "status": "needs_attention" if high or not result.get("hits") else "healthy",
        }
    raise ValueError(f"未登记的工具：{tool}")


def local_observe(record: dict[str, Any]) -> dict[str, Any]:
    steps = []
    first = run_tool(record, "list_hits")
    steps.append({"tool": "list_hits", "args": {}, "result": first, "reason": "先确认当前命中与页码"})
    if first["count"]:
        page = first["hits"][0]["page"]
        detail = run_tool(record, "page_detail", {"page": page})
        steps.append(
            {
                "tool": "page_detail",
                "args": {"page": page},
                "result": detail,
                "reason": "按 list_hits 的实际结果读取首个命中页原文",
            }
        )
        branch = "hits"
    else:
        branch = "clean"
    policy = run_tool(record, "search_policy")
    steps.append({"tool": "search_policy", "args": {}, "result": policy, "reason": "核对检索与页码规则"})
    finish = run_tool(record, "finish")
    steps.append({"tool": "finish", "args": {}, "result": finish, "reason": "已获得足够信息，结束观察"})
    return {
        "title": "观察结论",
        "branch": branch,
        "summary": finish["summary"],
        "steps": steps,
        "status": finish["status"],
    }


def _valid_pages(record: dict[str, Any]) -> set[int]:
    return {int(item.get("page", 0)) for item in record["result"].get("pages", [])}


def _page_meta(record: dict[str, Any], page: int) -> dict[str, Any]:
    for item in record["result"].get("pages", []):
        if int(item.get("page", 0)) == page:
            return {
                "file_id": item.get("file_id", "f1"),
                "file_name": item.get("file_name", "粘贴正文"),
                "file_page": int(item.get("file_page", page)),
            }
    return {"file_id": "f1", "file_name": "粘贴正文", "file_page": page}


def validate_model_output(capability: str, payload: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    pages = _valid_pages(record)
    title = str(payload.get("title") or "").strip()[:120]
    if capability == "judge":
        verdict = str(payload.get("verdict", "")).strip()
        risk = str(payload.get("risk", "")).strip()
        if verdict not in {"usable", "needs_review", "blocked"}:
            raise ValueError("判断结果 verdict 不在允许范围")
        if risk not in {"low", "medium", "high"}:
            raise ValueError("判断结果 risk 不在允许范围")
        try:
            confidence = float(payload.get("confidence", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("判断结果 confidence 不是数字") from exc
        findings = payload.get("findings", [])
        if not isinstance(findings, list) or len(findings) > 10:
            raise ValueError("判断结果 findings 必须是至多 10 条的数组")
        clean_findings = []
        for item in findings:
            if not isinstance(item, dict):
                raise ValueError("判断结果 finding 必须是对象")
            page = _page_number(item.get("page"))
            if page not in pages:
                raise ValueError(f"判断结果引用了不存在的页码：{page}")
            clean_findings.append(
                {
                    "page": page,
                    **_page_meta(record, page),
                    "clause_id": str(item.get("clause_id", f"P{page}"))[:32],
                    "finding": _text(item.get("finding", ""), "判断说明", 500),
                    "source_ref": str(item.get("source_ref", f"P{page}"))[:32],
                }
            )
        missing = payload.get("missing", [])
        if not isinstance(missing, list) or not all(isinstance(item, str) for item in missing):
            raise ValueError("判断结果 missing 必须是字符串数组")
        return {
            "title": title or "违约条款判断",
            "verdict": verdict,
            "risk": risk,
            "confidence": round(max(0.0, min(1.0, confidence)), 2),
            "findings": clean_findings,
            "missing": missing[:10],
            "next_action": str(payload.get("next_action", ""))[:500],
            "body": str(payload.get("body", ""))[:1000],
        }
    if capability == "explain":
        body = _text(payload.get("body", ""), "解释正文", 4000)
        citations = payload.get("citations", [])
        if not isinstance(citations, list):
            raise ValueError("解释结果 citations 必须是数组")
        clean_citations = []
        for value in citations[:20]:
            page = _page_number(value)
            if page not in pages:
                raise ValueError(f"解释结果引用了不存在的页码：{page}")
            clean_citations.append(page)
        uncertainties = payload.get("uncertainties", [])
        if not isinstance(uncertainties, list) or not all(isinstance(item, str) for item in uncertainties):
            raise ValueError("解释结果 uncertainties 必须是字符串数组")
        return {
            "title": title or "为什么这些页被定位",
            "body": body,
            "citations": clean_citations,
            "uncertainties": uncertainties[:10],
        }
    if capability == "generate":
        body = _text(payload.get("body", ""), "生成正文", 8000)
        suggestions = payload.get("suggestions", [])
        if not isinstance(suggestions, list) or len(suggestions) > 10:
            raise ValueError("生成结果 suggestions 必须是至多 10 条的数组")
        clean_suggestions = []
        for item in suggestions:
            if not isinstance(item, dict):
                raise ValueError("生成结果 suggestion 必须是对象")
            page = _page_number(item.get("page"))
            if page not in pages:
                raise ValueError(f"生成结果引用了不存在的页码：{page}")
            clean_suggestions.append(
                {"page": page, **_page_meta(record, page), "text": _text(item.get("text", ""), "建议", 500)}
            )
        return {
            "title": title or "违约条款定位说明",
            "body": body,
            "suggestions": clean_suggestions,
            "editable": True,
        }
    raise ValueError("未知模型能力")


def demo() -> dict[str, Any]:
    created = create(
        {
            "title": "供应商合同汇编",
            "supplier": "华东仓储",
            "pages": "第一条 付款周期为 30 日。\n---\n第二条 逾期付款构成违约，按日支付违约金。\n---\n第三条 交付地点为上海仓。",
            "query": "违约 赔偿",
        }
    )
    return {
        "created": created,
        "action": act({"result": created}, "search", {"query": "解除 终止"}),
        "judge": local_output("judge", {"id": "demo", "result": created}, [{"id": "demo", "result": created}]),
    }
