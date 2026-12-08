# graphify

把任何資料夾（程式碼、文件、論文、圖片、影音）建成知識圖譜，輸出互動 HTML、GraphRAG JSON 與 `GRAPH_REPORT.md`；支援 `--update` 增量與 `query`／`path`／`explain` 查詢。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install graphify@plugharbor
```

`graphifyy`（Python 套件，需 Python 3.10 以上）缺件時由 skill 第一步自動裝進 plugin venv；已用 `uv tool install graphifyy` 或 `GRAPHIFY_PYTHON` 指定的直譯器裝好就直接沿用。

## Skill

| 名稱 | 說明 |
|------|------|
| `graphify` | 建圖、`--update` 增量、`query`／`path`／`explain` 查詢。只能手動 `/graphify` 觸發。直譯器可用 `GRAPHIFY_PYTHON` 指定。 |

lifecycle、tickets、discovery、delivery 的 graphify-integration 參考檔會叫用本 skill 查詢與更新圖譜；沒裝就照該檔「失敗處理」跳過。

## 授權與來源

本 plugin 的 skill 改寫自 [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify)（v8 分支），以 Apache License 2.0 散布，另含以 MIT 授權的部分。授權全文見 `LICENSE`、`LICENSE-MIT`，著作權聲明見 `NOTICE`。
