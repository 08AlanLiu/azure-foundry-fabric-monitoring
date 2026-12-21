---
title: Azure Foundry Fabric Monitoring V1.0
description: Monitor Azure AI Foundry token usage and estimated costs across tenants and subscriptions in a customer-owned Microsoft Fabric environment.
---

[English](./README.md) | [简体中文](./README.zh-CN.md) | [繁體中文](./README.zh-TW.md)

## Azure Foundry Fabric Monitoring · V1.0

```mermaid
flowchart TD
    A[Customer tenant / Fabric workspace] --> B[Reader / Azure Lighthouse authorization]
    B --> C{Choose a deployment method}
    C -->|Portal manual| D[Create Eventhouse, KQL, connections, and pipelines]
    C -->|Cloud Shell automatic| E[Configure connections, config, plan, and deploy]
    D --> F[Run initial Discovery → Pricing → Metrics]
    E --> F
    F --> G[Validate dashboard, fields, and capacity]
    G -->|Pass| H[Enable schedules]
    G -->|Fail| I[Fix connections or configuration]
    I --> G
```

Monitor Azure AI Foundry token usage and estimated costs across multiple tenants and subscriptions in the customer's own Microsoft Fabric environment. No additional runtime Azure compute, notebooks, or Cost Management are required. V1.0 is a deployment candidate and has not completed end-to-end validation in a new customer environment.

## Choose a deployment method

| Method | Use case | Guide |
|---|---|---|
| Manual deployment | Create and verify resources step by step in Azure and Fabric portals | [Manual deployment guide](./docs/manual/README.md) · [Pipeline configuration](./docs/manual/Pipeline-Manual-Settings.md) |
| Automatic deployment | Configure resources in Azure Cloud Shell Bash | [Automatic deployment guide](./docs/automatic/README.md) |

Both methods use the same KQL schema, pipelines, and dashboard definitions. **Choose one method; do not create both deployments in the same workspace.** Review the [security requirements](./SECURITY.md) first.

Dashboard templates are available in [English](./templates/Dashboard-EN.json) (default), [Simplified Chinese](./templates/Dashboard.zh-CN.json), and [Traditional Chinese](./templates/Dashboard.zh-TW.json). Before an automatic deployment, set `DASHBOARD_TEMPLATE` near the top of `deploy.py` to the desired file. For manual deployment, select the matching JSON file and replace the Query URI and database name in a private copy as described in the manual guide. Choose the language before the first deployment; a later language change may create a separately named dashboard.

## Technical architecture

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

| Feature | V1.0 |
|---|---|
| Usage collection | Poll every 1–10 minutes (partner-configurable based on requirements and capacity; default: 10 minutes), PT1M metric granularity, 15-minute query window |
| Resource and price refresh | Daily at 03:00 and 04:00 (UTC+8) |
| Usage and price retention | Raw usage: 90 days; prices: 730 days; Hot Cache: 7 days |
| Components | 4 pipelines, 6 tables, 15 functions, 4 dashboard pages, 29 tiles |
| Cost estimates | Native Estimated Cost plus approved Meter retail-price estimates; missing prices are not treated as zero |

## Repository structure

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
├── assets/                      # Manual deployment flow diagrams
├── db/                          # Schema, initialization, and validation
├── templates/                   # Four pipelines and localized dashboards
├── config.example.json          # Example only; never commit real configuration
├── deploy.py / deploy.sh
├── initialize.sh / validate.sh / schedule.sh
├── foundry-lighthouse-setup-v4.2.sh
└── scripts/security-scan.py
```

## Offline checks

Run these commands from the repository root. They do not call Azure or Fabric APIs:

```bash
python3 deploy.py offline-check
python3 scripts/security-scan.py
```

If you download a ZIP, extract it and run the commands from the repository root. The customer's monitoring account authorizes the required OAuth connections. Configuration, generated definitions, and logs remain in the customer's environment.

## Security and sharing

Commit only repository templates and documentation. Do not commit customer-exported ZIP files, schema CSVs, report data, Lighthouse reports, real connections, or tenant IDs. Keep the repository private until organizational security review and code-release authorization are complete. No license is included; the rights holder must confirm permissions for public use and redistribution. This project is not an official Microsoft product and does not imply official support.

**Polling frequency:** Partners can choose a 1–10 minute Metrics Collector schedule in the Fabric portal. The default and V1.0 automatic deployment script use a 10-minute interval. Before shortening it, review resource counts, pipeline duration, measured Fabric Capacity, and the query window. PT1M is the data granularity, not the polling interval. Per-minute polling across all resources, production deployment, and price-match coverage still require validation.
