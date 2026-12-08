# doc-convert

PDF 轉 Word／Excel，版面與內容須與原檔一致。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install doc-convert@plugharbor
```

## 環境需求

| 項目 | 用途 | 備註 |
|------|------|------|
| Pillow | `pdf-converter` 擬真度比對 | 同上，自動裝 |
| Word 或 LibreOffice | `pdf-converter` 的回轉驗證（docx 轉回 PDF 比對） | 擇一；Windows 優先用 Word，其他情況用 `soffice --headless`。都沒有時 verify 退出碼 3 |
| pymupdf、python-docx、openpyxl、numpy | `pdf-converter` 萃取與生成 | 缺件由 `scripts/ensure-deps.py pdf-converter` 自動裝進 plugin venv |

## skills 與 agents

| 名稱 | 類型 | 說明 |
|------|------|------|
| `pdf-converter` | skill | PDF 轉 Word／Excel 且版面內容一致：機器萃取、回轉三軸驗證迴圈、佔位符範本模式。回轉用 Word 或 LibreOffice。 |
| `doc-fidelity-reviewer` | agent | 讀 `pdf-converter` 的 verify-report.json 與 diff PNG，翻成修正指示或判可接受放行。唯讀；由 `pdf-converter` 於 soft_fail 時派發。 |

## 其他 CLI

skill 以 Claude Code 用語撰寫；Pi 等其他 harness 先讀 `references/harness-terms.md`。Codex／Pi 只保證 skill 載入得到，跨 CLI 的叫用語法未實測。
