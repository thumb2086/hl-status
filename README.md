# hl-status：Hyperliquid 自動交易即時狀態頁

一個部署在 Vercel 的單頁狀態看板。它同時顯示兩類資料：

- **決策層（Blob JSON）**：自動交易每輪（每 10 分鐘）把當下判斷寫進一份 `status.json`，上傳到 Vercel Blob 公開儲存；頁面直接讀這份 JSON，顯示權益、最大虧損、觀望清單、持倉、委託、已實現交易紀錄與本輪動作說明。改狀態不用重新部署。
- **即時層（Serverless API）**：`api/` 下的函式在伺服器端代理 Hyperliquid 公開介面（唯讀，不需簽名、不需要私鑰），頁面每 10 秒刷新價格、圖表與帳戶概況。

這份 repo 還包含實際在用的兩份作業文件：交易腳本 `hl_api_trade.py`，與定時任務的完整 prompt 範本（見 `docs/automation-prompt.md`）及完整交易手冊（見 `docs/manual-SKILL.md`）。

## 架構

```
定時任務（每 10 分鐘，見 docs/automation-prompt.md）
  ├─ 讀 Hyperliquid 行情 / 帳戶（唯讀查詢）
  ├─ 依交易手冊判斷：掃描、進場、守穩回踩、風險 sizing
  ├─ 下單走 hl_api_trade.py（agent 簽名）
  └─ 把本輪狀態寫成 status.json → vercel blob put 上傳公開 Blob
                                        │
┌───────────────────────────────────────▼─────────────────────────┐
│ hl-status 頁面（index.html）                                     │
│  ├─ Blob JSON 決策層：status.json（權益/持倉/watch/交易紀錄）      │
│  ├─ /api/mids        所有幣種即時中間價（可選 dex，如 xyz）       │
│  ├─ /api/earn        Earn 供應值 + USDC 池年化（唯讀公開查詢）    │
│  ├─ /api/portfolio   allTime 總值 + 累計盈虧（唯讀公開查詢）      │
│  ├─ /api/account     持倉 + 委託（唯讀公開查詢）                  │
│  └─ /api/candles     K 線圖表資料（代理 candleSnapshot）         │
└──────────────────────────────────────────────────────────────────┘
```

重點設計：

- **唯讀與交易分離**。狀態頁只做公開唯讀查詢（主帳戶地址是公開資訊），不需要任何私鑰，所以頁面本身可以公開。
- **交易金鑰只在本機**。下單腳本 `hl_api_trade.py` 從環境變數 `HYPERLIQUID_AGENT_PRIVATE_KEY` 讀 agent 私鑰，程式不印出金鑰；金鑰檔絕對不進版控（見 `.gitignore` 與 `.env.example`）。
- **狀態與部署解耦**。`status.json` 透過 Blob 更新，頁面不用因為每輪交易判斷而重新部署。

## 資料夾內容

| 路徑 | 說明 |
|---|---|
| `index.html` | 狀態頁本體（單檔，無 build 步驟） |
| `api/mids.js` | 即時報價代理（allMids，可帶 `?dex=xyz`） |
| `api/candles.js` | K 線代理（`?coin=ETH&interval=15m`） |
| `api/portfolio.js` | 組合總值與累計盈虧（`HL_USER_ADDRESS`） |
| `api/account.js` | 持倉與未成交委託（`HL_USER_ADDRESS`） |
| `api/earn.js` | Earn 供應與年化（`HL_USER_ADDRESS`） |
| `hl_api_trade.py` | 本機交易腳本：`info` / `place` / `cancel` / `close` / `leverage` / `trigger` / `lend` / `roundtrip-test` |
| `status.example.json` | `status.json` 的欄位範例（數值歸零，僅供對照欄位） |
| `docs/manual-SKILL.md` | 完整中文交易手冊（含 §8 經驗帳本） |
| `docs/automation-prompt.md` | 每 10 分鐘定時任務的 prompt 範本 |

## 部署步驟

1. **建 Vercel Blob store**：在 Vercel 專案的 Storage 分頁新增 Blob store（access 設為 public），取得公開 URL 前綴（形如 `https://YOUR_STORE_ID.public.blob.vercel-storage.com`）。
2. **設定環境變數**（見下節清單）：在 Vercel 專案設定裡加入 `HL_USER_ADDRESS`（你的主帳戶地址），以及 Blob 的存取權杖（連接 Blob store 到專案後通常會自動注入）。
3. **改頁面上的 Blob URL**：把 `index.html` 裡的 `BLOB_URL` 改成你的 Blob 公開 URL（`.../hl/status.json`）。
4. **部署**：

   ```powershell
   npm i -g vercel   # 若尚未安裝
   vercel deploy --prod
   ```

   原專案沒有 `vercel.json`：`api/*.js` 會被 Vercel 自動偵測為函式，`index.html` 為靜態頁，不需要額外設定。
5. **每輪更新狀態**：定時任務把新狀態寫成 `status.json` 後上傳，頁面會自動讀到新內容（見範本的「每輪寫 status.json」段落）。本機 `.env.local` 只放 Blob 權杖，絕對不要提交（`.gitignore` 已排除）。

## 需要的環境變數（只列名稱，不列值）

| 名稱 | 用在哪裡 | 說明 |
|---|---|---|
| `BLOB_READ_WRITE_TOKEN` | 本機上傳 `status.json` 到 Blob | Vercel Blob 的 read-write 權杖；只放本機 `.env.local`，不進 Git |
| `HL_USER_ADDRESS` | `api/portfolio.js`、`api/account.js`、`api/earn.js` | 你的 Hyperliquid 主帳戶地址（公開唯讀），頁面查詢用 |
| `HYPERLIQUID_MAIN_ADDRESS` | `hl_api_trade.py` | 同上，主帳戶地址 |
| `HYPERLIQUID_AGENT_PRIVATE_KEY` | `hl_api_trade.py` | Agent 私鑰，只放本機環境變數，絕不寫進程式、不提交、不印出 |

範本見 `.env.example`（複製成 `.env.local` 後在本機填值）。

## hl_api_trade.py 用法

先安裝官方 SDK 與簽名工具：

```powershell
pip install hyperliquid-python-sdk eth-account
$env:HYPERLIQUID_MAIN_ADDRESS = "0xYOUR_MAIN_ADDRESS"
$env:HYPERLIQUID_AGENT_PRIVATE_KEY = "你的 agent 私鑰（只在本機環境變數）"
```

子命令範例（金鑰一律用佔位，實際值只存在你的環境）：

```powershell
# 帳戶概況：權益、保證金、可提款、持倉、未成交委託、Earn 狀態
python hl_api_trade.py info

# 限價下單並附掛 TP/SL（grouping positionTpsl，失敗自動退回分送兩張）
python hl_api_trade.py place --coin ETH --side buy --size 0.01 --price 1480 --tp 1550 --sl 1440 --leverage 5

# 市價進場（--type market 時 --price 可省略）
python hl_api_trade.py place --coin ETH --side sell --size 0.01 --type market --tp 1442 --sl 1502 --leverage 5

# 取消委託 / 市價平倉（IOC 限價）/ 單獨觸發單 / 設槓桿
python hl_api_trade.py cancel --coin ETH --oid 123456789
python hl_api_trade.py close --coin ETH --side buy --size 0.01
python hl_api_trade.py trigger --coin ETH --side buy --size 0.01 --trigger 1550 --tpsl tp
python hl_api_trade.py leverage --coin ETH --leverage 10 --cross false

# Earn 借貸池（token 0 = USDC）：存入 / 提款
python hl_api_trade.py lend --op supply --amount 10 --token 0
python hl_api_trade.py lend --op withdraw --amount 5 --token 0

# 連通性自測：掛一張遠離市價的限價單後立刻取消，驗證簽名與通道
python hl_api_trade.py roundtrip-test
```

注意事項（手冊與範本有完整規則）：市價進場後用 `info` 驗證持倉與 TP/SL 都在簿上；下單逾時不要盲目重送，先用 `cloid` 查單狀態再決定；`place` 的 TP/SL 以官方 grouping 附掛，失敗才退回分送。

## 免責聲明

本 repo 為個人自動交易與狀態看板程式碼，僅供學習與技術參考，**非投資建議**，不保證任何收益。加密貨幣合約與槓桿交易風險極高，可能損失全部本金。是否部署、如何設定參數與金鑰、實際下單與否，全部由使用者自行決定並承擔風險。作者不對使用本程式造成的任何損失負責。
