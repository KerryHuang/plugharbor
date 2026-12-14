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
