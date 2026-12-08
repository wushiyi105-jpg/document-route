# AGENTS

## 项目定位

Document Route：供应商合同汇编的违约条款定位。版本以 `app/__init__.py` 和 `pyproject.toml` 为准，当前 `0.4.0`。

## 标准入口

```bash
python -m pip install -e ".[dev]"
python -m app.cli demo
python -m app.cli serve --port 8765
```

## 记录与数据

- 默认数据库：`data/document-route.db`（已 gitignore）。
- 环境变量：`DOCUMENT_ROUTE_DB` 指定数据库；`DOCUMENT_ROUTE_SECRET_KEY` 指定 Key 加密主密钥。
- Key 只以 AES-GCM 密文落库，页面和导出不显示原值。
- 导出 JSON 包含合同正文、页级索引、命中、AI 运行和待确认元数据，不包含 Key。

## 测试与证据

```bash
python -m pytest tests -q
python scripts/ui_evidence.py --out ui-evidence
```

- 单元/网页测试在 Python 3.10 和 3.12 上运行。
- UI 证据使用临时 SQLite、合成 OpenAI 兼容服务和合成 Key；不访问真实模型，不发送真实客户数据。
- 远端 CI 为唯一正式证据来源；本地结果只作开发参考。

## 不允许

- 提交真实合同、真实 Key、真实客户数据或模型输出。
- 用真实端点跑测试或生成证据。
- 直接把模型 JSON 写入正式记录；必须经过字段校验和记录版本检查。
- 绕过待确认单直接外发；每次模型请求都要预览并确认。
- 在未更新版本号的情况下修改已发布 tag。

## 目录

- `app/domain.py`：领域、页级索引、命中、模型路由与后续能力、观察工具。
- `app/store.py`：SQLite 迁移、记录版本、待确认单、Key 加密与配置摘要。
- `app/ai.py`：预览、确认、观察、模型输出校验。
- `app/ui.py`：多页 HTML。
- `app/server.py`：HTTP handler 与路由。
- `tests/`：pytest。
- `scripts/ui_evidence.py`：CI 浏览器证据。
- `docs/`：页面、能力、参考和产品标准。
