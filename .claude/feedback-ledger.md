# 回饋改動帳本

由 /feedback-review 維護。每條改動經人審核准；狀態：觀察中／✅ 生效／❌ 無效。

## 2026-12-14｜pull 後提醒同步本機設定（post-merge hook）

- 來源佇列：20261208092549-e4fa5c（agent friction；缺口：沒有機制在 pull 後提醒跑 install.sh）
- 目標檔：`scripts/hooks/post-merge`（新，issue #137 實作）
- 改了什麼：pull／merge 後跑 `setup/install.sh --check`，有差異（exit 3）就印出修正指令；只提醒不擋
- 強制方式：git hook `scripts/hooks/post-merge`（尚未實作，見 #137）
- 預期效果：開工時本機 user 層設定不再悄悄落後 repo
- 驗效訊號：plugharbor session 中 install.sh --check 報 rules／shared DIFF 的 friction，或「設定沒同步／規則是舊的」的糾正（metrics M-20261208-01 同步追蹤）
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-14 ⏳ 已核准、開票 #137，尚未實作；實作合併後才開始計觀察期
  - 2026-12-16 ⏳ #137 狀態 OPEN；期間 plugharbor 內無設定未同步相關糾正
  - 2026-12-28 ⏳ #137 已於 2026-12-22 合併（953f1b9），觀察期從該日起算；第 6 天，未滿 14 天，無符合訊號的糾正或 friction

## 2026-12-16｜feedback-capture 排除 team wake 接手 prompt

- 來源佇列：20261215095503-1ec27f, 20261215100046-379bfb, 20261216114645-effb6e
- 目標檔：`plugins/governance/hooks/feedback-capture.py`（commit b97d538，governance 0.2.1）
- 改了什麼：前綴排除清單加 `"你是工作卡 "`，team wake 的 WAKE_PROMPT 不再進回饋佇列；`hooks/tests/feedback-hooks.sh` 補測試（先紅後綠）
- 強制方式：hook
- 預期效果：回顧時不再出現 wake 接手 prompt 的雜訊
- 驗效訊號：佇列中 excerpt 以「你是工作卡」開頭的筆數（只算 governance 0.2.1 載入後開的 session）
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-16 ⏳ 改動當天；本機快取已有 0.2.1
  - 2026-12-28 ⏳ 改動後 12 天，未滿 14 天；佇列與 archive 無以「你是工作卡」開頭的筆數
