# Azure Foundry Fabric Monitoring · V1.0

```mermaid
flowchart TD
    A[客戶 Tenant / Fabric Workspace] --> B[Reader / Azure Lighthouse 授權]
    B --> C{選擇部署方式}
    C -->|Portal 手動| D[建立 Eventhouse、KQL、Connections、Pipelines]
    C -->|Cloud Shell 自動| E[Connections、config、plan、deploy]
    D --> F[首次採集 Discovery → Pricing → Metrics]
    E --> F
    F --> G[Dashboard / 欄位 / 容量驗收]
    G -->|通過| H[啟用排程]
    G -->|未通過| I[修正連線或配置]
    I --> G
```

在客戶自有 Microsoft Fabric 環境集中監控 Azure AI Foundry 多租戶、多訂閱 Token 用量與預估費用。無需額外運行時 Azure Compute、Notebook 或 Cost Management。V1.0 為部署候選版，尚未完成新客戶端到端驗證。

## 選擇部署方式

| 方式 | 使用情境 | 操作手冊 |
|---|---|---|
| 手動部署 | 透過 Azure / Fabric Portal 逐步建立並確認 | [手動部署手冊](docs/manual/README.md) · [Pipeline 詳細配置](docs/manual/Pipeline-Manual-Settings.md) |
| 自動部署 | 使用 Azure Cloud Shell Bash 一次配置 | [自動部署手冊](docs/automatic/README.md) |

兩種方式共用同一套 KQL Schema、Pipeline 與 Dashboard 定義；**選一種部署即可，不要兩套同時建立。** 先確認 [安全要求](SECURITY.md)。

## 技術架構

```mermaid
flowchart LR
    A[Azure ARM / Resource Graph] --> D[Resource Discovery]
    D --> W[KQL Writer]
    W --> I[Resource Inventory]
    I --> M[Metrics Collector]
    B[Azure Monitor Metrics] --> M
    C[Azure Retail Prices API] --> P[Pricing Refresh]
    M --> K[Eventhouse / KQL Database]
    P --> K
    I --> K
    K --> Q[Normalization / Pricing / Cost Functions]
    Q --> R[Real-Time Dashboard]
```

| 功能 | V1.0 |
|---|---|
| 用量採集 | 每 10 分鐘輪詢，PT1M 資料粒度，15 分鐘查詢窗口 |
| 資源 / 價格更新 | 每日 03:00 / 04:00（UTC+8） |
| 用量 / 價格保留 | 原始用量 90 天；價格 730 天；Hot Cache 7 天 |
| 元件 | 4 Pipeline、6 Table、15 Function、4 頁 29 磁貼 |
| 成本 | Native Estimated Cost + 已核准 Meter 零售價估算；缺失價格不當成零 |

## Repository 結構

```text
azure-foundry-fabric-monitoring/
├── README.md
├── SECURITY.md
├── .gitignore
├── .githooks/pre-commit
├── docs/
│   ├── manual/README.md
│   ├── manual/Pipeline-Manual-Settings.md
│   ├── automatic/README.md
│   └── Security-Review.md
├── assets/                      # 手動部署流程圖 SVG / Mermaid
├── db/                          # Schema、初始化、驗收
├── templates/                   # 四條 Pipeline 與共用 Dashboard
├── config.example.json          # 僅示例，真實配置不提交
├── deploy.py / deploy.sh
├── initialize.sh / validate.sh / schedule.sh
├── foundry-lighthouse-setup-v4.2.sh
└── scripts/security-scan.py
```

## 部署前離線檢查

在 Repository 根目錄執行，不會呼叫 Azure 或 Fabric API：

```bash
python3 deploy.py offline-check
python3 scripts/security-scan.py
```

若透過 ZIP 下載，先解壓，再進入根目錄。部署所需的實際 OAuth 由客戶自己的監控帳號授權，所有配置、生成的 definitions 和日誌保留於客戶環境。

## 安全及分享

只提交本 Repository 的範本和文件，勿提交原客戶匯出的 ZIP、Schema CSV、報表資料、Lighthouse reports、實際 Connection 或 Tenant ID。建議先以 Private Repository 管理，待完成組織資訊安全及程式碼發布授權後再公開。未附授權條款，公開使用及再分發權限需由權利人確認。本專案不代表 Microsoft 官方產品或官方支援承諾。

實際部署驗收、價格匹配覆蓋率及每分鐘全資源輪詢仍需驗證。不要將 10 分鐘採集描述為每分鐘輪詢，亦不要直接縮短到 1 分鐘而未評估 F4 容量。
