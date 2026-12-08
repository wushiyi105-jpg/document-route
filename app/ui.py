"""Server-rendered, dependency-free multi-page workbench for contract page routing."""

from __future__ import annotations

import html
import json
from typing import Any

from app import domain

CSS = """
:root{--ink:#182330;--muted:#5f6d7a;--paper:#f5f2ea;--card:#fffdf8;--line:#d8d2c4;
--navy:#173a56;--navy-soft:#dbe7ef;--stamp:#963a2f;--stamp-soft:#f6e2dc;--gold:#a87825;
--gold-soft:#f3e8cc;--green:#28634b;--green-soft:#dcece3}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:linear-gradient(180deg,#faf7ef 0,#f1eee4 100%);color:var(--ink);
font:15px/1.68 "Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;min-width:320px}
a{color:var(--navy);text-underline-offset:3px}
a:focus-visible,button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{
outline:3px solid #c07a2f;outline-offset:2px}
.wrap{width:min(1200px,calc(100% - 40px));margin:0 auto}
header.top{position:sticky;top:0;z-index:10;background:rgba(250,247,239,.95);border-bottom:1px solid var(--line);backdrop-filter:blur(10px)}
.top-inner{display:flex;align-items:center;gap:22px;padding:12px 0;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;letter-spacing:.2px;text-decoration:none;color:var(--ink)}
.brand-mark{width:36px;height:36px;border-radius:10px;background:var(--navy);color:#fff;display:grid;place-items:center;font-size:17px}
nav{display:flex;gap:14px;flex-wrap:wrap;margin-left:auto}
nav a{text-decoration:none;color:var(--muted);font-size:14px}
nav a:hover{color:var(--navy)}
main{padding:30px 0 64px}
.hero{display:grid;grid-template-columns:1.35fr .9fr;gap:34px;align-items:center;padding:46px 0 34px}
.eyebrow{text-transform:uppercase;letter-spacing:.16em;font-size:12px;color:var(--stamp);font-weight:800}
h1{font-size:clamp(34px,5vw,58px);line-height:1.1;margin:10px 0 18px;letter-spacing:-.02em}
h2{font-size:27px;line-height:1.2;margin:0 0 12px}
h3{font-size:17px;margin:0 0 8px}
p.lead{font-size:18px;color:var(--muted);max-width:65ch}
.hero-card{background:var(--ink);color:#faf7ef;border-radius:22px;padding:26px;box-shadow:0 24px 60px rgba(24,35,48,.18)}
.hero-card .metric{display:flex;justify-content:space-between;gap:14px;padding:12px 0;border-bottom:1px solid rgba(255,255,255,.15)}
.hero-card .metric:last-child{border:0}
.hero-card b{font-size:26px;white-space:nowrap}
.grid{display:grid;gap:18px}
.g2{grid-template-columns:repeat(2,minmax(0,1fr))}
.g3{grid-template-columns:repeat(3,minmax(0,1fr))}
.g4{grid-template-columns:repeat(4,minmax(0,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:20px;box-shadow:0 8px 24px rgba(24,35,48,.04);min-width:0}
.card.flat{box-shadow:none}
.card h2,.card h1{font-size:22px}
.muted{color:var(--muted)}
.small{font-size:13px}
.tiny{font-size:12px}
.mono{font-family:"Cascadia Code","SFMono-Regular",Consolas,monospace;overflow-wrap:anywhere;word-break:break-all}
.chip{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line);border-radius:999px;padding:3px 10px;font-size:12px;background:#fff;color:var(--muted);white-space:nowrap}
.chip.ok{background:var(--green-soft);border-color:#b9d5c6;color:var(--green)}
.chip.warn{background:var(--gold-soft);border-color:#e5d0a6;color:#7b5615}
.chip.bad{background:var(--stamp-soft);border-color:#e1b7ad;color:var(--stamp)}
.chip.dark{background:var(--navy);border-color:var(--navy);color:#fff}
.actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid var(--navy);border-radius:11px;
padding:10px 15px;min-height:44px;background:var(--navy);color:#fff;text-decoration:none;font:inherit;font-weight:650;cursor:pointer}
.btn:hover{filter:brightness(1.08)}
.btn.ghost{background:transparent;color:var(--navy)}
.btn.stamp{background:var(--stamp);border-color:var(--stamp)}
.btn.quiet{border-color:var(--line);background:#fff;color:var(--ink)}
.btn.danger{border-color:#dfb1a8;background:#fff;color:var(--stamp)}
.btn.small{padding:6px 11px;font-size:13px;border-radius:9px;min-height:36px}
form{margin:0}
.inline-form{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.inline-form input[type=file]{max-width:220px;font-size:12px;padding:6px}
label{display:block;font-weight:650;margin:14px 0 6px}
input,textarea,select{width:100%;border:1px solid #c9c2b2;border-radius:10px;background:#fff;padding:10px 12px;font:inherit;color:var(--ink)}
textarea{resize:vertical;min-height:150px}
.hint{font-size:12px;color:var(--muted);margin-top:4px}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:11px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere;word-break:break-word}
th{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:750}
tr:last-child td{border-bottom:0}
.table-wrap{width:100%;overflow-x:auto}
.run-table th,.run-table td{white-space:nowrap;overflow-wrap:normal;word-break:normal}
.meter{height:12px;border-radius:99px;background:#e7e1d3;overflow:hidden}
.meter>span{display:block;height:100%;background:linear-gradient(90deg,var(--navy),#4a7d91)}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;min-width:0}
.kpi b{display:block;font-size:30px;line-height:1.1;margin-top:4px}
.section-head{display:flex;align-items:end;justify-content:space-between;gap:14px;margin:26px 0 14px;flex-wrap:wrap}
.section-head h2{margin:0}
.set-row{display:flex;justify-content:space-between;gap:14px;padding:14px 0;border-bottom:1px solid var(--line);text-decoration:none;color:inherit}
.set-row:last-child{border:0}
.set-row:hover{background:#faf8f2}
.pill-row{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
pre{white-space:pre-wrap;word-break:break-word;background:#f0ede4;border:1px solid var(--line);border-radius:10px;padding:12px;font-size:12px;overflow:auto;max-height:380px}
details{border:1px solid var(--line);background:#fff;border-radius:12px;padding:10px 14px;margin:10px 0}
summary{cursor:pointer;font-weight:650}
.notice{border-left:4px solid var(--gold);background:var(--gold-soft);padding:12px 14px;border-radius:0 10px 10px 0;margin:14px 0}
.notice.bad{border-color:var(--stamp);background:var(--stamp-soft)}
.notice.good{border-color:var(--green);background:var(--green-soft)}
.empty{padding:44px 20px;text-align:center;color:var(--muted)}
.split{display:grid;grid-template-columns:1.5fr .85fr;gap:18px;align-items:start}
.sticky{position:sticky;top:86px}
.page-card{scroll-margin-top:92px;border-top:1px dashed var(--line);padding-top:16px;margin-top:16px}
.page-card:first-child{border-top:0;padding-top:0;margin-top:0}
.page-text{max-height:320px;background:#fbfaf5}
.hit-snippet{font-size:13px;line-height:1.6;max-width:56ch}
.risk-high{color:var(--stamp);font-weight:750}
.risk-medium{color:#7b5615;font-weight:750}
.risk-low{color:var(--green);font-weight:750}
footer{border-top:1px solid var(--line);padding:22px 0;color:var(--muted);font-size:13px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}
.flow{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0}
.flow span{background:#fff;border:1px solid var(--line);border-radius:9px;padding:6px 10px;font-size:12px}
@media(max-width:950px){.hero{grid-template-columns:1fr}.g4,.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
.split{grid-template-columns:1fr}.sticky{position:static}.g3{grid-template-columns:1fr 1fr}}
@media(max-width:680px){.wrap{width:min(100% - 24px,1200px)}.g2,.g3,.g4,.kpis{grid-template-columns:1fr}
h1{font-size:36px}nav{width:100%;gap:10px;margin-left:0}nav a{font-size:13px}
th,td{padding:9px 6px;font-size:13px}.hit-table th:nth-child(5),.hit-table td:nth-child(5),
.hit-table th:nth-child(6),.hit-table td:nth-child(6){display:none}}
@media(max-width:380px){h1{font-size:32px}.card{padding:15px}.btn{padding:8px 11px}.brand span:last-child{font-size:14px}}
"""

NAV = [
    ("/app", "工作台"),
    ("/app/sets", "合同汇编"),
    ("/app/sets/new", "新建"),
    ("/app/ai", "AI 记录"),
    ("/app/settings", "设置"),
    ("/help", "帮助"),
]


def e(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def status_chip(result: dict[str, Any]) -> str:
    status = str(result.get("status", "awaiting_model"))
    cls = "warn" if status in {"needs_review", "awaiting_model"} else "ok"
    return f'<span class="chip {cls}">{e(domain.STATUS_LABEL.get(status, status))}</span>'


def risk_chip(value: Any) -> str:
    risk = str(value or "low")
    label = {"high": "高风险", "medium": "中风险", "low": "低风险"}.get(risk, risk)
    cls = {"high": "bad", "medium": "warn", "low": "ok"}.get(risk, "")
    return f'<span class="chip {cls}">{e(label)}</span>'


def layout(title: str, body: str, *, active: str = "") -> str:
    links = "".join(
        f'<a href="{href}" {"aria-current=page" if href == active else ""}>{e(label)}</a>' for href, label in NAV
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} · {domain.TITLE}</title><style>{CSS}</style></head>
<body><header class="top"><div class="wrap top-inner">
<a class="brand" href="/"><span class="brand-mark">§</span><span>{domain.TITLE}</span></a>
<nav aria-label="主导航">{links}</nav>
</div></header><main class="wrap">{body}</main>
<footer><div class="wrap">Document Route {domain.VERSION} · 本地规则仅建索引 · BYOK 模型路由 · 逐次确认 · 页码与原文可回查 · <a href="/app/me">本地账户</a></div></footer>
</body></html>"""


def page_landing(context: dict[str, Any]) -> str:
    body = f"""
<section class="hero"><div>
<div class="eyebrow">Contract page routing</div>
<h1>把违约条款定位到页码，<br>把判断依据留在同一条记录。</h1>
<p class="lead">{e(domain.TAGLINE)} 批量导入多份合同文件，建立文件与页级索引，按违约、赔偿、解除等词检索；模型从候选命中中选定正式复核页并说明舍弃理由，判断、解释、生成和观察都绑定真实文件、页序与原文片段。</p>
<div class="actions"><a class="btn" href="/app/sets/new">新建合同汇编</a><a class="btn ghost" href="/app">进入工作台</a></div>
<div class="pill-row"><span class="chip">本地规则仅建索引</span><span class="chip ok">BYOK 模型路由</span><span class="chip">服务端加密 Key</span><span class="chip">逐次确认</span><span class="chip">版本化迁移</span></div>
</div><aside class="hero-card">
<div class="metric"><span>合同汇编</span><b>{context['total']}</b></div>
<div class="metric"><span>已索引页</span><b>{context['pages']}</b></div>
<div class="metric"><span>条款命中</span><b>{context['hits']}</b></div>
<div class="metric"><span>高风险线索</span><b>{context['high_risk']}</b></div>
</aside></section>
<section class="grid g4">
<div class="card"><h3>1 · 建文件与页索引</h3><p class="muted small">每个文件保留独立身份、解析状态和文件内页码；失败可重试。</p></div>
<div class="card"><h3>2 · 模型路由</h3><p class="muted small">模型只能从候选命中中选正式复核页；未入选的候选必须填写舍弃理由，经页码与覆盖校验后写入记录。</p></div>
<div class="card"><h3>3 · 解释 / 生成</h3><p class="muted small">路由后逐页说明为什么入选，并生成可编辑、可导出的定位说明。</p></div>
<div class="card"><h3>4 · 观察</h3><p class="muted small">先列命中，再按实际页码读取原文，最后按工具结果收口。</p></div>
</section>"""
    return layout("首页", body)


def page_workbench(context: dict[str, Any], runs: list[dict[str, Any]], pending: list[dict[str, Any]]) -> str:
    recent = "".join(
        f'<a class="set-row" href="/app/sets/{e(item["id"])}"><div><b>{e(item.get("title"))}</b>'
        f'<div class="small muted">{e(item.get("supplier"))} · {e(item.get("page_count"))} 页 · '
        f'{e(item.get("hit_count"))} 条命中 · 高风险 {e(item.get("high_risk"))}</div></div>'
        f'<span class="chip">{e(item["id"])}</span></a>'
        for item in context["recent"]
    ) or '<div class="empty">还没有合同汇编。先创建一条，批量导入文件或粘贴合同页。</div>'
    high_rows = "".join(
        f'<tr><td><a href="/app/sets/{e(item["id"])}">{e(item.get("title"))}</a></td><td>{e(item.get("supplier"))}</td>'
        f'<td>{e(item.get("hit_count"))}</td><td><span class="chip bad">{e(item.get("high_risk"))} 条</span></td></tr>'
        for item in context["recent"]
        if int(item.get("high_risk") or 0) > 0
    ) or '<tr><td colspan="4" class="empty">当前没有高风险线索</td></tr>'
    run_rows = "".join(
        f'<tr><td><a href="/app/ai/runs/{e(run["id"])}">{e(run["capability"])}</a></td><td>{e(run["provider"])}</td>'
        f'<td>{e(run["model"])}</td><td class="small muted">{e(run["created_at"])}</td></tr>'
        for run in runs[:8]
    ) or '<tr><td colspan="4" class="empty">还没有模型运行记录</td></tr>'
    pending_block = ""
    if pending:
        pending_block = f'<div class="notice">有 {len(pending)} 个待确认请求。<a href="/app/sets/{e(pending[0]["record_id"])}">回到合同汇编确认</a></div>'
    body = f"""
<div class="section-head"><div><div class="eyebrow">Workbench</div><h1>工作台</h1>
<p class="muted">先看当前汇编与高风险页，再进入命中清单和逐页原文。</p></div><a class="btn" href="/app/sets/new">新建合同汇编</a></div>
{pending_block}
<section class="kpis">
<div class="kpi"><span class="small muted">合同汇编</span><b>{context['total']}</b></div>
<div class="kpi"><span class="small muted">已索引页</span><b>{context['pages']}</b></div>
<div class="kpi"><span class="small muted">条款命中</span><b>{context['hits']}</b></div>
<div class="kpi"><span class="small muted">待确认</span><b>{len(pending)}</b></div>
</section>
<div class="split" style="margin-top:22px"><section class="card"><div class="section-head" style="margin-top:0"><h2>最近的汇编</h2><a href="/app/sets">全部</a></div>{recent}</section>
<aside class="card"><h2>下一步</h2><p class="small muted">打开一条汇编，先配置 BYOK 并运行“模型路由”；只有模型选定正式复核页后，记录才是正式定位，解释、生成与观察才会解锁。每次外发都先预览再确认。</p>
<div class="actions"><a class="btn ghost small" href="/app/sets">浏览汇编</a><a class="btn quiet small" href="/app/settings/ai">模型设置</a></div></aside></div>
<section class="card" style="margin-top:22px"><div class="section-head" style="margin-top:0"><h2>高风险线索</h2><a href="/app/sets">查看全部</a></div>
<div class="table-wrap"><table><thead><tr><th>汇编</th><th>供应商</th><th>命中</th><th>高风险</th></tr></thead><tbody>{high_rows}</tbody></table></div></section>
<section class="card" style="margin-top:22px"><div class="section-head" style="margin-top:0"><h2>最近 AI 运行</h2><a href="/app/ai">全部记录</a></div>
<div class="table-wrap"><table class="run-table"><thead><tr><th>能力</th><th>提供方</th><th>模型</th><th>时间</th></tr></thead><tbody>{run_rows}</tbody></table></div></section>"""
    return layout("工作台", body, active="/app")


def page_sets(records: list[dict[str, Any]], query: str = "") -> str:
    rows = "".join(
        f'<tr><td><a href="/app/sets/{e(item["id"])}"><b>{e(item["result"].get("title"))}</b></a>'
        f'<div class="tiny muted mono">{e(item["id"])} · v{item["version"]} · {e(item["result"].get("query"))}</div></td>'
        f'<td>{e(item["result"].get("supplier"))}</td><td>{status_chip(item["result"])}</td>'
        f'<td>{e(item["result"].get("page_count"))}</td><td>{e(item["result"].get("hit_count"))}</td>'
        f'<td>{e(sum(1 for hit in item["result"].get("hits", []) if hit.get("risk") == "high"))}</td>'
        f'<td class="small muted">{e(item["updated_at"] or item["created_at"])}</td></tr>'
        for item in records
    ) or '<tr><td colspan="7" class="empty">没有匹配的合同汇编</td></tr>'
    body = f"""
<div class="section-head"><div><div class="eyebrow">Document sets</div><h1>合同汇编</h1><p class="muted">每条记录保留页级索引、命中页码和原文片段。</p></div>
<a class="btn" href="/app/sets/new">新建</a></div>
<form class="card flat" method="get" action="/app/sets" style="display:flex;gap:10px;align-items:end;flex-wrap:wrap">
<div style="flex:1;min-width:220px"><label for="q" style="margin-top:0">按汇编、供应商或检索词搜索</label><input id="q" name="q" value="{e(query)}" placeholder="华东仓储、违约、解除…"></div>
<button class="btn" type="submit">搜索</button></form>
<div class="card" style="margin-top:18px"><div class="table-wrap"><table><thead><tr><th>汇编</th><th>供应商</th><th>状态</th><th>页数</th><th>命中</th><th>高风险</th><th>更新</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return layout("合同汇编", body, active="/app/sets")


def page_new(error: str = "", form: dict[str, str] | None = None) -> str:
    form = form or {}
    err = f'<div class="notice bad" role="alert">{e(error)}</div>' if error else ""
    body = f"""
<div class="section-head"><div><div class="eyebrow">New document set</div><h1>新建合同汇编</h1><p class="muted">可批量导入多份 <span class="mono">.txt</span> / <span class="mono">.md</span> UTF-8 文件，也可逐页粘贴。文件内用单独一行 <span class="mono">---</span> 分页；每个文件保留独立身份、解析状态与文件内页码。</p></div></div>
{err}
<form class="card" method="post" action="/app/sets/import" enctype="multipart/form-data">
<div class="section-head" style="margin-top:0"><h2>批量导入文件</h2><span class="chip">最多 20 份 · 单份 64 KiB</span></div>
<div class="grid">
<div><label for="batch-title">合同汇编名称</label><input id="batch-title" name="title" maxlength="120" required value="{e(form.get('title',''))}" placeholder="2026 年度供应商合同汇编"></div>
<div><label for="batch-supplier">供应商</label><input id="batch-supplier" name="supplier" maxlength="120" required value="{e(form.get('supplier',''))}" placeholder="华东仓储服务有限公司"></div>
<div><label for="batch-query">要找的条款</label><input id="batch-query" name="query" maxlength="200" required value="{e(form.get('query',''))}" placeholder="违约 赔偿 解除"></div>
</div>
<label for="batch-files">本地文件</label><input id="batch-files" name="files" type="file" accept=".txt,.md,text/plain,text/markdown" multiple required>
<div class="hint">只支持 UTF-8 文本。同名文件仍保留各自的文件编号；损坏、超限或不支持的文件会进入失败队列，可逐项重试。</div>
<button class="btn" type="submit" style="margin-top:16px">批量导入并建立索引</button>
</form>
<form class="split" method="post" action="/app/sets/create">
<section class="card"><label for="title">合同汇编名称</label><input id="title" name="title" maxlength="120" required value="{e(form.get('title',''))}" placeholder="2026 年度供应商合同汇编">
<label for="supplier">供应商</label><input id="supplier" name="supplier" maxlength="120" required value="{e(form.get('supplier',''))}" placeholder="华东仓储服务有限公司">
<label for="query">要找的条款</label><input id="query" name="query" maxlength="200" required value="{e(form.get('query',''))}" placeholder="违约 赔偿 解除">
<div class="hint">中文词组或英文单词，空格分隔；例如“违约 赔偿 解除”。</div>
<label for="pages">合同页</label><textarea id="pages" name="pages" required placeholder="第 1 页 付款周期&#10;---&#10;第 2 页 逾期付款构成违约，应支付违约金。">{e(form.get('pages',''))}</textarea>
<div class="hint">最多 120 页；每页最多 20,000 字符。空页会被拒绝，避免页码错位。</div>
<div class="actions" style="margin-top:18px"><button class="btn" type="submit">建立索引并打开</button><a class="btn quiet" href="/app/sets">取消</a></div></section>
<aside class="card"><h3>会被记录什么</h3><ul class="small muted"><li>页级索引、候选命中页码、原文片段和来源引用</li><li>模型正式复核页、舍弃理由、风险与检索词</li><li>判断、解释、生成和观察运行</li><li>BYOK 确认单与配置代际</li><li>可导出的定位说明，不含 API Key</li></ul>
<div class="notice">新建只产生待模型路由草稿。必须配置 BYOK 并逐次确认；本地规则不产生正式判断。</div></aside></form>"""
    return layout("新建合同汇编", body, active="/app/sets/new")


def _file_queue(record_id: str, result: dict[str, Any]) -> str:
    files = result.get("files", [])
    if not files:
        return ""
    labels = {
        "parsed": "已解析",
        "unsupported": "不支持",
        "too_large": "超限",
        "decode_error": "编码失败",
        "parse_error": "解析失败",
    }
    rows = ""
    for item in files:
        status = str(item.get("status", ""))
        ok = status == "parsed"
        operation = "—"
        if not ok:
            operation = (
                f'<form method="post" action="/app/sets/{e(record_id)}/retry" enctype="multipart/form-data" class="inline-form">'
                f'<input type="hidden" name="file_id" value="{e(item.get("file_id"))}">'
                f'<input type="file" name="file" accept=".txt,.md,text/plain,text/markdown" aria-label="替换 {e(item.get("name"))}">'
                f'<button class="btn small" type="submit">重试</button></form>'
            )
        rows += (
            f'<tr><td class="mono">{e(item.get("file_id"))}</td><td>{e(item.get("name"))}</td>'
            f'<td><span class="chip {"ok" if ok else "bad"}">{e(labels.get(status, status))}</span></td>'
            f'<td>{e(item.get("pages"))}</td><td>{e(item.get("bytes"))}</td>'
            f'<td class="small">{e(item.get("error") or "—")}</td><td>{operation}</td></tr>'
        )
    summary = result.get("file_summary", {})
    failed = int(summary.get("failed") or 0)
    notice = (
        f'<div class="notice bad" role="status">{failed} 个文件未解析，已索引其余文件；可逐项重试。</div>'
        if failed
        else '<div class="notice good" role="status">全部文件已解析并进入索引。</div>'
    )
    return f"""<div class="card"><div class="section-head" style="margin-top:0"><h2>文件队列</h2>
<span class="chip">{e(summary.get("total", len(files)))} 份 · 成功 {e(summary.get("parsed", 0))} · 失败 {e(failed)}</span></div>
{notice}<div class="table-wrap"><table class="file-table"><thead><tr><th>编号</th><th>文件</th><th>状态</th><th>页数</th><th>字节</th><th>失败原因</th><th>重试</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="tiny muted">重试可直接使用保存的失败原文；选择新文件则替换该文件身份后重新解析。成功文件不会重复导入。</p></div>"""


def _hit_table(record_id: str, hits: list[dict[str, Any]]) -> str:
    rows = "".join(
        f'<tr><td><a href="/app/sets/{e(record_id)}#page-{e(hit.get("page"))}">{e(hit.get("file_name"))} · 第 {e(hit.get("file_page"))} 页</a></td>'
        f'<td>{e(hit.get("clause_type"))}</td><td>{risk_chip(hit.get("risk"))}</td>'
        f'<td class="hit-snippet">{e(hit.get("snippet"))}</td>'
        f'<td class="small">{e("、".join(item.get("term", "") for item in hit.get("matched_terms", [])))}</td>'
        f'<td>{e(hit.get("confidence"))}</td></tr>'
        for hit in hits
    ) or '<tr><td colspan="6" class="empty">当前检索词没有命中；换词或补页后重检。</td></tr>'
    return f"""<div class="card"><div class="section-head" style="margin-top:0"><h2>命中条款</h2><span class="chip">{len(hits)} 条</span></div>
<div class="table-wrap"><table class="hit-table"><thead><tr><th>文件 · 页</th><th>条款类型</th><th>风险</th><th>原文片段</th><th>命中词</th><th>置信度</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""


def page_detail(record: dict[str, Any], runs: list[dict[str, Any]], pendings: list[dict[str, Any]], message: str = "") -> str:
    result = record["result"]
    hits = result.get("hits", [])
    checks = "".join(f'<span class="chip {"ok" if c.get("ok") else "bad"}">{e(c.get("label"))} · {e(c.get("detail"))}</span>' for c in result.get("checks", []))
    runs_rows = "".join(
        f'<tr><td><a href="/app/ai/runs/{e(run["id"])}">{e(run["capability"])}</a></td><td>{e(run["provider"])}</td>'
        f'<td>{e(run["model"])}</td><td>{e(run["input_tokens"])}/{e(run["output_tokens"])}</td><td class="small muted">{e(run["created_at"])}</td></tr>'
        for run in runs
    ) or '<tr><td colspan="5" class="empty">还没有运行</td></tr>'
    pending_rows = "".join(
        f'<div class="notice"><b>待确认：{e(item["capability"])}</b> · 第 {item["step"] + 1} 步 · '
        f'{e(item["provider"])} / {e(item["model"])} · Key {e(item["config_snapshot"].get("key_fingerprint","-"))}<br>'
        f'<a class="btn small" href="/app/ai/pending/{e(item["id"])}">查看并确认</a></div>'
        for item in pendings
    )
    review = result.get("review")
    if review:
        finding_items = "".join(
            f'<li><a href="#page-{e(item.get("page"))}">{e(item.get("file_name"))} · 第 {e(item.get("file_page"))} 页</a>：{e(item.get("finding"))}</li>'
            for item in review.get("findings", [])
        ) or "<li>没有正式复核页，模型判断为当前命中不足以进入复核。</li>"
        excluded_items = "".join(
            f'<li>第 {e(item.get("file_page"))} 页（{e(item.get("file_name"))}）：{e(item.get("reason"))}</li>'
            for item in review.get("excluded", [])
        ) or "<li>没有舍弃项。</li>"
        route_block = f"""<section class="card" style="margin-top:18px"><div class="section-head" style="margin-top:0"><h2>正式模型路由</h2>
<span class="chip ok">{e(review.get("verdict"))} · {e(review.get("risk"))} · 置信度 {e(review.get("confidence"))}</span></div>
<p>{e(review.get("summary"))}</p>
<h3>进入正式复核的页</h3><ul>{finding_items}</ul>
<h3>候选命中中舍弃的页与理由</h3><ul>{excluded_items}</ul>
<p class="tiny muted">模型 {e(review.get("provider"))} / {e(review.get("model"))} · run <a href="/app/ai/runs/{e(review.get("run_id"))}">{e(review.get("run_id"))}</a> · 计划摘要 <span class="mono">{e(review.get("plan_digest"))}</span></p></section>"""
    else:
        route_block = """<div class="notice bad" role="status"><b>当前是规则索引草稿，不是正式定位结果。</b> 规则只建立页级索引和候选命中；必须在模型设置中配置 BYOK，运行“模型路由”并从候选命中中选定正式复核页，记录才会成为正式定位。</div>"""
    memo_block = (
        f"""<form method="post" action="/app/sets/{e(record["id"])}/memo">
<textarea name="memo" maxlength="5000" style="min-height:120px" placeholder="可粘贴生成结果，或写下复核结论。">{e(result.get("memo", ""))}</textarea><button class="btn quiet small" type="submit" style="margin-top:10px">保存说明</button></form>
<p class="tiny muted">保存会提升记录版本；之前的确认单随即失效。</p>"""
        if review
        else '<p class="small muted">完成模型路由后才能保存正式定位说明。</p>'
    )
    capabilities = "".join(
        f'<form method="post" action="/app/sets/{e(record["id"])}/ai/{e(cap["key"])}" style="display:inline">'
        f'<button class="btn {"stamp" if cap["key"] == "observe" else "ghost"} small" type="submit" '
        f'{"disabled" if not review and cap["key"] != domain.CORE_CAPABILITY else ""} '
        f'title="{e(cap["hint"])}"{" data-core=true" if cap["key"] == domain.CORE_CAPABILITY else ""}>{e(cap["label"])}</button></form>'
        for cap in domain.CAPABILITIES
    )
    msg = f'<div class="notice good" role="status">{e(message)}</div>' if message else ""
    page_cards = ""
    for item, text in zip(result.get("pages", []), result.get("pages_content", []), strict=False):
        page = int(item.get("page", 0))
        page_hits = [hit for hit in hits if int(hit.get("page", 0)) == page]
        heading = str(item.get("heading") or f"第 {page} 页")
        file_label = f'{item.get("file_name", "粘贴正文")} · 第 {item.get("file_page", page)} 页'
        page_title = f"{file_label} · {heading}" if heading and heading not in file_label else file_label
        page_cards += f"""<section class="page-card" id="page-{page}">
<div class="section-head" style="margin:0 0 8px"><h3>{e(page_title)}</h3><span class="chip">{len(page_hits)} 条命中</span></div>
<p class="tiny muted"><span class="chip">{e(item.get("file_id"))}</span> 汇编第 {e(page)} 页 · {e(item.get("chars"))} 字符 · 检索词：{e("、".join(item.get("matched_terms", [])) or "无")} · 违约词：{e("、".join(item.get("breach_terms", [])) or "无")}</p>
<pre class="page-text">{e(text)}</pre></section>"""
    body = f"""
<div class="section-head"><div><div class="eyebrow">Document detail</div><h1>{e(result.get("title"))}</h1>
<div class="pill-row">{status_chip(result)}<span class="chip">{e(result.get("supplier"))}</span><span class="chip mono">{e(record["id"])} · v{record["version"]}</span><span class="chip">更新 {e(record["updated_at"])}</span></div>
<p class="muted">检索词：{e("、".join(result.get("terms", [])))} · {e(result.get("page_count"))} 页 · 命中 {e(result.get("hit_count"))} 条 · 高风险 {e(sum(1 for hit in hits if hit.get("risk") == "high"))} 条</p></div>
<div class="actions"><a class="btn quiet small" href="/app/sets/{e(record["id"])}/export">导出 JSON</a><a class="btn ghost small" href="/app/sets">返回列表</a></div></div>
{msg}<div class="pill-row">{checks}</div>
{_file_queue(record["id"], result)}
{pending_rows}
{route_block}
<section class="card" style="margin-top:18px"><div class="section-head" style="margin-top:0"><h2>核心模型路由与后续能力</h2><span class="small muted">模型路由是正式定位唯一入口；其余能力在路由后可用</span></div>
<div class="actions">{capabilities}</div>
<div class="notice">“观察”会按工具实际结果分支：先列命中，有命中则读取首个命中页原文，再核对检索规则；没有命中则直接核对规则并收口。</div></section>
{_hit_table(record["id"], hits)}
<div class="split" style="margin-top:18px"><section class="card"><h2>按新检索词重检</h2><form method="post" action="/app/sets/{e(record["id"])}/act">
<input type="hidden" name="action" value="search"><label for="query">检索词</label><input id="query" name="query" maxlength="200" value="{e(result.get("query"))}">
<button class="btn" type="submit" style="margin-top:12px">重新建立命中</button></form>
<h3 style="margin-top:22px">定位说明</h3>{memo_block}</section>
<aside class="card sticky"><h2>页级索引</h2><div class="table-wrap"><table><thead><tr><th>文件 · 页</th><th>标题</th><th>字符</th><th>命中</th></tr></thead><tbody>
{"".join(f'<tr><td><a href="#page-{e(item.get("page"))}">{e(item.get("file_name"))} · 第 {e(item.get("file_page"))} 页</a></td><td>{e(item.get("heading"))}</td><td>{e(item.get("chars"))}</td><td>{e(sum(1 for hit in hits if int(hit.get("page", 0)) == int(item.get("page", 0))))}</td></tr>' for item in result.get("pages", []))}
</tbody></table></div></aside></div>
<section class="card" style="margin-top:18px"><div class="section-head" style="margin-top:0"><h2>逐页原文</h2><span class="small muted">每一条命中都能回到这里</span></div>{page_cards or '<div class="empty">没有页面内容</div>'}</section>
<section class="card" style="margin-top:18px"><div class="section-head" style="margin-top:0"><h2>AI 运行</h2><a href="/app/ai?record_id={e(record["id"])}">全部</a></div>
<div class="table-wrap"><table class="run-table"><thead><tr><th>能力</th><th>提供方</th><th>模型</th><th>tokens</th><th>时间</th></tr></thead><tbody>{runs_rows}</tbody></table></div></section>"""
    return layout(result.get("title", "合同汇编"), body, active="/app/sets")


def page_ai(runs: list[dict[str, Any]]) -> str:
    rows = "".join(
        f'<tr><td><a href="/app/ai/runs/{e(run["id"])}">{e(run["capability"])}</a></td><td><a href="/app/sets/{e(run["record_id"])}">{e(run["record_id"])}</a></td>'
        f'<td>{e(run["provider"])}</td><td>{e(run["model"])}</td><td>{e(run["input_tokens"])} / {e(run["output_tokens"])}</td><td>{e(run["latency_ms"])} ms</td><td class="small muted">{e(run["created_at"])}</td></tr>'
        for run in runs
    ) or '<tr><td colspan="7" class="empty">还没有 AI 运行</td></tr>'
    body = f"""<div class="section-head"><div><div class="eyebrow">Audit trail</div><h1>AI 记录</h1><p class="muted">正式模型路由与 BYOK 运行都在这里；确认前的请求在待确认页。</p></div></div>
<div class="card"><div class="table-wrap"><table class="run-table"><thead><tr><th>能力</th><th>合同汇编</th><th>提供方</th><th>模型</th><th>输入 / 输出 tokens</th><th>延迟</th><th>时间</th></tr></thead><tbody>{rows}</tbody></table></div></div>"""
    return layout("AI 记录", body, active="/app/ai")


def page_run(run: dict[str, Any]) -> str:
    output = run["output"]
    body_text = f'<h3>正文</h3><pre>{e(output["body"])}</pre>' if output.get("body") else ""
    findings = output.get("findings") or []
    finding_rows = "".join(
        f'<tr><td><a href="/app/sets/{e(run["record_id"])}#page-{e(item.get("page"))}">{e(item.get("file_name") or "粘贴正文")} · 第 {e(item.get("file_page", item.get("page")))} 页</a></td>'
        f'<td>{e(item.get("clause_id"))}</td><td>{e(item.get("finding"))}</td><td class="mono tiny">{e(item.get("source_ref"))}</td></tr>'
        for item in findings
    )
    finding_block = ""
    if finding_rows:
        finding_block = f'<h3>正式复核页</h3><div class="table-wrap"><table><thead><tr><th>页</th><th>条款</th><th>依据</th><th>来源</th></tr></thead><tbody>{finding_rows}</tbody></table></div>'
    excluded = output.get("excluded") or []
    excluded_rows = "".join(
        f'<tr><td>{e(item.get("file_name") or "粘贴正文")} · 第 {e(item.get("file_page", item.get("page")))} 页</td>'
        f'<td>{e(item.get("reason"))}</td><td class="mono tiny">{e(item.get("source_ref"))}</td></tr>'
        for item in excluded
    )
    excluded_block = ""
    if excluded_rows:
        excluded_block = f'<h3>舍弃的候选与理由</h3><div class="table-wrap"><table><thead><tr><th>页</th><th>舍弃理由</th><th>来源</th></tr></thead><tbody>{excluded_rows}</tbody></table></div>'
    verdict_block = ""
    if output.get("verdict"):
        verdict_block = f'<div class="pill-row"><span class="chip dark">结论 {e(output.get("verdict"))}</span>{risk_chip(output.get("risk"))}<span class="chip">置信度 {e(output.get("confidence"))}</span></div>'
        if output.get("missing"):
            verdict_block += '<div class="notice">待核实：' + e("；".join(output.get("missing"))) + "</div>"
        if output.get("next_action"):
            verdict_block += f'<p class="small muted">建议下一步：{e(output.get("next_action"))}</p>'
    citations = "".join(
        f'<a class="chip" href="/app/sets/{e(run["record_id"])}#page-{e(page)}">第 {e(page)} 页</a>'
        for page in output.get("citations", [])
    )
    citation_block = f'<div class="pill-row">{citations}</div>' if citations else ""
    steps = output.get("steps") or []
    step_html = "".join(
        f'<details><summary>{e(step.get("tool"))} · {e(step.get("reason"))}</summary><pre>{e(json.dumps(step.get("result"), ensure_ascii=False, indent=2))}</pre></details>'
        for step in steps
    ) or '<p class="muted small">这一步没有工具步骤。</p>'
    generate_block = ""
    if run["capability"] == "generate" and output.get("body"):
        generate_block = f"""<section class="card" style="margin-top:18px"><h2>保存为记录里的定位说明</h2>
<form method="post" action="/app/sets/{e(run["record_id"])}/memo"><textarea name="memo" rows="8" maxlength="5000">{e(output.get("body"))}</textarea>
<button class="btn" type="submit" style="margin-top:10px">保存到合同汇编</button></form>
<p class="tiny muted">保存会提升记录版本；导出 JSON 时一并带走。</p></section>"""
    body = f"""<div class="section-head"><div><div class="eyebrow">Run detail</div><h1>{e(run["capability"])} 运行</h1>
<div class="pill-row"><span class="chip dark">{e(run["id"])}</span><span class="chip">{e(run["provider"])}</span><span class="chip">{e(run["model"])}</span><span class="chip">记录 {e(run.get("record_id"))}</span></div></div>
<a class="btn quiet" href="/app/sets/{e(run["record_id"])}">回到合同汇编</a></div>
<div class="split"><section class="card"><h2>输出</h2>{verdict_block}{body_text}{finding_block}{excluded_block}{citation_block}
<details><summary>查看完整输出 JSON</summary><pre>{e(json.dumps(output, ensure_ascii=False, indent=2))}</pre></details></section>
<aside class="card"><h2>工具步骤</h2>{step_html}<p class="tiny muted">每一步都由上一条工具结果驱动；工具名不在白名单会直接失败。</p></aside></div>{generate_block}"""
    return layout("AI 运行", body, active="/app/ai")


def page_pending(pending: dict[str, Any], record: dict[str, Any], error: str = "") -> str:
    preview = pending["preview"]
    history = pending.get("tool_history") or []
    step_html = "".join(
        f'<details><summary>{e(step.get("tool"))} · {e(step.get("reason"))}</summary><pre>{e(json.dumps(step.get("result"), ensure_ascii=False, indent=2))}</pre></details>'
        for step in history
    ) or '<p class="muted small">这是第一步，还没有工具结果。</p>'
    err = f'<div class="notice bad" role="alert">{e(error)}</div>' if error else ""
    status = str(pending.get("status", "pending"))
    if status == "done":
        if pending.get("next_pending_id"):
            action_block = f'<div class="notice">该步已完成。下一步已生成，恢复不会重复调用模型。<form method="post" action="/app/ai/pending/{e(pending["id"])}/recover" style="margin-top:10px"><button class="btn" type="submit">恢复下一步</button></form></div>'
        else:
            action_block = '<div class="notice good">该确认单已完成，没有后续步骤。</div>'
    elif status == "running":
        action_block = '<div class="notice bad">模型调用正在进行或上次中断。若长时间无响应，请取消后重新预览；系统不会自动重发结果未知的请求。</div>'
    elif status in {"cancelled", "expired", "error"}:
        action_block = f'<div class="notice bad">该确认单状态为 {e(status)}，不能继续确认。请回到合同汇编重新预览。</div>'
    else:
        action_block = f'<form method="post" action="/app/ai/pending/{e(pending["id"])}/confirm"><input type="hidden" name="record_id" value="{e(record["id"])}"><button class="btn stamp" type="submit">我确认，发送这一次</button></form>'
    body = f"""<div class="section-head"><div><div class="eyebrow">Explicit confirmation</div><h1>确认这一次外发</h1>
<p class="muted">确认只对下面这一次请求生效；记录、整个汇编集合或配置变化都会使确认失效。</p></div><a class="btn quiet" href="/app/sets/{e(record["id"])}">取消并返回</a></div>
{err}<div class="split"><section class="card"><h2>发送预览</h2>
<div class="pill-row"><span class="chip dark">{e(preview.get("capability"))}</span><span class="chip">第 {pending["step"] + 1} 步</span><span class="chip">{e(preview.get("provider"))}</span><span class="chip">{e(preview.get("model"))}</span>
<span class="chip">Key {e(preview.get("key_fingerprint") or "-")}</span><span class="chip">配置代际 {e(preview.get("config_generation"))}</span></div>
<table><tbody><tr><th>端点</th><td class="mono">{e(preview.get("base_url"))}</td></tr><tr><th>模型</th><td class="mono">{e(preview.get("model"))}</td></tr><tr><th>输出上限 / 超时</th><td>{e(preview.get("max_tokens"))} tokens / {e(preview.get("timeout_seconds"))}s</td></tr><tr><th>记录版本</th><td>{e(preview.get("record_version"))}</td></tr>
<tr><th>消息数</th><td>{e(preview.get("message_count"))}</td></tr><tr><th>发送摘要</th><td class="mono tiny">{e(pending.get("send_digest",""))}</td></tr></tbody></table>
<details><summary>查看将要发送的 messages（不含 API Key）</summary><pre>{e(json.dumps(preview.get("messages"), ensure_ascii=False, indent=2))}</pre></details>
{action_block}
<form method="post" action="/app/ai/pending/{e(pending["id"])}/cancel" style="margin-top:10px"><button class="btn quiet" type="submit">取消请求</button></form>
</section><aside class="card"><h2>合同汇编</h2><p><b>{e(record["result"].get("title"))}</b></p>
<p class="small muted">{e(record["result"].get("supplier"))} · {e(record["result"].get("page_count"))} 页 · 命中 {e(record["result"].get("hit_count"))} 条</p>
<h3 style="margin-top:20px">已执行的工具</h3>{step_html}</aside></div>"""
    return layout("确认请求", body, active="/app")


def page_settings(settings: dict[str, Any], message: str = "", error: str = "") -> str:
    msg = f'<div class="notice good" role="status">{e(message)}</div>' if message else ""
    err = f'<div class="notice bad" role="alert">{e(error)}</div>' if error else ""
    selected_local = "selected" if settings["mode"] == "local" else ""
    selected_byok = "selected" if settings["mode"] == "byok" else ""
    body = f"""<div class="section-head"><div><div class="eyebrow">Model settings</div><h1>模型设置</h1>
<p class="muted">本地规则只建立索引，不产生正式判断；BYOK 使用你自己的 OpenAI 兼容端点，Key 只在服务端加密保存。</p></div><a class="btn quiet" href="/app/settings">返回设置</a></div>{msg}{err}
<form method="post" action="/app/settings/ai" class="split"><section class="card">
<label for="mode">模式</label><select id="mode" name="mode"><option value="local" {selected_local}>本地规则（仅索引，不产生正式判断）</option><option value="byok" {selected_byok}>BYOK（模型路由 / 逐次确认）</option></select>
<label for="base_url">OpenAI 兼容端点</label><input id="base_url" name="base_url" value="{e(settings["base_url"])}" placeholder="https://api.openai.com/v1">
<div class="hint">只允许 http/https；服务端会拒绝重定向，避免 Key 被带到别的地址。</div>
<label for="model_name">模型名</label><input id="model_name" name="model_name" value="{e(settings["model_name"])}">
<div class="grid g2"><div><label for="timeout_seconds">超时（秒）</label><input id="timeout_seconds" name="timeout_seconds" type="number" min="1" max="120" value="{e(settings["timeout_seconds"])}"></div>
<div><label for="max_output_tokens">单次输出上限</label><input id="max_output_tokens" name="max_output_tokens" type="number" min="64" max="4096" value="{e(settings["max_output_tokens"])}"></div></div>
<label for="daily_limit">每日 BYOK 上限</label><input id="daily_limit" name="daily_limit" type="number" min="0" max="10000" value="{e(settings["daily_limit"])}">
<div class="hint">按 UTC 日统计实际领取发送次数；0 表示禁用 BYOK 外发，取消或过期的预览不计数。</div>
<label for="api_key">API Key（留空则保留现有）</label><input id="api_key" name="api_key" type="password" autocomplete="new-password" placeholder="sk-…">
<div class="hint">Key 不会显示在页面或导出中；保存后仅显示指纹。配置变化会使旧确认单失效。</div>
<div class="actions" style="margin-top:18px"><button class="btn" type="submit">保存设置</button><a class="btn quiet" href="/app">返回</a></div></section>
<aside class="card"><h2>当前状态</h2><table><tbody><tr><th>模式</th><td>{e(settings["mode"])}</td></tr><tr><th>Key</th><td>{"已保存 · " + e(settings["key_fingerprint"]) if settings["has_key"] else "未保存"}</td></tr>
<tr><th>配置代际</th><td>{e(settings["generation"])}</td></tr><tr><th>Schema</th><td>v{e(settings["schema_version"])}</td></tr>
<tr><th>今日 BYOK 请求</th><td>{e(settings.get("remote_attempts_today", 0))} / {e(settings["daily_limit"])}</td></tr></tbody></table>
<div class="notice">演示与 CI 只使用合成模型和合成 Key，不发送真实客户数据。</div></aside></form>"""
    return layout("模型设置", body, active="/app/settings")


def page_settings_general(settings: dict[str, Any]) -> str:
    body = f"""<div class="section-head"><div><div class="eyebrow">Settings</div><h1>设置</h1><p class="muted">本地单用户工作区；页面只展示已接通的功能。</p></div></div>
<div class="grid g2"><section class="card"><h2>模型与密钥</h2><p class="small muted">当前模式：{e(settings["mode"])}。Key 状态：{"已保存" if settings["has_key"] else "未保存"}；配置代际 {e(settings["generation"])}。</p>
<div class="actions"><a class="btn" href="/app/settings/ai">打开模型设置</a><a class="btn quiet" href="/app/ai">查看 AI 记录</a></div></section>
<section class="card"><h2>数据与导出</h2><p class="small muted">合同正文、页级索引与运行记录保存在本机 SQLite。每条汇编可从详情页导出 JSON；导出不包含 API Key。删除功能尚未开放，避免误删未备份合同。</p>
<a class="btn quiet" href="/app/sets">管理合同汇编</a></section></div>
<section class="card" style="margin-top:18px"><h2>本地账户</h2><p class="small muted">本项目是本地单用户模式，没有登录、团队角色或远程共享；作者与联系方式见 <a href="/app/me">本地账户</a>。</p></section>"""
    return layout("设置", body, active="/app/settings")


def page_me() -> str:
    body = f"""<div class="section-head"><div><div class="eyebrow">Local account</div><h1>本地账户</h1><p class="muted">单人本地工作区，不需要登录；资料与合同正文只在本机。</p></div></div>
<div class="split"><section class="card"><h2>作者</h2><p><b>罗之之</b> · GitHub <span class="mono">@wushiyi105-jpg</span> · 15071889700</p>
<p class="small muted">本仓按作品集署名表登记的作者信息保留；若需要统一署名，需在发布前明确修改范围。</p>
<h3 style="margin-top:20px">产品</h3><p>{e(domain.TITLE)} {domain.VERSION} · 供应商合同汇编的违约条款定位。</p></section>
<aside class="card"><h2>能力边界</h2><ul class="small muted"><li>页码来自粘贴顺序，不自动对齐 PDF 打印页码。</li><li>关键词命中不等于法律结论。</li><li>BYOK 请求逐次确认，Key 不进入页面和导出。</li><li>本地单用户，无团队权限和远程共享。</li></ul><a class="btn quiet small" href="/help">查看帮助</a></aside></div>"""
    return layout("本地账户", body, active="/app/me")


def page_help() -> str:
    body = """<div class="section-head"><div><div class="eyebrow">Help</div><h1>使用说明</h1><p class="muted">从建索引到复核，再到有证据的外发确认。</p></div></div>
<div class="grid g2"><section class="card"><h2>标准流程</h2><ol><li>新建合同汇编，粘贴分页合同与检索词。</li><li>检查命中页码、条款类型、风险与原文片段。</li><li>先由 BYOK 模型从候选命中中选定正式复核页并说明舍弃理由。</li><li>模型路由完成后，再运行解释、生成和观察。</li><li>需要 BYOK 时，在模型设置中保存端点与 Key。</li><li>每次外发都在待确认页核对消息、Key 指纹与记录版本。</li><li>从详情页导出 JSON，保留页码与原文证据。</li></ol></section>
<section class="card"><h2>边界</h2><ul><li>不自动重发结果未知的模型请求。</li><li>确认绑定记录版本、整个合同汇编集合摘要、配置代际与发送内容摘要。</li><li>导出不包含 API Key。</li><li>本地规则只建立索引和候选命中，不产生正式路由判断。</li><li>关键词命中不等于法律意见，高风险页需人工核对。</li></ul></section></div>
<section class="card" style="margin-top:18px"><h2>键盘与移动</h2><p class="small muted">Tab 可到达导航、表单、确认按钮；焦点有 3px 可见轮廓。页面在 1280、768、390、360 宽度下不产生水平滚动；主操作按钮不小于 44×44 CSS 像素。</p>
<div class="flow"><span>新建</span><span>→</span><span>索引</span><span>→</span><span>路由</span><span>→</span><span>预览</span><span>→</span><span>确认</span><span>→</span><span>导出</span></div></section>"""
    return layout("帮助", body, active="/help")


def page_empty(message: str = "页面不存在") -> str:
    body = f'<div class="card empty"><h1>{e(message)}</h1><p>检查地址，或回到工作台。</p><a class="btn" href="/app">回工作台</a></div>'
    return layout(message, body)
