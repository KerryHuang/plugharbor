# Roadmap

開發順序與段表；設計理由在各段連的 spec。列序＝偏好順序，硬依賴寫 ⛔。功能清單見 [feature.md](feature.md)。

| 工作段 | 內容 | 設計 | 狀態 |
|---|---|---|---|
| D1 | 票務雙軌示範第一階段 | [ticket-dual-track](superpowers/specs/2026-11-14-ticket-dual-track-design.md) | 延長觀察：12/08 判不過關（plugharbor 漏開票、自編票號撞號，差異最高 41），同日補齊歸零；12/09～12/13 連續 5 天差異 0 才過關 |
| B2 | plugin 邊界重整階段二：專案層收斂 | [plugin-boundary](superpowers/specs/2026-12-08-plugin-boundary-design.md) | ✅ 已完成（#119） |
| B3 | plugin 邊界重整階段三：個人層改名 | [plugin-boundary](superpowers/specs/2026-12-08-plugin-boundary-design.md) | 未開始（設計：改名放在不改名的部分之後） |
| P3 | skill 相依檢查第 3 批：收編各 plugin 自帶的安裝檢查 | [skill-deps-preflight](superpowers/specs/2026-12-04-skill-deps-preflight-design.md) | ✅ 已完成（#120） |
| P4 | skill 相依檢查第 4 批：漏宣告守衛全面開啟 | [skill-deps-preflight](superpowers/specs/2026-12-04-skill-deps-preflight-design.md) | ✅ 已完成（#121） |
| D2 | 票務雙軌示範第二階段（擴到 Formwright） | [ticket-dual-track](superpowers/specs/2026-11-14-ticket-dual-track-design.md) | 未開始 ⛔ 等：D1 |
| M3 | Session 團隊 M3：討論串與範圍提示 | [session-team](superpowers/specs/2026-12-07-session-team-design.md) | 暫緩：先用 M1、M2 一陣子，依帳本與回饋再定 |
| T2 | Session 塔台第二階段（跨機器、git hook） | [session-tower](superpowers/specs/2026-11-15-session-tower-design.md) | 未開始 |
| L1 | lifecycle 第一批「先刪」 | [lifecycle-split](superpowers/specs/2026-11-15-lifecycle-split-design.md) | 已完成（3.0.0） |
| L2 | lifecycle 第二批「再拆」：tickets、discovery、delivery | [lifecycle-split](superpowers/specs/2026-11-15-lifecycle-split-design.md) | 已完成 |
| L3 | lifecycle 第三批「最後接」 | [lifecycle-split](superpowers/specs/2026-11-15-lifecycle-split-design.md) | 已完成（4.1.0） |
| T1 | Session 塔台單機版 | [session-tower](superpowers/specs/2026-11-15-session-tower-design.md) | 已完成 |
| M1、M2 | Session 團隊名冊、工作卡、路由與喚醒 | [session-team](superpowers/specs/2026-12-07-session-team-design.md) | 已完成（toolkit 0.49.0～0.50.2） |
| B1 | plugin 邊界重整階段一：通用層可獨立安裝 | [plugin-boundary](superpowers/specs/2026-12-08-plugin-boundary-design.md) | 已完成（PR #85、#90） |
| P1、P2 | skill 相依檢查第 1、2 批 | [skill-deps-preflight](superpowers/specs/2026-12-04-skill-deps-preflight-design.md) | 已完成（PR #79、#81） |
