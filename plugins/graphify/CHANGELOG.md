# Changelog

格式：每次改動 `skills/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.3.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- docs：`video-deps.json` 納入 CI 的格式與漏宣告檢查；安裝時機不變。
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [0.2.0] - 2026-12-08

起因：skill 相依檢查第 3 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：接上相依檢查（`deps.json`、`scripts/ensure-deps.py`）。缺 `graphifyy` 時自動裝進 plugin venv，不再用 `pip install` 裝進使用者的直譯器；`GRAPHIFY_PYTHON` 或 `uv tool` 已裝好的照樣沿用。
- feat：直譯器改在 skill 第一步挑定（`GRAPHIFY_PYTHON` → plugin venv → `python3` → `uv tool` 環境），相依檢查前先實跑挑出 `python3` 或 `python`（Windows 的 `python3` 可能是空殼）。
- fix：`modes.md` 的 git hook 與 CLAUDE.md 整合指令改成 `<直譯器> -m graphify …`；只裝在 plugin venv 時 PATH 上沒有 `graphify`。
- fix：指令裡的直譯器變數一律加引號，路徑含空白也能執行。
- fix：whisper 模型檢查改用 faster-whisper 自己的名稱解析做離線查找，`large`、`turbo` 這類別名不再永遠判缺件。
- fix：影音轉錄的套件與 whisper 模型納入相依宣告（`video-deps.json`），偵測到影音檔才由 `video_preflight.py` 處置：套件自動裝進 plugin venv（有沒有 uv 都行），模型問過才下載；裝不起來就說明原因、跳過影音。轉錄指令加 `HF_HUB_OFFLINE=1`，不會沒問就下載模型。
- fix：影音套件鎖 `av<17`（faster-whisper 1.2.1 配 PyAV 19 解碼會丟 `TypeError`）。直接裝套件、不走 graphify 的 `video` extra：extra 的 Python 3.11 限制是 graphify 的 marker，faster-whisper 自己宣告 3.9 以上。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 research 搬入 `skills/graphify/`，內容不變；叫用名改為 `graphify:graphify`。
- chore：補齊授權檔——`LICENSE`（Apache License 2.0 全文）、`LICENSE-MIT`、`NOTICE`，皆取自上游 v8 分支；`plugin.json` 的 `license` 為 `Apache-2.0`。新增 `package.json`（`pi.skills`）。
