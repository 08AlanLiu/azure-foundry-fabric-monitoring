# V1.0 GitHub 發布前安全審查

**範圍**：原 Partner 自動部署 ZIP、手動部署完整版 ZIP，以及合併後的 Repository。另與原始 Pipeline 匯出、Schema、Dashboard 及部分來源執行記錄比對識別碼。本報告不包含來源識別資訊、測試帳號或原始執行輸出。

**結論**：通過本次本地靜態發布檢查，適合先上傳至受控 Private Repository，尚未完成實際 Azure / Fabric 安全測試、組織發布審批或第三方程式碼掃描。不得理解為不存在任何安全風險。

## 已處理的問題

| 項目 | 審查發現 | 此版處理 |
|---|---|---|
| 原客戶識別資訊 | 來源匯出含 Workspace / Connection / Item ID 及其他識別碼 | 只納入已參數化模板；比對 858 個來源 UUID 候選，未保留非公開來源 UUID；72 個 Dashboard 內部 UUID 重新生成並檢查引用 |
| 原 Workspace 雜湊指紋 | 原自動包含來源 Workspace hash，非部署必需的來源資訊 | 不再分發該檔；改為私有 config 的目標 Workspace 雙欄確認與可選 protected list，保留不覆蓋既有項目的檢查 |
| 憑證與客戶原始資料 | 配置檔、匯出檔、日誌有潛在外洩風險 | 不包含來源 ZIP、CSV、JSONL、原始 Schema、歷史用量、OAuth Token、來源審查檔、客戶報表；加入 .gitignore 與嚴格發布 allowlist |
| 連線目標 | 舊自動部署的 Connection 路徑用子字串判斷 | 改成精確 HTTPS host/path、禁止 userinfo、query、fragment 及非標準 port；檢查 credential type |
| 誤部署／跨環境綁定 | 自動部署可接受明確的非目標 KQL object ID | 只允許目標 KQL Database ID；Tenant/Workspace 檢查、同名項目保護、明確 --apply 保留；若實際 API 結構不同則停止，走手動核對路徑 |
| 狀態檔、併發與日誌 | 私有部署輸出可能被提交；同一 Workspace 可能有併發部署 | 預設 umask 077、原子私有寫入、同一 checkout 的 Workspace 檔案鎖；連線列表減少輸出 credential details，錯誤內容做基本遮罩 |
| Git 防護 | 原包無發布前 Gate | 加入本地安全掃描器、選用 pre-commit hook；只允許已審查的初始檔案，新增檔案應審查並更新 allowlist |
| 圖片 | 原流程圖可能帶隱藏 metadata | 原 PNG 已重新編碼並檢查 metadata；GitHub 版改用靜態 SVG，限制元素及屬性，不允許外部資源或主動內容 |

## 實際檢查

- 自訂離線掃描：常見私鑰、JWT、GitHub / OpenAI 類型金鑰、AWS access key、SAS signature、Storage key、明文 credential assignment、Email / UPN、ARM subscription path、客戶 Kusto URI、未核准 UUID 及未審查檔案。掃描不輸出疑似秘密的內容。
- Dashboard UUID 僅允許其內部 ID 與引用；公共 Azure Reader role ID、離線測試假 ID 允許保留。原始與合併版 UUID 比對另外執行，並非依賴這個允許規則。
- 4 條 Pipeline、35 條 Schema 指令、4 個頁面、29 個磁貼與參數引用通過離線結構檢查；Python、內嵌 Lighthouse Python、Shell 語法檢查通過。沒有進行雲端 API 呼叫。
- Git 暫存區檢查實測：27 個發布檔案零命中；客戶配置、state、rendered、報告及 CSV 被忽略；強制加入 config.json 被阻擋，測試用假 GitHub Token 也被阻擋。測試使用獨立暫存目錄，未包含測試資料於交付包。
- 此掃描為規則式靜態檢查，不能識別所有自訂密碼、混淆或新型憑證。環境未提供 Gitleaks / TruffleHog / ShellCheck；未以這些工具或 GitHub Advanced Security 實掃。無 Git 歷史包含於 ZIP；若要合併到既有 Repo，既有歷史仍須獨立掃描。

## 尚存風險與上線條件

| 風險 | 上線要求 |
|---|---|
| Writer 接受任意 KQLCommand | 高權限操作面：僅信任的 Pipeline 執行者與連線使用者可存取；若需要向低信任使用者開放，先重構成限定結構化輸入及操作的 Writer |
| Metrics Activity Output 可被查看 | 此架構依賴 Fabric activity output，因此沒有全面開啟 secureOutput；禁止將工作區監控輸出對外分享，限制 Workspace / Monitor / Connection 權限 |
| Lighthouse 訂閱級 Reader 委派 | 客戶明確批准訂閱範圍、監控帳號、管理 Tenant；只用必要訂閱，定期複核及撤銷不再需要的委派 |
| Dashboard 篩選不是安全隔離 | 不同客戶應使用隔離 Tenant/Workspace；對同一 Workspace 內不應互相看到資料的租戶需額外設計授權和資料隔離 |
| 部署 API、KQL 及排程未端到端實測 | 在客戶授權環境驗收，失敗先停止，不能直接把候選版當正式可用版本 |
| 執行成本與資料完整性 | 10 分鐘輪詢，PT1M 粒度；缺少額外 Metrics completeness Activity（按既有方案保留），使用部署後驗收查詢；未完成 F4 真正每分鐘輪詢 |
| 費用估算 | 缺失 Approved Mapping、特殊模型計價及歷史價格覆蓋仍需驗證，未知費用不當成零 |
| 程式碼及品牌發布授權 | 先由組織核准公開範圍、第三方權利及 license；本包未擅自授予開源許可 |

## 發布建議

先建立 Private Repo；啟用可用的 GitHub secret scanning / push protection；如已有歷史或附件，先獨立掃描。完成組織審查及端到端驗收，再決定是否 Public。詳見 [安全要求](../SECURITY.md)。
