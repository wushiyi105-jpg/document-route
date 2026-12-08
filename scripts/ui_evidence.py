"""CI-only browser evidence for Document Route.

Starts the real HTTP handler with a temporary SQLite database, proves local
rules refuse to fabricate an official route, then drives two distinct valid
BYOK model plans through the synthetic OpenAI-compatible model. It also covers
the clean no-candidate route, routed explain/generate/observe, batch retry,
export and drift blocking. No real key, model, customer data or outbound
network is used.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import struct
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from app import __version__, domain, server
from app.store import Store


class SyntheticModel(BaseHTTPRequestHandler):
    calls = 0
    requests: list[dict] = []

    def _json(self, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).calls += 1
        auth = self.headers.get("Authorization", "")
        type(self).requests.append(
            {
                "path": self.path,
                "model": body.get("model"),
                "authorization_sha256": hashlib.sha256(auth.encode("utf-8")).hexdigest()[:16],
            }
        )
        prompt = json.loads(body["messages"][1]["content"])
        capability = prompt.get("capability")
        history = prompt.get("history", [])
        record = prompt.get("record", {})
        if capability == "observe":
            if not history:
                content = {"action": "list_hits", "args": {}, "reason": "先确认命中页码与风险"}
            elif history[-1]["tool"] == "list_hits":
                hits = history[-1]["result"].get("hits", [])
                if hits:
                    content = {
                        "action": "page_detail",
                        "args": {"page": hits[0]["page"]},
                        "reason": "按 list_hits 的实际结果读取首个命中页",
                    }
                else:
                    content = {"action": "search_policy", "args": {}, "reason": "没有命中，核对检索规则"}
            elif history[-1]["tool"] == "page_detail":
                content = {"action": "search_policy", "args": {}, "reason": "原文已读取，核对检索规则"}
            else:
                content = {"action": "finish", "args": {}, "reason": "工具结果已足够，结束观察"}
        elif capability == "judge":
            hits = record.get("hits", [])
            selected = []
            excluded = []
            if hits:
                ordered = sorted(hits, key=lambda item: int(item["page"]))
                target = ordered[0] if int(record.get("version", 0)) % 2 == 0 else ordered[-1]
                for hit in ordered:
                    if hit is target:
                        selected.append(
                            {
                                "page": hit["page"],
                                "clause_id": hit.get("clause_id", f"P{hit['page']}"),
                                "finding": f"第 {hit['page']} 页命中{hit.get('clause_type')}，模型选定为正式复核页。",
                                "source_ref": hit.get("source_ref", f"P{hit['page']}"),
                            }
                        )
                    else:
                        excluded.append(
                            {
                                "page": hit["page"],
                                "reason": "该候选只作线索，本次不进入正式复核页。",
                            }
                        )
            content = {
                "title": "违约条款模型路由",
                "verdict": "needs_review" if hits else "blocked",
                "risk": "high" if hits else "medium",
                "confidence": 0.84,
                "summary": f"模型从 {len(hits)} 条候选命中中选定 {len(selected)} 页正式复核。",
                "findings": selected,
                "excluded": excluded,
                "missing": [] if hits else ["当前检索词没有候选命中，不能据此断言合同不存在相关条款。"],
                "next_action": "核对正式复核页原文、金额与期限。",
            }
        elif capability == "explain":
            review = record.get("review") or {}
            findings = review.get("findings", [])
            content = {
                "title": "为什么这些页被正式复核",
                "body": "模型路由选定的正式复核页：" + "、".join(f"第 {item['page']} 页" for item in findings),
                "citations": [item["page"] for item in findings[:10]],
                "uncertainties": ["关键词命中不等于法律结论。"],
            }
        else:
            review = record.get("review") or {}
            findings = review.get("findings", [])
            body = "# 违约条款定位说明\n\n" + "\n".join(
                f"- 第 {item['page']} 页：{item.get('finding', '')}" for item in findings
            )
            content = {
                "title": "违约条款定位说明",
                "body": body,
                "suggestions": [{"page": item["page"], "text": "核对原文与期限。"} for item in findings[:5]],
                "editable": True,
            }
        self._json(
            {
                "choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 6},
            }
        )

    def log_message(self, *args: object) -> None:
        return


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("not a PNG")
    return struct.unpack(">II", data[16:24])


def post(port: int, path: str, data: dict[str, str] | None = None) -> tuple[int, str, str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    body = urllib.parse.urlencode(data or {})
    conn.request("POST", path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    response = conn.getresponse()
    text = response.read().decode("utf-8")
    result = (response.status, response.getheader("Location") or "", text)
    conn.close()
    return result


def get(port: int, path: str) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    conn.request("GET", path)
    response = conn.getresponse()
    data = response.read()
    status = response.status
    conn.close()
    return status, data


def capture(
    page,
    base: str,
    path: str,
    filename: str,
    out: Path,
    width: int,
    manifest: list[dict],
    *,
    check_overflow: bool = True,
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(base + path, wait_until="networkidle")
    if check_overflow:
        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        if overflow:
            raise AssertionError(f"horizontal overflow at {width}px: {path}")
    target = out / filename
    page.screenshot(path=str(target), full_page=True)
    data = target.read_bytes()
    pixel_width, pixel_height = png_size(data)
    manifest.append(
        {
            "file": filename,
            "path": path,
            "viewport": f"{width}x900",
            "pixels": f"{pixel_width}x{pixel_height}",
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tmp = tempfile.TemporaryDirectory()
    synthetic = ThreadingHTTPServer(("127.0.0.1", 0), SyntheticModel)
    threading.Thread(target=synthetic.serve_forever, daemon=True).start()
    SyntheticModel.calls = 0
    SyntheticModel.requests = []
    store = Store(Path(tmp.name) / "app.db")
    server.STORE = store
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_port
    base = f"http://127.0.0.1:{port}"
    manifest: list[dict] = []
    try:
        def create(data: dict[str, str]) -> str:
            status, location, body = post(port, "/app/sets/create", data)
            if status != 303:
                raise AssertionError(f"create failed: {status} {body[:300]}")
            return location.rsplit("/", 1)[-1]

        dirty = create(
            {
                "title": "2026 供应商合同汇编",
                "supplier": "华东仓储服务有限公司",
                "pages": "第 1 页 付款周期为 30 日。\n"
                "---\n"
                "第 2 页 逾期付款构成违约，应支付违约金；逾期超过 30 日可解除合同。\n"
                "---\n"
                "第 3 页 交付地点为上海仓，验收后付款。\n"
                "---\n"
                "第 4 页 因违约造成全部损失的，应赔偿。\n",
                "query": "违约 赔偿 解除",
            }
        )
        clean = create(
            {
                "title": "无命中合同样本",
                "supplier": "江南物流",
                "pages": "第 1 页 交付地点为上海仓。\n---\n第 2 页 争议提交上海仲裁委员会。\n",
                "query": "惩罚性赔偿",
            }
        )
        draft = create(
            {
                "title": "待模型路由草稿",
                "supplier": "草稿供应商",
                "pages": "第 1 页 交付周期为 15 日。\n---\n第 2 页 逾期交付应承担违约责任。",
                "query": "违约",
            }
        )
        create(
            {
                "title": "键盘录入合同",
                "supplier": "键盘供应商",
                "pages": "第 1 页 逾期交付构成违约。",
                "query": "违约",
            }
        )
        dirty_hits = store.get(dirty)["result"]["hits"]
        if len(dirty_hits) < 2:
            raise AssertionError(f"seed dirty set should have at least two hits: {dirty_hits}")
        if store.get(clean)["result"]["hits"]:
            raise AssertionError("seed clean set should have no hits")

        store.save_settings(
            {
                "mode": "local",
                "base_url": "https://api.openai.com/v1",
                "model_name": "local-rules",
                "timeout_seconds": "5",
                "max_output_tokens": "256",
                "daily_limit": "40",
            }
        )
        local_calls_before = SyntheticModel.calls
        local_runs_before = len(store.list_runs(dirty))
        local_sets_before = len(store.list(domain.KIND, 500))
        status, _, body = post(port, f"/app/sets/{dirty}/ai/judge", {})
        if status != 400 or "本地规则" not in body:
            raise AssertionError(f"local judge was not refused: {status} {body[:200]}")
        local_refused = {
            "http_status": status,
            "page_has_refusal": "本地规则" in body,
            "model_calls_before": local_calls_before,
            "model_calls_after": SyntheticModel.calls,
            "runs_before": local_runs_before,
            "runs_after": len(store.list_runs(dirty)),
            "sets_before": local_sets_before,
            "sets_after": len(store.list(domain.KIND, 500)),
            "record_status": store.get(dirty)["result"]["status"],
        }
        if SyntheticModel.calls != local_calls_before:
            raise AssertionError("local refusal sent a model request")
        if len(store.list_runs(dirty)) != local_runs_before:
            raise AssertionError("local refusal wrote an AI run")

        store.save_settings(
            {
                "mode": "byok",
                "base_url": f"http://127.0.0.1:{synthetic.server_port}/v1",
                "model_name": "synthetic-ui-model",
                "timeout_seconds": "5",
                "max_output_tokens": "256",
                "daily_limit": "20",
            },
            api_key="sk-synthetic-ui",
        )
        gate_calls_before = SyntheticModel.calls
        status, _, body = post(port, f"/app/sets/{draft}/ai/explain", {})
        if status != 400 or "模型路由" not in body:
            raise AssertionError(f"pre-route explain was not refused: {status} {body[:200]}")
        route_gate = {
            "http_status": status,
            "model_calls_before": gate_calls_before,
            "model_calls_after": SyntheticModel.calls,
            "record_status": store.get(draft)["result"]["status"],
        }
        if SyntheticModel.calls != gate_calls_before:
            raise AssertionError("pre-route capability gate sent a model request")

        def confirm(pending_id: str, record_id: str) -> str:
            status, location, body = post(port, f"/app/ai/pending/{pending_id}/confirm", {"record_id": record_id})
            if status != 303:
                raise AssertionError(f"confirm failed: {status} {body[:200]}")
            return location

        def route_judge(record_id: str) -> str:
            status, location, body = post(port, f"/app/sets/{record_id}/ai/judge", {})
            if status != 303:
                raise AssertionError(f"judge preview failed: {status} {body[:200]}")
            pending_id = location.rsplit("/", 1)[-1]
            run_location = confirm(pending_id, record_id)
            if not run_location.startswith("/app/ai/runs/"):
                raise AssertionError(f"judge did not finish into a run: {run_location}")
            return run_location.rsplit("/", 1)[-1]

        clean_route_run = route_judge(clean)
        if store.get(clean)["result"]["status"] != "needs_review":
            raise AssertionError("empty-candidate clean route did not become needs_review")
        if store.get(clean)["result"]["model_routed"] is not True:
            raise AssertionError("empty-candidate clean route was not marked model_routed")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(device_scale_factor=1, locale="zh-CN")
            capture(page, base, "/", "01-landing-1280.png", out, 1280, manifest)
            capture(page, base, "/app", "02-workbench-1280.png", out, 1280, manifest)
            capture(page, base, "/app/sets/new", "03-new-set-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/sets/{draft}", "04-draft-detail-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/sets/{draft}", "05-draft-detail-390.png", out, 390, manifest)
            capture(page, base, f"/app/sets/{dirty}", "06-dirty-draft-1280.png", out, 1280, manifest)
            capture(page, base, "/app/settings/ai", "07-settings-1280.png", out, 1280, manifest)

            runs = {}
            status, location, body = post(port, f"/app/sets/{dirty}/ai/judge", {})
            if status != 303:
                raise AssertionError(f"core judge preview failed: {status} {body[:200]}")
            pending_first = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/pending/{pending_first}", "08-core-pending-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/pending/{pending_first}", "09-core-pending-390.png", out, 390, manifest)
            run_location = confirm(pending_first, dirty)
            if not run_location.startswith("/app/ai/runs/"):
                raise AssertionError(f"core judge did not finish into a run: {run_location}")
            runs["judge"] = run_location.rsplit("/", 1)[-1]
            first_record = store.get(dirty)
            if first_record["result"]["status"] != "routed":
                raise AssertionError("first model route did not mark the record routed")
            first_review = first_record["result"]["review"]
            first_digest = first_review["plan_digest"]
            capture(page, base, f"/app/sets/{dirty}", "10-core-routed-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/sets/{dirty}", "11-core-routed-768.png", out, 768, manifest)
            capture(page, base, f"/app/sets/{dirty}", "12-core-routed-390.png", out, 390, manifest)
            capture(page, base, f"/app/sets/{dirty}", "13-core-routed-360.png", out, 360, manifest)
            capture(page, base, f"/app/ai/runs/{runs['judge']}", "14-core-route-run-1280.png", out, 1280, manifest)

            status, location, body = post(port, f"/app/sets/{dirty}/ai/judge", {})
            if status != 303:
                raise AssertionError(f"second judge preview failed: {status} {body[:200]}")
            pending_second = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/pending/{pending_second}", "15-second-pending-1280.png", out, 1280, manifest)
            run_location = confirm(pending_second, dirty)
            if not run_location.startswith("/app/ai/runs/"):
                raise AssertionError(f"second judge did not finish into a run: {run_location}")
            runs["judge2"] = run_location.rsplit("/", 1)[-1]
            second_record = store.get(dirty)
            second_review = second_record["result"]["review"]
            if second_review["plan_digest"] == first_digest:
                raise AssertionError("two valid model plans produced the same official plan digest")
            capture(page, base, f"/app/sets/{dirty}", "16-second-routed-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['judge2']}", "17-second-route-run-1280.png", out, 1280, manifest)

            for capability in ("explain", "generate"):
                status, location, body = post(port, f"/app/sets/{dirty}/ai/{capability}", {})
                if status != 303:
                    raise AssertionError(f"{capability} failed: {status} {body[:200]}")
                runs[capability] = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/runs/{runs['explain']}", "18-explain-run-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['generate']}", "19-generate-run-1280.png", out, 1280, manifest)
            status, _, _ = post(port, f"/app/sets/{dirty}/memo", {"memo": "第 4 页全部损失赔偿条款需法务复核。"})
            if status != 303:
                raise AssertionError("memo save after model route failed")

            status, location, body = post(port, f"/app/sets/{dirty}/ai/observe", {})
            if status != 303:
                raise AssertionError(f"observe preview failed: {status} {body[:200]}")
            pending_one = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/pending/{pending_one}", "20-observe-pending-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/pending/{pending_one}", "21-observe-pending-390.png", out, 390, manifest)
            status, location, body = post(port, f"/app/ai/pending/{pending_one}/confirm", {"record_id": dirty})
            if status != 303:
                raise AssertionError(f"observe first step failed: {status} {body[:200]}")
            pending_two = location.rsplit("/", 1)[-1]
            calls_after_first = SyntheticModel.calls
            status, location, _ = post(port, f"/app/ai/pending/{pending_one}/recover", {})
            if status != 303 or location != f"/app/ai/pending/{pending_two}":
                raise AssertionError("completed step did not recover to the same next pending")
            if SyntheticModel.calls != calls_after_first:
                raise AssertionError("recovering a completed step sent another model request")
            recovery = {
                "from_pending": pending_one,
                "to_pending": pending_two,
                "model_calls_before": calls_after_first,
                "model_calls_after": SyntheticModel.calls,
            }
            for _ in range(3):
                status, location, body = post(port, f"/app/ai/pending/{pending_two}/confirm", {"record_id": dirty})
                if status != 303:
                    raise AssertionError(f"observe step failed: {status} {body[:200]}")
                pending_two = location.rsplit("/", 1)[-1]
            runs["observe"] = pending_two

            status, location, body = post(port, f"/app/sets/{clean}/ai/observe", {})
            if status != 303:
                raise AssertionError("clean observe preview failed")
            clean_pending = location.rsplit("/", 1)[-1]
            for _ in range(3):
                status, location, body = post(port, f"/app/ai/pending/{clean_pending}/confirm", {"record_id": clean})
                if status != 303:
                    raise AssertionError(f"clean observe step failed: {status} {body[:200]}")
                clean_pending = location.rsplit("/", 1)[-1]
            runs["observe_clean"] = clean_pending
            dirty_steps = [step["tool"] for step in store.get_run(runs["observe"])["output"]["steps"]]
            clean_steps = [step["tool"] for step in store.get_run(runs["observe_clean"])["output"]["steps"]]
            if dirty_steps != ["list_hits", "page_detail", "search_policy", "finish"]:
                raise AssertionError(f"unexpected dirty branch: {dirty_steps}")
            if clean_steps != ["list_hits", "search_policy", "finish"]:
                raise AssertionError(f"unexpected clean branch: {clean_steps}")

            capture(page, base, f"/app/ai/runs/{clean_route_run}", "22-clean-route-run-1280.png", out, 1280, manifest)
            capture(page, base, "/app/ai", "23-ai-audit-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['observe']}", "24-observe-run-1280.png", out, 1280, manifest)
            capture(page, base, "/app/sets", "25-sets-list-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['observe_clean']}", "26-observe-clean-1280.png", out, 1280, manifest)
            capture(page, base, "/app", "27-workbench-390.png", out, 390, manifest)
            capture(page, base, "/app/sets/new", "28-new-set-390.png", out, 390, manifest)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + "/app/sets/new", wait_until="networkidle")
            page.locator("#title").focus()
            page.keyboard.type("键盘录入合同汇编")
            page.locator("#supplier").focus()
            page.keyboard.type("键盘供应商")
            page.locator("#query").focus()
            page.keyboard.type("违约")
            page.locator("#pages").focus()
            page.keyboard.type("第 1 页 逾期交付构成违约。")
            page.locator("#title").focus()
            keyboard_target = out / "29-keyboard-form-1280.png"
            page.screenshot(path=str(keyboard_target), full_page=True)
            keyboard_data = keyboard_target.read_bytes()
            keyboard_width, keyboard_height = png_size(keyboard_data)
            manifest.append(
                {
                    "file": keyboard_target.name,
                    "path": "/app/sets/new",
                    "viewport": "1280x900",
                    "pixels": f"{keyboard_width}x{keyboard_height}",
                    "bytes": len(keyboard_data),
                    "sha256": hashlib.sha256(keyboard_data).hexdigest(),
                    "keyboard_focus": True,
                }
            )
            page.locator('form[action="/app/sets/create"] button[type="submit"]').focus()
            page.keyboard.press("Enter")
            page.wait_for_url(re.compile(r"/app/sets/[a-f0-9]{12}$"), timeout=15000)
            keyboard_run = page.url.rsplit("/", 1)[-1]
            capture(page, base, f"/app/sets/{keyboard_run}", "30-keyboard-created-1280.png", out, 1280, manifest)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + "/app/sets/new", wait_until="networkidle")
            page.locator("#batch-title").fill("批量导入合同汇编")
            page.locator("#batch-supplier").fill("批量供应商")
            page.locator("#batch-query").fill("违约 赔偿")
            page.locator("#batch-files").set_input_files(
                [
                    {"name": "批合同.txt", "mimeType": "text/plain", "buffer": "付款 30 日\n---\n逾期构成违约，支付违约金".encode()},
                    {"name": "批合同.txt", "mimeType": "text/plain", "buffer": "赔偿全部损失，可解除合同".encode()},
                    {"name": "损坏.md", "mimeType": "text/markdown", "buffer": b"\xff\xfe\x00broken"},
                    {"name": "扫描件.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7 synthetic"},
                ]
            )
            batch_form_target = out / "31-batch-import-form-1280.png"
            page.screenshot(path=str(batch_form_target), full_page=True)
            batch_form_data = batch_form_target.read_bytes()
            batch_form_width, batch_form_height = png_size(batch_form_data)
            manifest.append(
                {
                    "file": batch_form_target.name,
                    "path": "/app/sets/new",
                    "viewport": "1280x900",
                    "pixels": f"{batch_form_width}x{batch_form_height}",
                    "bytes": len(batch_form_data),
                    "sha256": hashlib.sha256(batch_form_data).hexdigest(),
                    "batch_files_selected": 4,
                }
            )
            page.locator('form[action="/app/sets/import"] button[type="submit"]').click()
            page.wait_for_url(re.compile(r"/app/sets/[a-f0-9]{12}$"), timeout=20000)
            batch_record = page.url.rsplit("/", 1)[-1]
            initial_batch = store.get(batch_record)["result"]
            if initial_batch["file_summary"]["failed"] != 2:
                raise AssertionError(f"batch seed should have two failed files: {initial_batch['file_summary']}")
            if [item["file_id"] for item in initial_batch["files"]] != ["f1", "f2", "f3", "f4"]:
                raise AssertionError("batch file identities are not stable")
            if initial_batch["files"][0]["name"] != initial_batch["files"][1]["name"]:
                raise AssertionError("same-name files were not preserved independently")
            capture(page, base, f"/app/sets/{batch_record}", "32-batch-queue-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/sets/{batch_record}", "33-batch-queue-390.png", out, 390, manifest)

            retry_three = page.locator('form[action$="/retry"]').filter(
                has=page.locator('input[name="file_id"][value="f3"]')
            )
            retry_three.locator('input[type="file"]').set_input_files(
                {"name": "修正.md", "mimeType": "text/markdown", "buffer": "补充违约赔偿".encode()}
            )
            retry_three.locator('button[type="submit"]').click()
            page.wait_for_url(re.compile(r"/app/sets/[a-f0-9]{12}\?message="), timeout=20000)
            retry_four = page.locator('form[action$="/retry"]').filter(
                has=page.locator('input[name="file_id"][value="f4"]')
            )
            retry_four.locator('input[type="file"]').set_input_files(
                {"name": "修正扫描.txt", "mimeType": "text/plain", "buffer": "扫描件转写后的违约条款".encode()}
            )
            retry_four.locator('button[type="submit"]').click()
            page.wait_for_url(re.compile(r"/app/sets/[a-f0-9]{12}\?message="), timeout=20000)
            retried_batch = store.get(batch_record)["result"]
            if retried_batch["file_summary"]["failed"] != 0:
                raise AssertionError(f"batch retry did not clear failures: {retried_batch['file_summary']}")
            if {hit["file_id"] for hit in retried_batch["hits"]} != {"f1", "f2", "f3", "f4"}:
                raise AssertionError("retried files do not contribute hits")
            capture(page, base, f"/app/sets/{batch_record}", "34-batch-retried-1280.png", out, 1280, manifest)
            capture(
                page,
                base,
                f"/app/sets/{batch_record}/export?inline=1",
                "35-batch-export-390.png",
                out,
                390,
                manifest,
                check_overflow=False,
            )
            capture(
                page,
                base,
                f"/app/sets/{dirty}/export?inline=1",
                "36-export-390.png",
                out,
                390,
                manifest,
                check_overflow=False,
            )

            status, location, body = post(port, f"/app/sets/{dirty}/ai/judge", {})
            if status != 303:
                raise AssertionError(f"drift preview failed: {status} {body[:200]}")
            drift_pending = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/pending/{drift_pending}", "37-pending-frozen-target-1280.png", out, 1280, manifest)
            calls_before_drift = SyntheticModel.calls
            status, _, body = post(
                port,
                "/app/settings/ai",
                {
                    "mode": "byok",
                    "base_url": f"http://127.0.0.1:{synthetic.server_port}/v1",
                    "model_name": "synthetic-drift-model",
                    "timeout_seconds": "5",
                    "max_output_tokens": "256",
                    "daily_limit": "20",
                },
            )
            if status != 200:
                raise AssertionError(f"drift settings change failed: {status} {body[:200]}")
            status, _, body = post(port, f"/app/ai/pending/{drift_pending}/confirm", {"record_id": dirty})
            if status != 409:
                raise AssertionError(f"drift confirmation was not blocked: {status} {body[:200]}")
            if SyntheticModel.calls != calls_before_drift:
                raise AssertionError("drift-blocked confirmation sent a model request")
            drift_record = store.get_pending(drift_pending)
            if not drift_record or drift_record["status"] != "error":
                raise AssertionError("drift confirmation did not become an error state")
            capture(page, base, f"/app/ai/pending/{drift_pending}", "38-drift-blocked-1280.png", out, 1280, manifest)
            browser.close()

        status, data = get(port, f"/app/sets/{dirty}/export")
        if status != 200:
            raise AssertionError("export failed")
        export = out / "document-route-export.json"
        export.write_bytes(data)
        exported = json.loads(data)
        if b"sk-" in data:
            raise AssertionError("export leaked a key-like string")
        if exported["exported_record"]["result"].get("model_routed") is not True:
            raise AssertionError("exported core record is not model-routed")
        if not exported["exported_record"]["result"].get("review"):
            raise AssertionError("exported core record has no formal review")
        manifest.append(
            {
                "file": export.name,
                "path": f"/app/sets/{dirty}/export",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "record_id": dirty,
                "record_version": exported["exported_record"]["version"],
            }
        )
        status, data = get(port, f"/app/sets/{batch_record}/export")
        if status != 200:
            raise AssertionError("batch export failed")
        batch_export = out / "document-route-batch-export.json"
        batch_export.write_bytes(data)
        batch_exported = json.loads(data)
        batch_files = batch_exported["exported_record"]["result"]["files"]
        if any("retry_b64" in item for item in batch_files):
            raise AssertionError("batch export leaked retry source")
        if "queued_pages" in batch_exported["exported_record"]["result"]:
            raise AssertionError("batch export leaked queued pages")
        manifest.append(
            {
                "file": batch_export.name,
                "path": f"/app/sets/{batch_record}/export",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "record_id": batch_record,
                "record_version": batch_exported["exported_record"]["version"],
                "file_count": len(batch_files),
                "file_ids": [item["file_id"] for item in batch_files],
            }
        )
        report = {
            "product": "Document Route",
            "version": __version__,
            "record_id": dirty,
            "clean_record_id": clean,
            "keyboard_record_id": keyboard_run,
            "batch_record_id": batch_record,
            "batch_import": {
                "initial_file_summary": initial_batch["file_summary"],
                "retried_file_summary": retried_batch["file_summary"],
                "file_ids": [item["file_id"] for item in retried_batch["files"]],
                "same_name_files": initial_batch["files"][0]["name"] == initial_batch["files"][1]["name"],
                "hit_file_ids": sorted({hit["file_id"] for hit in retried_batch["hits"]}),
                "source_refs": sorted({hit["source_ref"] for hit in retried_batch["hits"]}),
            },
            "runs": runs,
            "recovery": recovery,
            "local_refused": local_refused,
            "route_gate": route_gate,
            "core_route": {
                "initial": {
                    "selected": [item["page"] for item in first_review["findings"]],
                    "excluded": [item["page"] for item in first_review["excluded"]],
                    "run_id": runs["judge"],
                    "plan_digest": first_digest,
                    "record_version": first_record["version"],
                },
                "second": {
                    "selected": [item["page"] for item in second_review["findings"]],
                    "excluded": [item["page"] for item in second_review["excluded"]],
                    "run_id": runs["judge2"],
                    "plan_digest": second_review["plan_digest"],
                    "record_version": second_record["version"],
                },
                "plan_digest_differs": first_digest != second_review["plan_digest"],
                "final_status": store.get(dirty)["result"]["status"],
                "final_model_routed": store.get(dirty)["result"]["model_routed"],
                "final_review_run_id": store.get(dirty)["result"]["review_run_id"],
            },
            "clean_route": {
                "selected": [item["page"] for item in store.get(clean)["result"]["review"]["findings"]],
                "excluded": [item["page"] for item in store.get(clean)["result"]["review"]["excluded"]],
                "status": store.get(clean)["result"]["status"],
                "model_routed": store.get(clean)["result"]["model_routed"],
                "run_id": clean_route_run,
            },
            "observe_branches": {
                "hits": {"tools": dirty_steps, "run_id": runs["observe"]},
                "clean": {"tools": clean_steps, "run_id": runs["observe_clean"]},
            },
            "observe_confirmations": {
                "hits": 4,
                "clean": 3,
                "recovery_no_resend": True,
            },
            "files": manifest,
            "context_scope": "all_document_sets",
            "ui_list_limit": 500,
            "synthetic_model_sent": True,
            "synthetic_model_calls": SyntheticModel.calls,
            "synthetic_http_targets": SyntheticModel.requests,
            "drift_blocked": {
                "pending_id": drift_pending,
                "http_status": 409,
                "pending_status": drift_record["status"],
                "model_calls_before": calls_before_drift,
                "model_calls_after": SyntheticModel.calls,
            },
            "real_model_sent": False,
            "identity_authenticated": False,
            "screen_reader_tested": False,
            "wcag_full_audit": False,
            "horizontal_overflow": False,
            "key_leak": False,
        }
        (out / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"files": len(manifest), "record_id": dirty}, ensure_ascii=False))
    finally:
        httpd.shutdown()
        httpd.server_close()
        synthetic.shutdown()
        synthetic.server_close()
        server.STORE = None
        tmp.cleanup()


if __name__ == "__main__":
    main()
