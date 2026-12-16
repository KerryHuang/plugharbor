# 流程回顧報告

結論：team wake 接手 prompt 不再進回饋佇列。三個數字：誤收 3 筆、到期指標 3 條（2 未過、1 通過）、新待驗指標 1 條。

**日期**：2026-12-16
**回顧範圍**：回饋佇列 3 筆誤收（20261215095503-1ec27f、20261215100046-379bfb、20261216114645-effb6e），及帳本到期指標（僅本機 Claude Code）
**使用的 Skills**：governance:feedback-review、governance:retrospective、agent-ops:tower
**Plugin 版本**：governance 0.2.0

## 上一版驗證（Step 0）

| 指標 | 判定 | 本次證據 |
|------|------|---------|
| M-20261123-01 implement 入口 | ❌ | 11-24～12-14 叫了 writing-plans／executing-plans／SDD 的 30 個 session，同 session 叫 lifecycle:implement 3 個（10%）；只算設定檔存在後開的 session 為 2／8（25%），判準 ≥80% |
| M-20261123-02 票號先寫後開 | ❌ | commit f7cd191（12-08）補票並改 PR 撞號，判準 0 筆 |
| M-20261123-03 debugging／review 退場 | ✅ | queue／archive／ledger 無要求恢復或找不到的糾正 |

## 根因歸併

| 根因 | 表徵 | 次數 |
|------|------|------|
| `feedback-capture` 靠 prompt 前綴排除機器產生的派工，新增派工來源（team wake）時沒同步加，也沒有測試守著 | wake prompt 內文含「不要再」等字樣即入佇列 | 3 |

## P1

- 問題：wake 接手 prompt 誤收。修復（改）：排除前綴加 `"你是工作卡 "`；測試直接取 `team.py` 的 `WAKE_PROMPT` 首行，措辭改了會紅。
- 取捨：使用者自己以「你是工作卡 」開頭的訊息也不會收。

## 轉交

| 根因 | 歸屬層 | 去向 | 狀態 |
|------|--------|------|------|
| M-01 未過：implement-gate 每 session 只擋一次，擋了仍多半不走 implement（原因未查） | lifecycle plugin（超出本次卡的範圍） | 另開回顧；原指標 if_not 的 (b)：after.md 併入計畫範本、implement 降為選用 | 無產物，待使用者決定是否開卡 |
| M-02 未過：清單自編票號仍會撞號 | 流程 | 依 if_not 改走腳本開票；需先確認看板化（`ticket.planning`）後是否已自然消失 | 無產物，待使用者決定是否開卡 |

另記：`plugins/governance/hooks/tests` 的 pytest 在本機 Windows 有 13 個既有失敗（`main` 同樣），未處理。

## 本次的待驗指標

| 編號 | 指標 | 判準 | 到期條件 | 不如預期時 |
|------|------|------|---------|-----------|
| M-20261216-01 | wake prompt 不入佇列 | governance 0.2.1 發版後，queue＋archive 中 excerpt 以「你是工作卡 」開頭的新筆數＝0 | date: 2027-01-05 | 查實際送進 hook 的 prompt 開頭（是否被包裝），改用固定標記 |

## 版本建議

0.2.0 → 0.2.1（fix：排除 wake 接手 prompt）。
