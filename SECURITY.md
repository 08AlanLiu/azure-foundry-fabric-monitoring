# Security requirements | 安全要求

## 發布與部署邊界

本 Repo 只包含通用模板與程式碼；不包含原客戶資料或 OAuth 憑證。這是靜態審查過的部署候選版，不是完整滲透測試或 Microsoft 安全認證。詳細結果見 [Security Review](docs/Security-Review.md)。

- 客戶需使用自己的 Tenant、專用 Fabric Workspace、監控帳號及 Connection。監控帳號只取得所需 Azure 訂閱的 Reader；不得使用共用管理員或上一客戶的憑證。
- Lighthouse 的 Reader 委派為持續性訂閱控制面讀取授權，會暴露訂閱範圍內的資源中繼資料。先由各訂閱擁有者批准，僅選已批准的訂閱；離場或授權不再需要時由客戶在 Azure Lighthouse / Service providers 移除指定委派。勿無條件選 ALL。
- 部署者需要 Fabric 建立資源及資料庫 Schema 的權限；部署完成後依客戶需求收斂存取。不要將 Workspace Contributor / Member 或 KQL 管理權限廣泛授予報表使用者。Dashboard 參數不是 Tenant 資料隔離或 RLS；同一 Workspace 的授權使用者可能讀到多租戶資料。不同客戶應分開環境。
- `Foundry-KQL-Writer` 接受 KQLCommand 參數，具備執行任意授權 KQL 命令的能力；不是通用對外 API。限制 Pipeline 編輯、執行及 KQL Connection 使用權限，僅授權信任的部署和監控人員。此 V1.0 未加入命令級白名單或重構 Writer。
- Metrics Collector 會從 Fabric run activity API 讀取 Activity Output，再批次寫入 Eventhouse。保留這些 Output 是既有架構的必要條件；不要隨意開啟 secureOutput 導致採集失敗。執行歷史可能包含資源、部署、訂閱、價格與其他客戶中繼資料，限制 Monitor 及 Workspace 權限，不對外分享執行輸出。
- KQL、Dashboard、Pipeline 匯入前核對目標 URI、資料庫及 Workspace。腳本 `--apply` 會建立資源／啟動工作／排程，只有授權人員可執行。排程在驗收前不啟用；運行可能產生 Fabric 及 API 費用。

## 私有配置與 Git

真實的 `config.json`、`state/`、`rendered/`、`local/`、`lighthouse-v*.json/csv`、執行記錄與原始匯出不得 commit。`.gitignore` 不是安全邊界，不能保護已經被 Git 追蹤的檔案，也不能阻止強制加入。

初始化 Git 後可啟用隨附的本地 pre-commit hook：

```bash
git config core.hooksPath .githooks
python3 scripts/security-scan.py --staged
```

GitHub Repository → Settings → Advanced Security（或 Security and analysis），依方案可用性啟用 Secret scanning / Push protection、Dependency graph 及 Dependabot alerts。此 Repo 無額外 Python pip 依賴，仍須使用受支援的 Azure CLI / Python 版本。若使用第三方 CI 工具，固定可信版本／commit SHA，且不要在 PR 中注入 Azure OAuth 或其他部署憑證。

官方參考：[GitHub security settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-security-and-analysis-settings-for-your-repository) · [Fabric workspace roles](https://learn.microsoft.com/en-us/fabric/fundamentals/roles-workspaces)。

## 發現外洩時

停止公開／分發並限制存取；由憑證擁有者撤銷或輪換受影響憑證，檢查 Azure/Fabric audit logs，再由 Repo 管理員清除 Git 歷史與 release/附件中的敏感檔案。僅刪除最新 commit 並不能消除先前外洩。請透過組織內部安全通報渠道私下通報，不要在公開 Issue 貼上客戶 ID、Token 或執行輸出。
