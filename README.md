# 冷鏈隨行（UNO R4 WiFi ＋ iPhone 離線監測與融化二分類套件）

一套專為機車車廂冷鏈運送（如巧克力脆皮雪糕保冷實驗，詳見 [內容.md](內容.md)）設計的離線感測、紀錄與 AI 融化風險二分類系統。全程不依賴行動網路與外部資料庫，資料以純 JSON 儲存與管理。

---

## 資料夾結構

```text
coldchain_iphone/
├── README.md                    # 本說明文件
├── 內容.md                      # 雪糕保冷實驗配置、採買清單與變因控制
├── r4_mobile_server/            # Arduino UNO R4 WiFi 燒錄專案
│   ├── r4_mobile_server.ino     # 韌體（感測、90 分鐘環形緩衝、Wi-Fi AP 與 HTTP API）
│   └── web_page.h               # 內嵌離線手機網頁（由 web/build_page.py 自動生成）
├── web/                         # 手機端前端原始碼（零外部相依）
│   ├── index.html               # 頁面結構與樣式
│   ├── app.js                   # 輪詢、補抓、IndexedDB、趨勢計算與 AI 推論邏輯
│   └── build_page.py            # 將 index.html + app.js 打包為 r4_mobile_server/web_page.h
├── tools/                       # 電腦端資料處理與模型訓練工具（純 Python 標準庫）
│   ├── json_to_csv.py           # 彙整 experiments/*.json 為 Excel 可開啟的 CSV 報表
│   └── train_melt_model.py      # 訓練溫度＋震動「融化／不融化」二分類模型
└── experiments/                 # 存放手機匯出的 *.json、產出的 CSV 與 melt_model.json
```

---

## 一、硬體規格與接線

- **開發板**：**Arduino UNO R4 WiFi**（不可使用 UNO R3，需內建 `WiFiS3`）
- **Arduino IDE 需安裝**：
  - 開發板套件：`Arduino UNO R4 Boards`
  - 程式庫：`OneWire`、`DallasTemperature`（`Wire` 與 `WiFiS3` 為內建；IMU 直接透過原生 `Wire` 讀取，**不需安裝 `Adafruit_MPU6050`**）

| 元件 | 腳位對應 | 備註 |
| :--- | :--- | :--- |
| **DS18B20 溫度感測器** | `DATA → D2`、`VCC → 5V`、`GND → GND` | DATA 與 VCC 間需接 **4.7kΩ 上拉電阻**；12-bit 解析度、每 750ms 更新 |
| **MPU-6500 / MPU-6050** | `SDA → A4`、`SCL → A5`、`VCC → 5V/3.3V`、`GND → GND` | 自動偵測 `0x68` / `0x69` 位址；量程 ±8g、~20Hz 低通濾波、50Hz（20ms）持續取樣 |
| **狀態 LED（選配，可不接）** | 綠 `D6`、黃 `D7`、紅 `D8`（串 220～330Ω 電阻） | 紅閃爍＝感測異常／無 Wi-Fi；紅恆亮＝超溫；黃＝震動後 2 秒；綠＝正常 |

---

## 二、板子端韌體說明（`r4_mobile_server/r4_mobile_server.ino`）

### 預設參數（可於 `.ino` 頂部修改）
- **Wi-Fi 熱點名稱（SSID）**：`ColdChain-R4`
- **Wi-Fi 密碼**：`123456789`
- **固定網址**：`http://192.168.4.1/`
- **打包間隔與離線緩衝**：`PACKET_INTERVAL_MS = 15000`（每 15 秒打包 1 筆）、`CAPACITY = 360`（RAM 環形緩衝 360 筆 ≈ **90 分鐘**）。開機感測就緒後立即產生第 1 筆。
- **震動偵測**：打包間隔雖為 15 秒，但 MPU-6500 仍維持 **50Hz 持續監測**，每筆紀錄保存該 15 秒區間的**最大震動峰值**與**超過門檻次數**。
- **警報門檻**：`TEMP_LIMIT = 8.0°C`（解除 `7.5°C`）、`SHOCK_LIMIT = 30.0 m/s²`（解除 `15.0 m/s²`）。正式測雪糕時可依需求調低 `TEMP_LIMIT`。

### 開機序列埠自檢（鮑率 `115200`）
- 通電後最多等待 1.5 秒給電腦序列埠（接行動電源時不卡住），立刻印出 `=== 開機感測器檢查 ===` 顯示 `[DS18B20]` 與 `[IMU]` 狀態。
- 等待 5 秒完成 Wi-Fi AP 啟動後，再次印出 `=== 系統就緒 ===`（含即時溫度、IMU I2C 位址與 `http://192.168.4.1`）。

### HTTP 端點
- `GET /` 或 `GET /index.html`：回傳內嵌的離線手機網頁（`web_page.h`）。
- `GET /api/samples?after=<seq>`：回傳尚未接收的樣本（單次最多 60 筆，手機會自動續抓），包含 `boot_id`、`oldest_seq`、`latest_seq`、`shock_limit_ms2`、`sample_interval_ms` 與 `samples` 陣列。

---

## 三、手機端功能與實測操作流程（`web/`）

1. 板子接上行動電源，等待約 5～7 秒讓熱點啟動。
2. iPhone 連上 Wi-Fi **`ColdChain-R4`**（密碼 **`123456789`**），出現「無網際網路」提示仍維持連線。
3. 使用 **Safari** 開啟 `http://192.168.4.1/`：
   - **設定／模擬**：將資料來源切換為 **`UNO R4 WiFi 實測`**，確認震動門檻與板子一致（預設 `30 m/s²`），按「測試／重新連線」確認右上角變成 **`板子實測`**。
   - **實驗紀錄**：填寫實驗名稱、情境與備註（冷／熱車、冰瓶數量、氣溫等），按 **「開始實驗」** 後放進車廂出發。
   - **騎乘中**：手機每 2 秒輪詢板子；若途中鎖屏或訊號中斷，只要板子未斷電且不超過 90 分鐘，回連後會自動依 `seq` 補抓全部數據（若板子重啟導致 `boot_id` 改變，則自動將原實驗標記為中斷）。
   - **抵達開箱**：確認已補抓追上最新數據後，在「開箱結果標記」選取 **`0 - 未融化（完好）`** 或 **`1 - 已融化（軟化／出水／受損）`**（忘記選也可事後在歷史清單按「標記融化」切換），再按 **「結束並儲存」**。
   - **匯出備份**：在歷史清單按 **「匯出實驗」**，下載 `<實驗名稱>_<日期時間>.json`（格式 `coldchain_mobile_v1`），傳回電腦放進 `experiments/` 資料夾。

### 網頁即時功能
- **即時監測**：箱內溫度、線性趨勢外推（實測採 3 分鐘視窗、$R^2 \ge 0.6$）、最近 30 秒震動事件、最近 30 分鐘溫度走勢圖（模擬模式為 5 分鐘）、現場人工事件標記（補冰／固定／備註）。
- **AI 預測卡片**：可離線載入電腦訓練出的 **`coldchain_melt_clf_v1`（融化風險二分類模型）**，或相容原本的 `coldchain_ridge_v1`（60 秒溫度回歸模型）。

---

## 四、電腦端資料整理與模型訓練（`tools/`）

不需安裝任何第三方 Python 套件，直接於專案根目錄執行：

### 1. 將 JSON 整理為 Excel CSV 報表
```powershell
python tools/json_to_csv.py
```
- 讀取 `experiments/` 內所有 `coldchain_mobile_v1` 格式的 `.json`。
- 產出 UTF-8 BOM 編碼（Excel 開啟不亂碼）：
  - `experiments/all_summary.csv`：每趟總覽（名稱、融化標記、時長、起訖／高低／均溫、最大與平均震動強度、震動事件總數、備註與人工事件）。
  - `experiments/all_readings.csv`：全部實驗每 15 秒一筆的完整時序明細。

### 2. 訓練「溫度＋震動」融化二分類模型
```powershell
python tools/train_melt_model.py
```
- 條件：至少需 **4 筆**已標記的實驗，且同時包含 `0`（未融化）與 `1`（已融化）；除讀取 JSON 內的 `session.melted` 外，也相容於備註中寫入 `融化=0` / `融化=1`。
- 演算法：標準化 **L2 邏輯迴歸**（預設 `--l2 0.5`，另支援 `--dir`、`--out` 參數），使用 5 項整趟特徵：
  1. `max_temp_c`（最高溫度 °C）
  2. `avg_temp_c`（平均溫度 °C）
  3. `duration_min`（運送時長 分鐘）
  4. `max_shock_ms2`（最大震動峰值 m/s²）
  5. `avg_shock_ms2`（平均震動強度 m/s²）
- 輸出：在終端機印出**留一交叉驗證（LOOCV）準確率、混淆矩陣與各項特徵權重**，並產出 `experiments/melt_model.json`（可直接傳回 iPhone 網頁載入即時推論）。

---

## 五、修改前端後的打包步驟

若修改了 `web/index.html` 或 `web/app.js`，執行以下指令重新生成 `r4_mobile_server/web_page.h`：

```powershell
python web/build_page.py
```

接著用 Arduino IDE 重新開啟並上傳 `r4_mobile_server/r4_mobile_server.ino` 至 UNO R4 WiFi 即可生效。
