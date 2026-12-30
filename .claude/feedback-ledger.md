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
  - 2026-12-22：⏳ #137 今天已合併（953f1b9），從今天起算觀察期
  - 2026-12-28 ⏳ #137 已於 2026-12-22 合併（953f1b9），觀察期從該日起算；第 6 天，未滿 14 天，無符合訊號的糾正或 friction
  - 2026-12-30：⏳ 自 12-22 合併起 8 天，未滿觀察期；無相關糾正或 friction

## 2026-12-16｜feedback-capture 排除 team wake 接手 prompt

- 來源佇列：20261215095503-1ec27f, 20261215100046-379bfb, 20261216114645-effb6e
- 目標檔：`plugins/governance/hooks/feedback-capture.py`（commit b97d538，governance 0.2.1）
- 改了什麼：前綴排除清單加 `"你是工作卡 "`，team wake 的 WAKE_PROMPT 不再進回饋佇列；`hooks/tests/feedback-hooks.sh` 補測試（先紅後綠）
- 強制方式：hook
- 預期效果：回顧時不再出現 wake 接手 prompt 的雜訊
- 驗效訊號：佇列中 excerpt 以「你是工作卡」開頭的筆數（只算 governance 0.2.1 載入後開的 session）
- 狀態：✅ 生效
- 驗效紀錄：
  - 2026-12-16 ⏳ 改動當天；本機快取已有 0.2.1
  - 2026-12-22：⏳ 改動後 6 天；佇列無「你是工作卡」開頭的筆數
  - 2026-12-28 ⏳ 改動後 12 天，未滿 14 天；佇列與 archive 無以「你是工作卡」開頭的筆數
  - 2026-12-30：✅ 改動後滿 14 天；佇列與 archive 無「你是工作卡」開頭的筆數，同期間 plugharbor 內有其他糾正

## 2026-12-22｜換新 session 走 handoff，在場喚醒豁免上限

- 來源佇列：20261217140624-008446, 20261217141406-5d8b96, 20261217144816-15c9ea
- 目標檔：`plugins/agent-ops/skills/team/`（SKILL.md、team.py）、`handoff/SKILL.md`
- 改了什麼：team 與 handoff 互相指路，同一件工作換新 session 走 handoff；使用者在場的主 session 喚醒不受每日上限與同卡冷卻限制（commit 69b3ee1，PR #180）
- 強制方式：腳本 `team.py`＋文字
- 預期效果：使用者不必自己開 pane 接續工作
- 驗效訊號：使用者抱怨又叫他自己開 session／pane，或該自我輪替卻開新 pane
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-23：⏳ 已合併；本機 plugin 更新並重開 session 後才生效
  - 2026-12-30：⏳ 改動後 8 天；無相關糾正

## 2026-12-22｜空缺卡可直接寫內容

- 來源佇列：20261217153205-c68675
- 目標檔：`plugins/agent-ops/skills/team/`（SKILL.md、team.py）
- 改了什麼：沒人持有過的空缺卡，不用認領就能改收件匣以外各節（commit 69b3ee1，PR #180）
- 強制方式：腳本 `team.py`
- 預期效果：被喚醒的 worker 不再讀到空卡
- 驗效訊號：friction 提到空卡、card update 被拒
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-23：⏳ 已合併；本機 plugin 更新並重開 session 後才生效
  - 2026-12-30：⏳ 改動後 8 天；無相關 friction

## 2026-12-22｜輪替前先查終端

- 來源佇列：20261222104324-b316ed
- 目標檔：`plugins/agent-ops/skills/handoff/`（SKILL.md、self-rotate.sh）
- 改了什麼：新增 `--check`，找不到終端或 session 不符就不回報已交接；中途失敗會發系統通知（commit 69b3ee1，PR #180）
- 強制方式：腳本 `self-rotate.sh`
- 預期效果：輪替失敗時當場知道
- 驗效訊號：輪替／交接後使用者問「怎麼停了」「怎麼停住了」
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-23：⏳ 已合併；本機 plugin 更新並重開 session 後才生效
  - 2026-12-30：⏳ 改動後 8 天；無相關糾正

## 2026-12-22｜feedback-capture 排除 Orca 系統訊息

- 來源佇列：20261222082917-626db6, 20261222083002-bae184
- 目標檔：`plugins/governance/hooks/feedback-capture.py`
- 改了什麼：前綴排除清單加 `"[Orca: "`，補測試（commit 69b3ee1，PR #180）
- 強制方式：hook
- 預期效果：佇列不再出現 Orca 注入訊息
- 驗效訊號：佇列中 excerpt 以「[Orca: 」開頭的筆數（只算 governance 0.4.2 載入後的 session）
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-23：⏳ 已合併；本機 plugin 更新並重開 session 後才生效
  - 2026-12-30：⏳ 改動後 8 天；佇列無「[Orca: 」開頭的筆數

## 2026-12-30｜feedback-capture 去掉 SDK 派工的開場白再判斷

- 來源佇列：20261223100734-a97f1c, 20261223125331-0b340f, 20261225010521-29bea9, 20261225025105-5e8e67, 20261228005558-cafd36, 20261228005654-26ab8d, 20261228005654-9e2f1c, 20261228014451-387550
- 目標檔：`plugins/governance/hooks/feedback-capture.py`
- 改了什麼：判斷前先去掉「First user message of a new coding session:」，既有的「唯讀任務」等排除清單才比對得到；補測試（governance 0.4.3）
- 強制方式：hook＋測試 `plugins/governance/hooks/tests/feedback-hooks.sh`
- 預期效果：派工 prompt 不再被當成使用者糾正
- 驗效訊號：佇列中 excerpt 以「First user message」或「唯讀任務」開頭的筆數（只算 governance 0.4.3 載入後的 session）
- 狀態：觀察中
- 驗效紀錄：
  - 2026-12-30：⏳ 改動當天；測試先紅後綠
