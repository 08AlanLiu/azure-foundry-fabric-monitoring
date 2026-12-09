# Pipeline 手動設定附錄 | V1.0
此文件供無原生 ZIP 時，在 Fabric Portal 逐個建立 Activity。依 README 先建好 KQL Database 與 Web v2 Connections。所有 Activity 名稱、大小寫、Success / Failure 依賴須維持一致。動態表達式使用「添加动态内容」，普通 KQL Query 或靜態 JSON 使用相應欄位直接貼上。所有 {{...}} 只代表目標環境引用，請透過 UI 選擇本客戶資源，不要貼入占位符。
Pipeline 全部 Concurrency=1；ForEach Batch Count=10。下列設定依實際部署候選定義產生，尚未於新環境逐項實測。

## 1. Foundry-KQL-Writer
Concurrency = 1。

**管道参数**

```json
{
  "KQLCommand": {
    "type": "string"
  }
}
```

### ExecuteKQL — KustoQueryLanguage
位置：主畫布。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.00:10:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:20:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@pipeline().parameters.KQLCommand
```

## 2. Foundry-Resource-Discovery
Concurrency = 1。

### GetAllSubscriptionsARG — WebActivity
位置：主畫布。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.00:10:00；retry=2；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Azure-ARM-OAuth；Method=POST

**Headers**

```json
{
  "Content-Type": "application/json"
}
```

**相对 URL**

```text
/providers/Microsoft.ResourceGraph/resources?api-version=2024-04-01
```

**Body**

```json
{
  "query": "ResourceContainers | where type =~ 'microsoft.resources/subscriptions' | where properties.state =~ 'Enabled' | project tenantId, subscriptionId, displayName=name, state=tostring(properties.state), id | order by tenantId asc, subscriptionId asc",
  "options": {
    "$top": 1000,
    "resultFormat": "objectArray"
  }
}
```

### GetFoundryResources — WebActivity
位置：主畫布。
前置連線：GetAllSubscriptionsARG → Succeeded
常规：timeout=0.00:10:00；retry=2；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Azure-ARM-OAuth；Method=POST

**Headers**

```json
{
  "Content-Type": "application/json"
}
```

**相对 URL**

```text
/providers/Microsoft.ResourceGraph/resources?api-version=2024-04-01
```

**Body**

```json
{
  "query": "Resources | where type =~ 'microsoft.cognitiveservices/accounts' | where kind in~ ('OpenAI', 'AIServices') | project tenantId, subscriptionId, resourceGroup, name, location, kind, type, id | order by tenantId asc, subscriptionId asc, id asc",
  "options": {
    "$top": 1000,
    "resultFormat": "objectArray"
  }
}
```

### ForEachResource — ForEach
位置：主畫布。
前置連線：GetFoundryResources → Succeeded
常规：依預設；不適用的欄位略過。
Batch Count=10；Sequential 不勾選。

**Items（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@activity('GetFoundryResources').output.data
```

#### GetModelDeployments — WebActivity
位置：ForEachResource 內部。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.00:10:00；retry=2；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Azure-ARM-OAuth；Method=GET

**相对 URL（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(     item().id,     '/deployments?api-version=2025-06-01' )
```

#### InvokeInventoryWriter — ExecutePipeline
位置：ForEachResource 內部。
前置連線：GetModelDeployments → Succeeded
常规：secureInput=False
選 Invoke Pipeline (Legacy)，目標為同一 Workspace 的 `Foundry-KQL-Writer`；等待完成=True

**參數 KQLCommand（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryResourceInventory <| print ',
    'CollectedAt=now(),',
    'RunId=base64_decode_tostring("',
    base64(pipeline().RunId),
    '"),',
    'Resource=parse_json(base64_decode_tostring("',
    base64(string(item())),
    '")),',
    'Deployments=parse_json(base64_decode_tostring("',
    base64(string(activity('GetModelDeployments').output.value)),
    '")),',
    'IsComplete=false'
)
```

### PublishInventory — KustoQueryLanguage
位置：主畫布。
前置連線：ForEachResource → Succeeded
常规：timeout=0.00:10:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:20:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryResourceInventory <| print ',
    'CollectedAt=now(),',
    'RunId=base64_decode_tostring("',
    base64(pipeline().RunId),
    '"),',
    'Resource=dynamic(null),',
    'Deployments=dynamic([]),',
    'IsComplete=true'
)
```

## 3. Foundry-Metrics-Collector
Concurrency = 1。

### LookupResourceInventory — Lookup
位置：主畫布。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.12:00:00；retry=0；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 KQL Database；使用查询=Query；仅第一行=取消勾選；Query timeout=01:00:00；若有 No truncation 則開啟。

**Query（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```kusto
let LatestRun = toscalar(
    FoundryResourceInventory
    | where IsComplete == true
    | top 1 by CollectedAt desc
    | project RunId
);
FoundryResourceInventory
| where RunId == LatestRun
| where IsComplete == false
| extend ResourceId = tolower(tostring(Resource.id))
| where isnotempty(ResourceId)
| summarize arg_max(CollectedAt, *) by ResourceId
| project
    ResourceId,
    TenantId = tostring(Resource.tenantId),
    SubscriptionId = tostring(Resource.subscriptionId),
    ResourceName = tostring(Resource.name),
    Region = tostring(Resource.location),
    Kind = tostring(Resource.kind),
    DeploymentCount = array_length(Deployments),
    ResourceJson = tostring(Resource)
| order by TenantId asc, ResourceId asc
```

### ForEach1 — ForEach
位置：主畫布。
前置連線：LookupResourceInventory → Succeeded
常规：依預設；不適用的欄位略過。
Batch Count=10；Sequential 不勾選。

**Items（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@activity('LookupResourceInventory').output.value
```

#### GetCombinedMetrics — WebActivity
位置：ForEach1 內部。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.12:0:00；retry=2；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Azure-ARM-OAuth；Method=GET

**相对 URL（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(     item().ResourceId,     '/providers/Microsoft.Insights/metrics',     '?api-version=2023-10-01',     '&metricnamespace=Microsoft.CognitiveServices/accounts',     '&metricnames=ProcessedPromptTokens,GeneratedTokens,TokenTransaction,InputTokens,OutputTokens,TotalTokens,FoundryModelEstimatedCost',     '&interval=PT1M',     '&aggregation=Total',     '&top=1000',     '&ValidateDimensions=true',     '&timespan=',     formatDateTime(         addMinutes(pipeline().TriggerTime,-17),         'yyyy-MM-ddTHH:mm:00Z'     ),     '/',     formatDateTime(         addMinutes(pipeline().TriggerTime,-2),         'yyyy-MM-ddTHH:mm:00Z'     ),     '&$filter=',     encodeUriComponent(         'ModelDeploymentName eq ''*'''     ) )
```

### GetAllMetricsResults — WebActivity
位置：主畫布。
前置連線：ForEach1 → Succeeded
常规：timeout=0.12:00:00；retry=0；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Fabric-API-OAuth；Method=POST

**Headers**

```json
{
  "Content-Type": "application/json"
}
```

**相对 URL（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '/v1/workspaces/',
    pipeline().DataFactory,
    '/datapipelines/pipelineruns/',
    pipeline().RunId,
    '/queryactivityruns'
)
```

**Body（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '{"filters":[],',
    '"orderBy":[{"orderBy":"ActivityRunStart","order":"DESC"}],',
    '"lastUpdatedAfter":"',
    formatDateTime(
        addMinutes(pipeline().TriggerTime,-5),
        'yyyy-MM-ddTHH:mm:ssZ'
    ),
    '",',
    '"lastUpdatedBefore":"',
    formatDateTime(
        addMinutes(utcNow(),1),
        'yyyy-MM-ddTHH:mm:ssZ'
    ),
    '"}'
)
```

### SaveMetricsBatch — KustoQueryLanguage
位置：主畫布。
前置連線：GetAllMetricsResults → Succeeded
常规：timeout=0.00:10:00；retry=1；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:20:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryCollectionRaw <| ',
    'FoundryPrepareMetricsBatch(',
    'base64_decode_tostring("',
    base64(string(activity('GetAllMetricsResults').output)),
    '"),',
    'base64_decode_tostring("',
    base64(string(activity('LookupResourceInventory').output.value)),
    '"),',
    '"',
    pipeline().RunId,
    '")'
)
```

## 4. Foundry-Pricing-Refresh
Concurrency = 1。

**管道变量（String 預設留空；Boolean 預設 false）**

```json
{
  "NextPageURL": {
    "type": "String"
  },
  "PricingFailed": {
    "type": "Boolean",
    "defaultValue": false
  }
}
```

### InitializePricingURL — SetVariable
位置：主畫布。
前置連線：本層第一個 Activity，無前置。
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=NextPageURL

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '?api-version=2023-01-01-preview',
    '&currencyCode=''USD''',
    '&$filter=',
    encodeUriComponent(
        'serviceName eq ''Foundry Models'''
    )
)
```

### UntilAllPrices — Until
位置：主畫布。
前置連線：InitializePricingURL → Succeeded
常规：依預設；不適用的欄位略過。
Timeout=0.01:00:00

**Expression（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@or(
    empty(variables('NextPageURL')),
    variables('PricingFailed')
)
```

#### GetRetailPricePage — WebActivity
位置：UntilAllPrices 內部。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.12:00:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：Azure-Pricing-Web；Method=GET

**相对 URL（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@variables('NextPageURL')
```

#### SaveRetailPriceFirst500 — KustoQueryLanguage
位置：UntilAllPrices 內部。
前置連線：GetRetailPricePage → Succeeded
常规：timeout=0.00:10:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:05:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryRetailPricingRaw <| ',
    'FoundryPrepareRetailPrices(',
    'base64_decode_tostring("',
    base64(
        string(
            take(
                activity('GetRetailPricePage').output.Items,
                500
            )
        )
    ),
    '"),"',
    pipeline().RunId,
    '")'
)
```

#### HasRemainingPrices — IfCondition
位置：UntilAllPrices 內部。
前置連線：SaveRetailPriceFirst500 → Succeeded
常规：依預設；不適用的欄位略過。

**Expression（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@greater(
    length(activity('GetRetailPricePage').output.Items),
    500
)
```

##### SaveRemainingPrices — KustoQueryLanguage
位置：HasRemainingPrices / True。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.12:00:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:20:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryRetailPricingRaw <| ',
    'FoundryPrepareRetailPrices(',
    'base64_decode_tostring("',
    base64(
        string(
            skip(
                activity('GetRetailPricePage').output.Items,
                500
            )
        )
    ),
    '"),"',
    pipeline().RunId,
    '")'
)
```
False 分支留空。

#### SetNextPageURL — SetVariable
位置：UntilAllPrices 內部。
前置連線：HasRemainingPrices → Succeeded
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=NextPageURL

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@replace(
    replace(
        coalesce(
            activity('GetRetailPricePage').output.NextPageLink,
            ''
        ),
        'https://prices.azure.com:443/api/retail/prices',
        ''
    ),
    'https://prices.azure.com/api/retail/prices',
    ''
)
```

#### FailGetPage — SetVariable
位置：UntilAllPrices 內部。
前置連線：GetRetailPricePage → Failed
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=PricingFailed

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@bool('true')
```

#### FailSaveFirst500 — SetVariable
位置：UntilAllPrices 內部。
前置連線：SaveRetailPriceFirst500 → Failed
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=PricingFailed

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@bool('true')
```

#### FailRemainingPrices — SetVariable
位置：UntilAllPrices 內部。
前置連線：HasRemainingPrices → Failed
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=PricingFailed

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@bool('true')
```

#### FailSetNextPage — SetVariable
位置：UntilAllPrices 內部。
前置連線：SetNextPageURL → Failed
常规：secureInput=False；secureOutput=False
变量类型：管道变量；变量=PricingFailed

**值（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@bool('true')
```

### ValidatePricingBatch — Lookup
位置：主畫布。
前置連線：UntilAllPrices → Succeeded
常规：timeout=0.00:10:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 KQL Database；使用查询=Query；仅第一行=勾選；Query timeout=01:00:00；若有 No truncation 則開啟。

**Query（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```kusto
@concat(
    'FoundryRetailPricingRaw ',
    '| where RefreshRunId == "',
    pipeline().RunId,
    '" | summarize ',
    'PriceRecords=count(),',
    'Products=dcount(productName),',
    'Regions=dcount(armRegionName),',
    'InvalidRecords=countif(',
    'isempty(meterId) or ',
    'isnull(retailPrice) or ',
    'retailPrice < 0 or ',
    'currencyCode != "USD" or ',
    'serviceName != "Foundry Models")'
)
```

### CheckPricingSuccess — IfCondition
位置：主畫布。
前置連線：ValidatePricingBatch → Succeeded
常规：依預設；不適用的欄位略過。

**Expression（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@and(
    and(
        equals(variables('PricingFailed'),false),
        empty(variables('NextPageURL'))
    ),
    and(
        greater(
            int(activity('ValidatePricingBatch').output.firstRow.PriceRecords),
            0
        ),
        equals(
            int(activity('ValidatePricingBatch').output.firstRow.InvalidRecords),
            0
        )
    )
)
```

#### PublishPricing — KustoQueryLanguage
位置：CheckPricingSuccess / True。
前置連線：本層第一個 Activity，無前置。
常规：timeout=0.12:00:00；retry=3；retryIntervalInSeconds=30；secureInput=False；secureOutput=False
连接：目標 Workspace / Eventhouse / KQL Database `FoundryMonitoring`；命令超時：00:20:00

**命令（動態表達式；普通 KQL 查詢可直接貼入 Query）**

```text
@concat(
    '.append FoundryPricingRefreshHistory <| ',
    'FoundryRetailPricingRaw ',
    '| where RefreshRunId == "',
    pipeline().RunId,
    '" | summarize ',
    'PriceRecords=count(),',
    'Products=dcount(productName),',
    'Regions=dcount(armRegionName) ',
    '| project ',
    'RefreshRunId="',pipeline().RunId,'",',
    'PublishedAt=now(),',
    'PriceRecords,Products,Regions,',
    'Status="Published"'
)
```

#### FailPricingRefresh — Fail
位置：CheckPricingSuccess / False。
前置連線：本層第一個 Activity，無前置。
常规：依預設；不適用的欄位略過。
错误代码：`PRICING_REFRESH_FAILED`；错误消息：Pricing refresh incomplete or invalid. Previous published prices retained.
