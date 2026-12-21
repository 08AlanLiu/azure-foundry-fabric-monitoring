---
title: Azure Foundry Monitoring V1.0 Partner Automatic Deployment Guide
description: Automatic deployment guide for Azure Foundry monitoring in a customer-owned Fabric environment.
---

## Azure Foundry Monitoring | Partner 部署指南 V1.0

```mermaid
flowchart TD
    A[準備客戶 Tenant 與 Fabric Workspace] --> B[Azure Reader 權限 / 跨 Tenant Lighthouse]
    B --> C[建立 3 個 Web v2 Connections]
    C --> D[Cloud Shell：設定與預檢]
    D --> E[自動部署 Eventhouse、Pipeline、Dashboard]
    E --> F[驗證連線與初始化資料]
    F --> G{資料、報表及容量驗收通過？}
    G -->|是| H[啟用排程與交付]
    G -->|否| I[排查錯誤，暫不啟用排程]
    I --> F
```

**方案目的：** 在客戶自己的 Fabric 環境，集中監控多 Tenant、多 Subscription 的 Azure Foundry Token 用量及預估費用。使用 Azure Cloud Shell Bash 部署，無須本地工具、Notebook 或額外運行時 Compute；不使用 Cost Management。

> 版本狀態：V1.0 部署候選版，已通過本地靜態檢查，尚未完成新客戶環境的端到端部署實測。首次部署須由工程支援人員協助核對 KQL 綁定並驗收，通過後才啟用排程。

所有命令在 Repository 根目錄執行。先閱讀 [安全要求](../../SECURITY.md)。

## 1. 部署前準備

- 客戶自己的主 Tenant、監控帳號、目標 Fabric Workspace 及可用 Capacity（F4 為初始評估基準）。
- 部署帳號具備 Workspace Contributor 或以上必要權限，以及 KQL Database 管理權限；監控帳號具備必要的 Pipeline、資料庫讀寫權限及目標 Azure 訂閱 Reader。
- 目標 Workspace 不可有未由本部署包建立的同名項目。建議使用客戶專用 Workspace，不能指向其他客戶或既有生產環境。
- 在客戶 Tenant 開啟 Azure Cloud Shell（Bash），使用可持久保存檔案的目錄。

## 2. 部署步驟

### Step 1｜上傳部署包

將 ZIP 上傳至 Cloud Shell，執行：

```bash
unzip azure-foundry-fabric-monitoring.zip
cd azure-foundry-fabric-monitoring
python3 deploy.py offline-check
```

確認顯示 `Offline checks OK`。此步不會建立雲端資源。ZIP 解壓路徑若為 GitHub 自動生成的版本目錄，請進入實際 Repo 根目錄。

### Step 2｜Azure 權限與跨 Tenant 授權

單一 Tenant：確認監控帳號已具備目標訂閱 Reader。跨 Tenant：在客戶主 Tenant 執行：

```bash
bash foundry-lighthouse-setup-v4.2.sh
```

確認監控帳號並輸入 `YES`，取得各外部 Tenant 的授權命令。由各外部 Tenant 的授權管理員登入自己的 Azure Portal / Cloud Shell，將同一 V4.2 腳本上傳至 Home 目錄，執行所生成的命令並確認授權範圍。完成後回主 Tenant，以監控帳號執行腳本輸出的 `--verify-only` 命令，核對應納管的訂閱。不要複用其他客戶的 Tenant 或 Object ID。

### Step 3｜建立 Fabric Connections

在 Fabric「管理连接和网关」或 Web Activity 建立以下 Web v2 Connections。ARM 及 Fabric API 使用客戶監控帳號登入。

| 名稱 | URL | 驗證 / Token audience |
|---|---|---|
| `Azure-ARM-OAuth` | `https://management.azure.com/` | Organizational account；`https://management.azure.com/` |
| `Fabric-API-OAuth` | `https://api.fabric.microsoft.com/` | Organizational account；`https://api.fabric.microsoft.com` |
| `Azure-Pricing-Web` | `https://prices.azure.com/api/retail/prices` | Anonymous；Public |

KQL Activity 會綁定新建資料庫；如 Fabric 要求重新授權，依 UI 完成，不需要複用來源 Connection。

### Step 4｜設定並預檢

回到客戶主 Tenant 的 Cloud Shell：

```bash
umask 077
cp config.example.json config.json
nano config.json
```

填寫 `tenant_id`、`workspace_id`、`confirm_workspace_id`（後兩者必須是相同的客戶目標 GUID）；`connections.arm`、`connections.fabric`、`connections.pricing` 填實際唯一連線名稱或 ID。Eventhouse / Database 建議保留 `FoundryMonitoring`。KQL 綁定預設值需由工程人員於首次部署前核對。`protected_workspace_ids` 可在私有 config 中列出不可部署的 Workspace。若實際 KQL Activity 需要非目標 Database item ID，請停止自動部署並採用手動版確認，不能以其他環境 ID 強行通過。

```bash
az account show --query '{tenant:tenantId,subscription:id}' -o json
python3 deploy.py list-connections config.json
python3 deploy.py plan config.json
```

確認 Tenant、Workspace、Capacity、連線與同名項目檢查正常。預檢不代表已取得所有建立資源的權限。若報錯先排除，不進入下一步。

### Step 5｜正式部署

```bash
bash deploy.sh config.json --apply
bash validate.sh config.json
```

此步建立 Eventhouse、KQL Database、Tables、Functions、四條 Pipeline 及 Dashboard；不會自動啟用排程。初次驗證時空表是正常的。

預設 Dashboard 範本為英文 `templates/Dashboard-EN.json`。如需其他語言，請在首次部署前將 `deploy.py` 頂端的 `DASHBOARD_TEMPLATE` 改為 `Dashboard.zh-CN.json` 或 `Dashboard.zh-TW.json`。語言切換會使用對應的 Dashboard 名稱；部署後再更換可能會新增另一個 Dashboard。

在 Fabric UI 核對四條 Pipeline 的連線、Discovery 呼叫的 Writer、Dashboard 資料源及 Query URI。確認 Refresh settings 未啟用 Live refresh。

### Step 6｜初始化及驗收

```bash
bash initialize.sh config.json --apply
bash validate.sh config.json
```

初始化依序執行 Resource Discovery → Pricing Refresh → Metrics Collector。確認下列事項：

- 最新已發布 Inventory 涵蓋客戶預期訂閱及資源；價格表有 Published 批次。
- Metrics 最新批次資源數與 Inventory 一致；Dashboard 的篩選器及四頁查詢正常。
- 已知預估費用、未估價用量與價格覆蓋率正確顯示；沒有歷史資料時，同比／環比可能為空。
- Fabric Capacity Metrics 實測容量可負擔採集、價格更新與報表查詢。

### Step 7｜啟用排程

驗收通過後執行：

```bash
bash schedule.sh config.json --apply
```

| Pipeline | 頻率（UTC+8） |
|---|---|
| Foundry-Resource-Discovery | 每日 03:00 |
| Foundry-Pricing-Refresh | 每日 04:00 |
| Foundry-Metrics-Collector | 每 10 分鐘 |
| Foundry-KQL-Writer | 由 Discovery 呼叫，不單獨排程 |

在 UI 確認排程已啟用、失敗通知及結束日期（預設 2027-12-31）。V1.0 是每 10 分鐘輪詢、PT1M 分鐘資料粒度，並非每分鐘輪詢。請勿自行改成 1 分鐘。

## 3. 交付驗收

| 項目 | 交付內容 |
|---|---|
| Fabric | 1 Eventhouse、1 KQL Database、4 Pipelines |
| 資料庫 | 6 張正式 Table、15 個 Function |
| 報表 | 4 頁、29 個磁貼、7 個參數 |
| 資料保留 | 原始用量 90 天、Inventory 7 天、價格歷史 730 天、Hot Cache 7 天 |

**注意：** 新環境沒有來源客戶的歷史用量或 Approved Meter Mapping。首次價格採集完成前價格為空；尚未核准的價格不得視為零元或完整帳單。若部署中斷，保留 `state/`、`rendered/` 和 `config.json`，聯絡工程支援核對後再續跑，不要刪除原有資源或狀態檔。
