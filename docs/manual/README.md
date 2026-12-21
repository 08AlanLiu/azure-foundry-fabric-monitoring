---
title: Azure Foundry Monitoring V1.0 Partner Manual Deployment Guide
description: Manual deployment guide for Azure Foundry monitoring in a customer-owned Fabric environment.
---

## Azure Foundry Monitoring V1.0 | Partner 手動部署手冊

## 手動部署流程圖

![Partner 手動部署流程圖](../../assets/Manual-Deployment-Flow.svg)

**部署順序：** 準備客戶環境 → Azure 權限 → Eventhouse / KQL Schema → Connections → 4 條 Pipeline → 首次採集 → Dashboard → 驗收通過後啟用排程。

[單獨開啟流程圖](../../assets/Manual-Deployment-Flow.svg) ｜ [Mermaid 流程圖原始檔](../../assets/Manual-Deployment-Flow.mmd)

所有操作的檔案路徑以 Repository 根目錄為準。先閱讀 [安全要求](../../SECURITY.md)。

**從這裡開始：** 先閱讀本 README，再依 Step 5 開啟 [Pipeline 詳細配置附錄](Pipeline-Manual-Settings.md)。所有必要的 KQL 和 JSON 已隨包提供。

**適用對象：** Partner 技術人員。以 Azure Portal / Microsoft Fabric 網頁操作完成部署，不使用 `deploy.sh`、`deploy.py` 或其他 Fabric 自動部署腳本。跨 Tenant 授權可選用隨附的 Cloud Shell V4.2 腳本，不需本地 CLI、Notebook 或額外運行時 Azure Compute；不使用 Cost Management。

**版本：** V1.0 部署候選版；依已匯出的方案定義整理，尚未在新客戶環境實際完成端到端部署。先手動驗收，再開啟排程。

## 1. 部署前準備

| 項目 | 要求 |
|---|---|
| 客戶環境 | 客戶自己的主 Tenant、Fabric Workspace、可用 Fabric Capacity（F4 為初始評估基準） |
| 部署帳號 | Workspace Contributor 或以上所需權限，並具目標 KQL Database Admin 權限 |
| 監控帳號 | 客戶自己的組織帳號；目標 Azure 訂閱 Reader、Fabric Pipeline 執行及必要 KQL 讀寫權限 |
| 文件 | 本包 `db/`、`templates/`、`Pipeline-Manual-Settings.md`；如有已審查可外發的原生 Pipeline ZIP，可使用匯入捷徑 |

使用客戶專用 Workspace；不要在其他客戶的 Workspace 操作。所有 OAuth、訂閱、Database 與 Pipeline 引用均須指向本客戶。不要直接分發原始來源環境的 ZIP、憑證或歷史數據。

## 2. 手動部署步驟

### Step 1｜確認 Azure 權限

單一 Tenant：Azure Portal → 訂閱 →「访问控制 (IAM)」→「添加角色分配」→ Reader，選擇客戶監控帳號（由有授權權限的人員執行）。確認所有預期訂閱均已授權，不必使用 Lighthouse。

跨 Tenant：建議使用已附上的 `foundry-lighthouse-setup-v4.2.sh`，在客戶主 Tenant 的 Azure Cloud Shell (Bash) 上傳並執行：

```bash
bash foundry-lighthouse-setup-v4.2.sh
```

確認監控帳號及授權範圍，依提示輸入 `YES`。各外部 Tenant 的授權管理員登入各自 Tenant，將同一腳本上傳至 Home 目錄，執行主 Tenant 生成的授權命令。回到主 Tenant，以監控帳號執行腳本生成的 `--verify-only` 命令核對可見訂閱。也可由管理員使用 Azure Lighthouse 的 ARM 委派方式手動授權；不應以外部 Tenant 的一般 IAM 指派取代跨 Tenant 委派。不得使用上一客戶的 Tenant / Principal ID。

**完成標準：** 監控帳號可查詢所有預期訂閱與資源；未委派的訂閱不會自動納入。

### Step 2｜建立 Eventhouse 和 KQL Database

1. 登入 [Microsoft Fabric](https://app.fabric.microsoft.com/)，開啟目標 Workspace。
2. 選擇「+ 新建项」→ Eventhouse（事件屋），名稱填 `FoundryMonitoring`。
3. Fabric 一般會自動建立同名 KQL Database；已有該子資料庫就直接使用，不要再建一個。若未建立，在 Eventhouse 內選「+ 数据库」，建立讀寫資料庫 `FoundryMonitoring`。
4. 開啟 KQL Database 的 `FoundryMonitoring_queryset`，確認查詢的目標資料庫正確。從資料庫詳細資訊複製本環境 **Query URI**，供後續 Dashboard 使用。

### Step 3｜初始化資料庫 Schema

開啟 `db/InitializeDatabase.kql`，將完整內容貼入 Queryset，**全選整段**後執行。這個檔案使用 `.execute database script with (ThrowOnErrors=true) <|` 批次建立資料庫物件；錯誤時停止，但不自動回滾。

如果介面不支援批次管理指令，改用 `db/DatabaseSchema.kql`，按順序逐條選取並執行完整管理指令（Function 的大括號必須完整選取）。不要將多個指令當成一個普通查詢執行。

分別執行：

```kusto
.show tables
```

```kusto
.show functions
```

**完成標準：** 6 張正式 Table、15 個 Function；所有 Schema 指令成功。空表屬正常，尚未開始採集。Function 建立使用 skipvalidation，仍須在首次採集後實際查詢驗證。

| 資料表 | 用途 | 保留 |
|---|---|---:|
| FoundryCollectionRaw | 原始 Metrics | 90 天 |
| FoundryResourceInventory | 資源及部署清單 | 7 天 |
| FoundryRetailPricingRaw | 官方價格原始資料 | 730 天 |
| FoundryPricingRefreshHistory | 成功發布批次 | 730 天 |
| FoundryModelPricing | 價格配置相容表 | 730 天 |
| FoundryModelMeterMapping | 核准的 Meter 對應 | 730 天 |

Hot Cache 為 7 天。仍在使用的 Approved Mapping 需定期核對保留期限，避免過期。此版 Schema 不含 `FoundryUsageMinuteFixed` 實體表，Dashboard 直接使用現有查詢 Function。

### Step 4｜建立三個 Web v2 Connections

Fabric →「设置」→「管理连接和网关」→「新建」；或在 Web Activity 的「连接」中新增。以下為建議名稱，可使用客戶現有且設定一致的連線。

| 名稱 | URL | 身份验证 | Token audience |
|---|---|---|---|
| Azure-ARM-OAuth | `https://management.azure.com/` | Organizational account | `https://management.azure.com/` |
| Fabric-API-OAuth | `https://api.fabric.microsoft.com/` | Organizational account | `https://api.fabric.microsoft.com` |
| Azure-Pricing-Web | `https://prices.azure.com/api/retail/prices` | Anonymous | 不適用 |

三者使用 Web v2、無 Gateway；匿名價格連線為 Public，OAuth 連線為 Organizational。ARM 與 Fabric API 建議同一客戶監控帳號登入。KQL Activity / Lookup 的資料庫連線在 Pipeline 中另行選擇新建的 `FoundryMonitoring`；不要將 KQL 當成 Web v2，也不要帶入來源連線 ID。

### Step 5｜建立四條 Pipeline

**方法 A（有已審查可外發的原生 ZIP 時）：** Workspace →「+ 新建项」→ Data pipeline →「主页」→ Import（导入）→ 選擇原生 ZIP → 選擇本客戶的連線 → Use this template。按下表順序完成、保存並重新檢查設定。Discovery 的原始匯出包含 Writer；若匯入時已建立 Writer，就沿用該 Writer，勿再重複建立。若要更正同名衝突或匯入自動產生的子 Pipeline，先確認 InvokeInventoryWriter 的目標後再操作。

**方法 B（本包完整手動重建路徑）：** 逐條建立空白 Data pipeline，按 `Pipeline-Manual-Settings.md` 設定所有 Activity、參數、分支、動態表達式及連線。`templates/Foundry-*.json` 是經參數化的工程參考定義，**不是 Portal 可直接匯入的原生 ZIP**。本手動包不附含來源客戶資訊的原始 ZIP，不需要自行改寫 Pipeline JSON ID 或呼叫部署 API。

| 順序 | Pipeline | 用途 |
|---:|---|---|
| 1 | Foundry-KQL-Writer | 序列化 KQL 寫入 |
| 2 | Foundry-Resource-Discovery | 發現 Subscription / Resource / Deployment |
| 3 | Foundry-Pricing-Refresh | 官方價格分頁採集及發布 |
| 4 | Foundry-Metrics-Collector | 採集每分鐘粒度 Token Metrics |

每條 Pipeline 點擊畫布空白 →「设置」→ Concurrency = 1；原有 ForEach Batch Count = 10，兩者不可混淆。暫不啟用排程。

**必要的重新綁定（匯入或手動建立皆需核對）：**

| Pipeline | Activity | 目標 |
|---|---|---|
| KQL-Writer | ExecuteKQL | 本客戶 KQL Database；參數 KQLCommand |
| Resource-Discovery | GetAllSubscriptionsARG、GetFoundryResources、ForEachResource 內 GetModelDeployments | Azure-ARM-OAuth |
| Resource-Discovery | InvokeInventoryWriter（ForEach 內） | 本 Workspace 的 Foundry-KQL-Writer；等待完成 |
| Resource-Discovery | PublishInventory | 本客戶 KQL Database |
| Pricing-Refresh | GetRetailPricePage（Until 內） | Azure-Pricing-Web |
| Pricing-Refresh | SaveRetailPriceFirst500、SaveRemainingPrices、ValidatePricingBatch、PublishPricing | 本客戶 KQL Database |
| Metrics-Collector | LookupResourceInventory、SaveMetricsBatch | 本客戶 KQL Database |
| Metrics-Collector | GetCombinedMetrics（ForEach 內） | Azure-ARM-OAuth |
| Metrics-Collector | GetAllMetricsResults | Fabric-API-OAuth |

保留 Activity 原名，否則其他動態表達式可能無法解析。Metrics 的 URL 必須使用 `PT1M`，時間窗為 TriggerTime -17 到 -2 分鐘（本部署版）；若匯入早期原始 ZIP，將 -12 改為 -17，以保留 5 分鐘重疊。詳細表達式已附在附錄，不需要自行撰寫。

### Step 6｜首次手動運行並驗證資料

進入每條 Pipeline →「主页」→ Run /「运行」，確認保存後再運行。**等上一條成功並驗證後才開始下一條。** Writer 不單獨運行，由 Discovery 呼叫。

| 順序 | 手動執行 | 驗證 |
|---:|---|---|
| 1 | Foundry-Resource-Discovery | 最新 `IsComplete=true` 批次涵蓋客戶預期訂閱、資源及模型 |
| 2 | Foundry-Pricing-Refresh | `FoundryPricingRefreshHistory` 有 `Published`；官方價格有數據 |
| 3 | Foundry-Metrics-Collector | 最新寫入批次的 Resource 集合與 Inventory 一致；Token Function 可查詢 |

在 Queryset 開啟 `db/ValidateData.kql`，逐段執行。常用的最小驗證：

```kusto
FoundryResourceInventory | where IsComplete == true | top 1 by CollectedAt desc
```

```kusto
FoundryPricingRefreshHistory | where Status == "Published" | top 1 by PublishedAt desc
```

```kusto
FoundryCollectionRaw | top 10 by CollectedAt desc
```

```kusto
FoundryUsageMinuteCostV1(ago(24h), now()) | take 20
```

資源、訂閱與價格筆數以客戶實際環境為準，不要求與其他客戶相同。Pipeline Succeeded 不等於所有資源或分鐘資料點都已完整寫入；使用附帶驗證查詢核對。無實際模型請求時 Token 可能沒有紀錄。

### Step 7｜匯入 Dashboard

1. 選擇 `templates/Dashboard-EN.json`（英文，預設）、`templates/Dashboard.zh-CN.json`（簡體中文）或 `templates/Dashboard.zh-TW.json`（繁體中文）。Dashboard 名稱使用該 JSON 的 `title` 值。
2. Workspace →「+ 新建项」→ Real-Time Dashboard（实时仪表板），建立所選語言的 Dashboard。
3. 將所選 JSON 複製至私有目錄（例如 `local/Dashboard-EN.json`），將 `dataSources[0].clusterUri` 的 `{{QUERY_URI}}` 替換成 Step 2 複製的 Query URI，並將 `dataSources[0].database` 的 `{{DATABASE_NAME}}` 替換為 `FoundryMonitoring`。不要修改 Repo 中的模板。匯入此私有副本；不可只新增一個未被磁貼引用的來源。
4. Dashboard → 編輯模式 → Manage → Replace with file（替换为文件）→ 選擇已替換的私有 JSON → 確認數據源指向目標 KQL Database → Home → Save / Refresh。
5. 核對四頁、29 個磁貼及 7 個參數。先保留手動刷新，不啟用 Live refresh。

| 頁面 | 驗收內容 |
|---|---|
| 用量與費用 | Tenant / Subscription / Model 篩選、Token、已知估算 USD |
| 週・日・小時比較 | UTC+8 比較；歷史不足時百分比可為空 |
| 價格匹配狀態 | 候選 Meter、未估價用量、費用來源 |
| Azure 模型價格表 | 已發布官方價格、原始計價單位、SKU / Region |

新環境無來源客戶的歷史資料或 Approved Meter Mapping。Native Cost 可用時優先顯示，只有已核准且符合條件的 Meter 才能備援估算；未知成本不是零元。候選價格不能直接視為核准價格。費用為預估，不是合約帳單。

### Step 8｜啟用正式排程

確認三條 Pipeline 手動運行成功、資料與 Dashboard 可查詢、Fabric Capacity 實測可負擔後，在 Pipeline →「主页」→ Schedule（计划）→ Add schedule（添加计划）建立固定排程。

| Pipeline | 頻率 / 時間（UTC+8） |
|---|---|
| Foundry-Resource-Discovery | 每天 03:00 |
| Foundry-Pricing-Refresh | 每天 04:00 |
| Foundry-Metrics-Collector | 每 10 分鐘，全天 |
| Foundry-KQL-Writer | 不單獨排程 |

設定開始日期、結束日期（例如 2027-12-31，日後需續期）、時區及失敗通知。檢查排程沒有重複。V1.0 為 **10 分鐘輪詢、1 分鐘資料粒度**，不是每分鐘真正輪詢；F4 須實測 Capacity Metrics，不要自行縮短為 1 分鐘。

## 3. 交付驗收清單

- [ ] 客戶自己的 Tenant / Workspace / OAuth / Lighthouse 權限正確。
- [ ] 1 Eventhouse、1 KQL Database、4 Pipelines；無重複 Writer。
- [ ] 6 正式 Table、15 Functions、90 天原始用量保留、7 天 Hot Cache、730 天價格歷史。
- [ ] Discovery / Pricing / Metrics 各一次成功；核對實際資料而非僅看執行狀態。
- [ ] Dashboard 四頁及篩選器可用；缺失價格標記正常。
- [ ] Capacity、排程、運行歷史及通知確認；交付客戶自己的管理人員。

## 4. 常見問題

| 現象 | 檢查方式 |
|---|---|
| 401 / 403 | OAuth 登入帳號、Token audience、Reader / Lighthouse、Fabric Workspace 權限 |
| Discovery 找不到資源 | 在主 Tenant 以監控帳號重新驗證訂閱；檢查 ARG Output |
| KQL 429 | 確認 Writer Concurrency=1、等待完成；價格及 Metrics 使用批次寫入 |
| Pricing 有數據但 Dashboard 無價格 | 檢查最新 Published 批次及 KQL Database 連線 |
| Metrics 成功但沒寫入 | 核對 Inventory 與 Raw 批次、GetAllMetricsResults Output；不要把成功狀態視為完整性證明 |
| Dashboard Network error | 重新確認真實 Query URI、資料庫與存取權限；所有 Query / Parameter 引用同一資料源 |
| 比較頁空白 | 檢查時間範圍及歷史採集是否足夠，不以 0 代替缺失資料 |

**停止原則：** 任一步失敗，先修正並核對再繼續；不要刪除既有 Eventhouse、Table、歷史資料或重新執行尚未結束的 Pipeline。

## 5. 相關檔案與參考

- `assets/Manual-Deployment-Flow.svg`：首頁流程圖，可獨立開啟，不需 Mermaid 渲染器。
- `assets/Manual-Deployment-Flow.mmd`：可編輯的 Mermaid 流程圖原始檔。

- `Pipeline-Manual-Settings.md`：四條 Pipeline 完整 Activity 設定、KQL 與動態表達式（手動建立時使用）。
- `db/InitializeDatabase.kql`：批次初始化；`db/DatabaseSchema.kql`：逐條建立；`db/ValidateData.kql`：唯讀驗收。
- `templates/Dashboard-EN.json`、`templates/Dashboard.zh-CN.json`、`templates/Dashboard.zh-TW.json`：英文、簡體中文及繁體中文的 4 頁 29 磁貼版面；四個 Pipeline JSON 僅供欄位對照。
- `foundry-lighthouse-setup-v4.2.sh`：跨 Tenant 授權選用腳本；Fabric 部署本身不需要腳本。

官方操作文件：[Eventhouse](https://learn.microsoft.com/zh-cn/fabric/real-time-intelligence/create-eventhouse) · [Pipeline Template](https://learn.microsoft.com/en-us/fabric/data-factory/templates) · [Database Script](https://learn.microsoft.com/en-us/kusto/management/execute-database-script?view=microsoft-fabric) · [Dashboard](https://learn.microsoft.com/zh-cn/fabric/real-time-intelligence/dashboard-real-time-create) · [Pipeline Schedule](https://learn.microsoft.com/zh-cn/fabric/data-factory/pipeline-runs)。

**部署順序：權限 → 資料庫 → 連線 → Pipeline → 首次採集 → Dashboard → 排程。**
