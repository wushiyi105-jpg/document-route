import re

TITLE = "Document Route"
TAGLINE = "批量处理文档并保留页码级定位，让每条检索结果都能回到原文。"
KIND = "document_set"
FIELDS = [
    {"name": "title", "label": "文档集名称", "type": "text", "required": True, "placeholder": "供应商合同汇编"},
    {"name": "pages", "label": "页面内容（用单独一行 --- 分隔）", "type": "textarea", "required": True, "placeholder": "第一页...\n---\n第二页..."},
    {"name": "query", "label": "检索词", "type": "text", "required": True, "placeholder": "违约"},
]
ACTIONS = [{"value": "search", "label": "重新检索"}]


def _pages(raw):
    pages = [p.strip() for p in str(raw).split("\n---\n") if p.strip()]
    if not pages:
        raise ValueError("至少需要一页内容")
    return pages


def _search(pages, query):
    terms = [t.lower() for t in re.findall(r"[\w\u4e00-\u9fff]+", query) if t.strip()]
    hits = []
    for index, page in enumerate(pages, start=1):
        low = page.lower()
        score = sum(low.count(term) for term in terms)
        if score:
            first = min((low.find(term) for term in terms if low.find(term) >= 0), default=0)
            hits.append({"page": index, "score": score, "snippet": page[max(0, first - 30): first + 90]})
    return sorted(hits, key=lambda x: (-x["score"], x["page"]))


def create(p, existing=None):
    pages = _pages(p.get("pages", ""))
    query = str(p.get("query", "")).strip()
    hits = _search(pages, query)
    return {
        "title": p.get("title", ""),
        "pages": len(pages),
        "pages_content": pages,
        "query": query,
        "hits": hits,
        "status": "indexed",
        "summary": f"{p.get('title', '')}: {len(pages)} 页, {len(hits)} 个命中",
    }


def act(record, action, form):
    if action != "search":
        raise ValueError("未知操作")
    query = str(form.get("note", "")).strip() or record["result"]["query"]
    result = dict(record["result"])
    result["query"] = query
    result["hits"] = _search(record["result"].get("pages_content", []), query)
    result["status"] = "searched"
    result["summary"] = f"{result['title']}: {len(result['hits'])} 个命中"
    return result


def demo():
    created = create({"title": "合同汇编", "pages": "甲方应在 30 日内付款。\n---\n逾期付款构成违约，需支付违约金。", "query": "违约"})
    return {"created": created, "action": created}
