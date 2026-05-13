# PTT 即時通知系統 (PTT Notification Bot)

一個自動監控 PTT 指定看板與關鍵字，並即時推送 LINE 通知的後端系統。
## 專案動機

平常會關注 PTT 上特定看板與關鍵字，因為需要搶票的話無法一直盯著PTT。
因此開發此系統，自動監控新文章並在符合條件時即時推送通知，提高搶二手票成功機率。

## 功能 Features
- 自動監控 PTT 指定看板
- 關鍵字過濾機制
- LINE 即時通知推播
- 使用者個人化追蹤規則
- 重複通知過濾
- ## 技術架構 Tech Stack

- Backend：Python, FastAPI
- Messaging API：LINE Messaging API
- Scheduler：使用sleep定時執行
- Data Storage：JSON）
- Deployment：GCP
- Line - liff 網頁串接簡易新增修改刪除
- 
- ## 系統流程 System Flow
PTT 看板 → 爬蟲抓取新文章 → 關鍵字過濾 → 去重判斷 → LINE 通知推播

## 未來優化 Future Improvements
- Web 後台管理介面
- Docker 化部署
- 提升排程效率與穩定性
