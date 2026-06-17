# cy_trace — 公司 → 關係人 → 政治獻金 追蹤

給一個公司名稱，自動找出它的 **代表人 + 全體董監事（含法人代表）**，再把公司與每位關係人
拿去 **監察院政治獻金公開查閱平臺** 交叉比對，產出完整金流線索。

```bash
python3 cy_trace.py "威爾宣國際事業"
python3 cy_trace.py "綠大實業"
python3 cy_trace.py --uno 22558141 --full --json out.json
python3 cy_trace.py "台積" --pick 22099131      # 同名多筆時指定統編
```

純 Python（只用標準函式庫），不需瀏覽器、不需 API key。

## 為什麼用政府開放資料，而不是 twincn

原始構想是爬 twincn.com 取得董監事。實測 twincn 在 **Sucuri WAF** 後面，對 curl／
Playwright（含真實 Chrome channel、CDP）一律回傳空白；只有掛在使用者「日常已建立信任」的
真實 Chrome 設定檔上才過得了，無法穩定自動化。

董監事的**權威來源本來就是經濟部商工登記**（twincn 也是抓這個）。因此改打 GCIS 開放資料 API，
無 WAF、回傳 JSON、且資料更準。

## 資料來源（三個公開 API）

| 用途 | 端點 |
|---|---|
| 公司名稱關鍵字搜尋 → 統編、代表人 | `data.gcis.nat.gov.tw/od/data/api/6BBA2268-1367-4B42-9CCA-BC17499EBE8C`<br>`$filter=Company_Name like {名稱} and Company_Status eq 01`（**狀態條件必填**） |
| 統編 → 全體董監事（含法人代表） | `data.gcis.nat.gov.tw/od/data/api/4E5F7653-1B91-4DDC-99D5-468530FAE396`<br>`$filter=Business_Accounting_NO eq {統編}` |
| 政治獻金交叉比對 | `ardata.cy.gov.tw/api/v1/search`<br>`?donor={名稱}`（捐贈者）／`?keyword={名稱}`（擬參選人/收受者） |

GCIS 憑證鏈非標準，程式對該主機關閉嚴格驗證。

## 比對邏輯與可信度標記

- **公司**：在 ardata 以公司名搜尋捐贈者；公司捐贈者帶 `donorIdentifier`（= 統編），
  完全相符標 `✓統編相符`（精確命中）。
- **個人**（代表人／董監事）：
  - `?donor=姓名` → 這個人**捐錢給誰**
  - `?keyword=姓名` → 這個人**本身是否為擬參選人/收受者**
  - 個人捐贈者只有**遮罩身分證號**，以首碼推得戶籍縣市：
    - `★戶籍同縣市` — 與公司所在地相符，較可能為本人
    - `⚠戶籍XXX` — 其他縣市，較可能為同名他人

> ⚠️ 同名風險：個人無完整識別碼，戶籍縣市僅供研判，非定論。請以遮罩 ID 首碼自行覆核。

## 使用規範

ardata 使用須知：所查資料「**不得作為提供營利、徵信或其他不正當目的之使用**」。
適用於個人研究／新聞查證；勿用於商業徵信。
