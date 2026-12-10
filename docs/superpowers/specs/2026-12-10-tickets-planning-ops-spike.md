# GitHub Projects 排序 spike

日期：2026-12-10。對象：拋棄式私有 repo 與 Project（4 張 issue），一個 table 檢視、一個 board 檢視，都不設排序。

## 問題

`items(orderBy:{field:POSITION})` 讀到的順序，和使用者在網頁拖拉看到的順序是否一致？`updateProjectV2ItemPosition` 寫的順序，網頁是否照著顯示？

## 結果

順序由上到下，數字是 issue 編號。

| # | 操作 | 網頁順序 | API 順序 |
|---|---|---|---|
| 0 | 建立後 | （未看） | 1、2、3、4 |
| 1 | API：4 移到最上（不帶 `afterId`） | （未看） | 4、1、2、3 |
| 2 | API：1 移到 3 之後（帶 `afterId`） | （未看，由第 3 列起點反映） | 4、2、3、1 |
| 3 | 網頁 table：3 拖到最上 | 3、4、2、1 | 3、4、2、1 |
| 4 | 網頁 board：1 拖到最上 | board 與 table 都是 1、3、4、2 | 1、3、4、2 |

結論：**POSITION 一致**。table 與 board 共用同一份項目順序，`rank-move` 照原案做。

## 附註

- API 移動的結果沒有當下在網頁核對；第 3 列的網頁結果等於「第 2 列順序再把 3 拖到最上」，可知網頁讀到了 API 寫的順序。
- 計畫原定網頁拖拉三次，實做兩次（table、board 各一）。
- `item-add` 之後立刻讀看板曾少一筆，幾秒後才齊：寫後讀回要重試。
- 檢視若自己設了排序欄位，畫面順序不看 POSITION；拖拉排段要用不設排序的檢視。
