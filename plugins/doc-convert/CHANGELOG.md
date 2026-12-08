# Changelog

格式：每次改動 `skills/`、`agents/`、`references/` 時，於最上方新增版本條目並同步 bump 版號（規則見 `.claude/rules/version-consistency.md`）。

## [0.3.0] - 2026-12-09

起因：skill 相依檢查第 4 批（spec 2026-12-04-skill-deps-preflight-design）
- fix：相依檢查句型的腳本路徑加引號，plugin 路徑含空白時不再斷掉（實測原寫法回 exit 2）。
- docs：`references/deps-preflight.md` 新增延後宣告檔 `<用途>-deps.json` 的規則。

## [0.2.0] - 2026-12-08

起因：skill 相依檢查第 3 批（spec 2026-12-04-skill-deps-preflight-design）
- feat：`pdf-converter` 接上相依檢查（`deps.json`、`scripts/ensure-deps.py`），取代 SKILL.md 裡手動的 import 驗證與安裝指令。Python 套件自動裝進 plugin venv（`~/.local/share/plugharbor/venv/doc-convert`；Windows 在 `%LOCALAPPDATA%`），不再用 `pip install --user`；LibreOffice 照舊問過才裝。
- fix：`pdf_extract.py` 在 Python 3.9（macOS 內建 `python3`）因型別註記起不來；共用 venv 用 `python3` 的版本建立，所以一併修。
- fix：先實跑挑出能執行的直譯器（`python3`，不行再 `python`），相依檢查與腳本沿用。
- fix：相依檢查後由 `pick_python.py` 實測整組套件挑直譯器，不再因 plugin venv 存在（可能空的或裝一半）就改用它。
- fix：指令裡的直譯器與腳本路徑加引號，路徑含空白也能執行。
- chore：舊的專用環境 `~/.venvs/pdf-converter` 不再使用，不自動搬移或刪除，可自行刪掉。

## [0.1.0] - 2026-12-08

起因：公司 marketplace 要沿用部分 plugharbor（使用者 2026-12-08），邊界證據見 `docs/audits/2026-12-08-plugin-boundary/`。
- feat：新 plugin。自 browser-docs 搬入 `skills/pdf-converter/` 與 `agents/doc-fidelity-reviewer.md`，內容不變；叫用名改為 `doc-convert:pdf-converter`。
- chore：新增 `package.json`（`pi.skills`）；`references/harness-terms.md` 加入同步副本組。
