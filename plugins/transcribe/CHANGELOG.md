# Changelog

格式：每次改動 `skills/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.3.2] - 2026-12-22

- fix：Windows 上背景錄音／轉錄 worker 改用 `CREATE_NO_WINDOW` 取代 `DETACHED_PROCESS`，它開的 ffmpeg 等子程序不再彈主控台視窗。起因：同一寫法在 agent-ops 的自動駕駛看門狗造成視窗不斷彈出。

## [0.3.1] - 2026-12-21

- 起因為健檢發現線上會議錄音同時觸發會議記錄。明確接手單純錄音和逐字稿，交由 meeting-minutes 整理決議。

## [0.3.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [0.2.0] - 2026-12-08

起因：skill 相依檢查第 3 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：接上相依檢查（`deps.json`、`scripts/ensure-deps.py`）。轉錄套件缺件自動裝進 plugin venv、不再問；ffmpeg、BlackHole、whisper 模型（標為大檔）照舊問過才裝。
- feat：移除 `transcribe.py doctor`（由相依檢查取代），新增 `download-model` 子指令；`advisor.py doctor` 的安裝類項目改問 `ensure-deps.py`，保留聲音、裝置、迴路的實測。
- fix：指令改用同一支直譯器（先實跑挑出 `python3` 或 `python`，相依檢查、下載模型、後續腳本沿用，Windows 的 `python3` 空殼不會中招）；`record start --source system|both` 自己檢查 macOS 版本並印出系統錄音授權步驟。
- fix：錄音相依加上獨立宣告的 `ffprobe`（停錄合併要用），缺 `ffmpeg` 或 `ffprobe` 任一支都不算就緒。
- fix：腳本決定要不要改用 plugin venv 時，直接跑 `deps.json` 的 python check；系統 Python 缺 `av` 等套件不再被當成就緒。
- fix：指令裡的直譯器與腳本路徑加引號，路徑含空白也能執行。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 toolkit 整個搬入 `skills/transcribe/`（SKILL.md、`transcribe.py`、`advisor.py`、`advisor-mode.example.json`、`tests/`），內容不變；叫用名改為 `transcribe:transcribe`。
- chore：新增 `package.json`（`pi.skills`）。
