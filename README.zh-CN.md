---
title: Azure Foundry Fabric 监控 V1.0
description: 在客户自己的 Microsoft Fabric 环境中监控多个 Tenant 和 Subscription 的 Azure AI Foundry Token 用量及预估费用。
---

[English](./README.md) | [简体中文](./README.zh-CN.md) | [繁體中文](./README.zh-TW.md)

## Azure Foundry Fabric 监控 · V1.0

```mermaid
flowchart TD
    A[客户 Tenant / Fabric Workspace] --> B[Reader / Azure Lighthouse 授权]
    B --> C{选择部署方式}
    C -->|Portal 手动部署| D[创建 Eventhouse、KQL、Connections 和 Pipelines]
    C -->|Cloud Shell 自动部署| E[配置 Connections、config、plan 并部署]
    D --> F[首次运行 Discovery → Pricing → Metrics]
    E --> F
    F --> G[验收 Dashboard、字段和容量]
    G -->|通过| H[启用计划]
    G -->|未通过| I[修复连接或配置]
    I --> G
```

在客户自己的 Microsoft Fabric 环境中，集中监控多个 Tenant、多个 Subscription 的 Azure AI Foundry Token 用量及预估费用。无需额外的运行时 Azure Compute、Notebook 或 Cost Management。V1.0 为部署候选版，尚未完成新客户环境的端到端验证。

## 选择部署方式

| 方式 | 使用场景 | 操作指南 |
|---|---|---|
| 手动部署 | 通过 Azure / Fabric Portal 逐步创建并验证资源 | [手动部署指南](./docs/manual/README.md) · [Pipeline 配置](./docs/manual/Pipeline-Manual-Settings.md) |
| 自动部署 | 使用 Azure Cloud Shell Bash 配置资源 | [自动部署指南](./docs/automatic/README.md) |

两种方式共用同一套 KQL Schema、Pipeline 和 Dashboard 定义。**在同一 Workspace 中只选择一种方式，不要重复创建两套资源。** 请先阅读[安全要求](./SECURITY.md)。

Dashboard 提供[英文版](./templates/Dashboard-EN.json)（默认）、[简体中文版](./templates/Dashboard.zh-CN.json)和[繁体中文版](./templates/Dashboard.zh-TW.json)。自动部署前，在 `deploy.py` 文件顶部将 `DASHBOARD_TEMPLATE` 设置为所需文件。手动部署时，选择对应的 JSON 文件，并按照手动部署指南在私有副本中替换 Query URI 和 Database 名称。请在首次部署前选定语言；之后更换语言可能会新建一个名称不同的 Dashboard。

## 技术架构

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
| 用量采集 | 每 1–10 分钟轮询（Partner 可根据需求和容量设置，默认 10 分钟），PT1M 指标粒度，15 分钟查询窗口 |
| 资源 / 价格更新 | 每日 03:00 / 04:00（UTC+8） |
| 用量 / 价格保留 | 原始用量 90 天；价格 730 天；Hot Cache 7 天 |
| 组件 | 4 条 Pipeline、6 张 Table、15 个 Function、4 个 Dashboard 页面、29 个磁贴 |
| 费用估算 | Native Estimated Cost + 已批准 Meter 零售价格估算；缺失价格不按零计算 |

## Repository 结构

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
├── assets/                      # 手动部署流程图
├── db/                          # Schema、初始化和验收
├── templates/                   # 四条 Pipeline 与多语言 Dashboard
├── config.example.json          # 仅示例，不提交真实配置
├── deploy.py / deploy.sh
├── initialize.sh / validate.sh / schedule.sh
├── foundry-lighthouse-setup-v4.2.sh
└── scripts/security-scan.py
```

## 离线检查

在 Repository 根目录运行以下命令，不会调用 Azure 或 Fabric API：

```bash
python3 deploy.py offline-check
python3 scripts/security-scan.py
```

如果通过 ZIP 下载，请先解压，再进入 Repository 根目录运行命令。部署所需的 OAuth 由客户自己的监控账号授权；配置、生成的 definitions 和日志保留在客户环境中。

## 安全与分享

只提交本 Repository 的模板和文档。不要提交客户导出的 ZIP、Schema CSV、报表数据、Lighthouse reports、真实 Connection 或 Tenant ID。建议在完成组织信息安全审查和代码发布授权前保持 Repository 私有。本项目未附许可证；公开使用和再分发权限须由权利人确认。本项目不代表 Microsoft 官方产品或官方支持承诺。

**轮询频率：** Partner 可在 Fabric Portal 的 Metrics Collector 计划中选择每 1–10 分钟轮询；默认及 V1.0 自动部署脚本使用 10 分钟。缩短间隔前，请根据资源数量、Pipeline 执行时间、Fabric Capacity 实测结果和查询窗口评估可行性。PT1M 是数据粒度，不是实际轮询频率。每分钟全资源轮询、实际部署和价格匹配覆盖率仍需验证。
