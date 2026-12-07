# 冷鏈隨行（UNO R4 WiFi + iPhone 離線監測與融化二分類套件）

## 資料夾結構

```text
coldchain_iphone/
├── README.md                  # 本說明文件
├── 內容.md                    # 雪糕保冷實驗配置與採買清單
├── r4_mobile_server/          # Arduino UNO R4 WiFi 燒錄專案
│   ├── r4_mobile_server.ino   # 韌體（DS18B20 + MPU-6500/6050、15秒/360筆緩衝、開機自檢）
│   └── web_page.h             # 內嵌於板子的離線手機頁（由 web/build_page.py 生成）
├── web/                       # 手機端網頁原始碼
│   ├── index.html
│   ├── app.js
│   └── build_page.py          # 修改前端後執行，重新更新 web_page.h
├── tools/                     # 電腦端資料整理與 AI 訓練腳本（純 JSON，免 SQLite）
│   ├── json_to_csv.py         # 將 experiments/*.json 轉成 Excel CSV 報表
│   └── train_melt_model.py    # 訓練溫度＋震動「融化／不融化」二分類模型
└── experiments/               # 放置手機匯出的 *.json、輸出的 CSV 與 melt_model.json
```

## 硬體接線（Arduino UNO R4 WiFi）

- **DS18B20 溫度探頭**：`DATA → D2`（DATA 與 VCC 間接 4.7kΩ 上拉電阻）、`VCC → 5V`、`GND → GND`。
- **MPU-6500 / MPU-6050 震動模組**：`SDA → A4`、`SCL → A5`、`VCC → 5V/3.3V`（依模組規格）、`GND → GND`。
- **LED（選配，可不接）**：綠 `D6`、黃 `D7`、紅 `D8`。

## 快速使用流程

1. **燒錄板子**：用 Arduino IDE 開啟 `r4_mobile_server/r4_mobile_server.ino`，開發板選 `Arduino UNO R4 WiFi` 並上傳。開序列埠（`115200`）可看到開機感測器自檢結果。
2. **手機連線紀錄**：
   - iPhone 連 Wi-Fi：`ColdChain-R4`（密碼 `coldchain123`），提示無網際網路仍維持連線。
   - Safari 開啟 `http://192.168.4.1/` →「設定／模擬」切換為 **`UNO R4 WiFi 實測`** → 確認右上角顯示 **`板子實測`**。
   - 到「實驗紀錄」填名稱與備註 → 按「開始實驗」出發（每 15 秒存 1 筆，板子可離線緩衝 90 分鐘）。
   - 抵達停車重連等數秒補抓完畢 → 開箱後選取 **`0 - 未融化`** 或 **`1 - 已融化`** → 按「結束並儲存」→「匯出實驗」將 `.json` 存回電腦 `experiments/`。
3. **電腦整理報表與訓練二分類模型**：
   ```powershell
   # 產生 Excel 可直接開啟的總覽與明細 CSV
   python tools/json_to_csv.py

   # 訓練「溫度＋震動」融化二分類模型，輸出 experiments/melt_model.json
   python tools/train_melt_model.py
   ```
4. **修改手機網頁後重新打包**：
   ```powershell
   python web/build_page.py
   ```
   打包後重新燒錄 `r4_mobile_server/r4_mobile_server.ino` 即生效。
