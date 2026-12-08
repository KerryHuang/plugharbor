# transcribe

本機錄音與語音轉逐字稿，不上雲端、不分講者。

## 安裝

```bash
claude plugin marketplace add https://github.com/KerryHuang/plugharbor.git
claude plugin install transcribe@plugharbor
```

## Skill

本機語音轉逐字稿（`skills/transcribe/scripts/transcribe.py`）：Mac Apple Silicon 用 mlx-whisper、其他平台用 faster-whisper，輸出經 OpenCC `s2twp` 轉台灣繁體，每段 `[hh:mm:ss] 文字`。相依由 skill 第一步的 `scripts/ensure-deps.py transcribe` 檢查：轉錄套件自動裝進 plugin venv，ffmpeg、whisper 模型（`transcribe.py download-model`）等問過才裝。不上雲端、不分講者。另有 `record devices|start|status|stop`：背景用麥克風錄音、每 300 秒一個 16 kHz wav 分段，錄音與 session 脫鉤，`stop` 合併成無損的 `recording.flac`，長度核對一致後刪除分段；錄音需要 ffmpeg。線上會議可用 `record start --source system|both` 一併錄系統播放的對方聲音（Mac 需 macOS 14.2+、Python 3.11+、`catap`，用 Core Audio tap，不必裝虛擬音訊驅動；Windows 尚未驗證、暫不開放），`live start` 會在錄音中逐段轉錄到 `transcript.md`。會議 AI 顧問「小小」（`advisor.py`，Mac）：在 `--source both` 錄音上偵測「嘿，小小」，以場合檔限定的唯讀工具呼叫 `claude -p`，用 `say` 經 BlackHole 2ch 與聚合裝置把回答送進會議，發言另存 `advisor.md`；`advisor.py doctor` 做開會前檢查（安裝類項目沿用 `ensure-deps.py` 的結果，另測聲音、裝置與迴路）。

## 測試

```bash
python3 -m pytest plugins/transcribe/skills/transcribe/tests -v   # 需 opencc-python-reimplemented
```
