# Account Brief Agent - Client Deployment Guide

Nuclear PPA Account Brief agent (OpenAI Agents SDK, Databricks App). Reads Salesforce Account
data from Unity Catalog through one SQL warehouse and the Sales Coach Training Guide from a file
bundled with the app; the LLM is a Databricks-hosted Claude endpoint.

## 0. Pre-filled for this environment

| Item | Value |
|---|---|
| Databricks workspace | `https://adb-7405618529661339.19.azuredatabricks.net` |
| App name | `agent-account-brief-json` (already exists in the workspace, so bind it, see section 4) |
| MLflow experiment ID | `1974859485127240` |
| SQL warehouse | `e2b88ac184419e17` (Serverless Starter Warehouse) |
| Model | `databricks-claude-sonnet-5-5` (Databricks-hosted; set by `AGENT_MODEL`) |
| Account data | `bronze_mdsales_dev.salescoach.account_brief_test_view` (`ACCOUNT_VIEW`) |
| Training Guide | Ships with the app: `agent_server/training_guide.md` (no table needed) |

No Azure / Foundry / Entra settings or secrets are required. To use Foundry instead, see the
commented block in `.env.example`.

## 1. Model access

The app calls the Databricks serving endpoint `databricks-claude-sonnet-5-5`. `databricks.yml`
declares it as the `llm-endpoint` resource with `CAN_QUERY`, so the app's service principal is
granted access on deploy. Responses use the Chat Completions API (the Responses API is not
supported for this endpoint), and `agent_server/agent.py` flattens Claude's reasoning blocks so
the OpenAI Agents SDK can read them.

## 2. Data prerequisites (Unity Catalog)

`ACCOUNT_VIEW` must expose columns `Id, Name, Type, Industry, BillingCity, BillingState,
BillingCountry, LastModifiedDate` (extra columns such as `Company_Name`, `Parent_Company`,
`Domestic_Parent`, `Global_Parent`, `Contract_Legal_Name`, `DBA_Name` are passed to the model).

Find the app's service principal on the app's Authorization page or with
`databricks service-principals list --profile <profile>`. Unity Catalog grants take its
**application ID** (GUID). Then run `sql/03_grants.sql` with that ID filled in.

## 4. Deploy

```bash
databricks auth login --host https://adb-<id>.<n>.azuredatabricks.net --profile client
databricks bundle validate --profile client
databricks bundle deploy   --profile client
databricks bundle run client_acc_brief_agent --profile client
databricks apps logs agent-account-brief-json --profile client --follow
```
If "An app with the same name already exists", bind it:
`databricks bundle deployment bind client_acc_brief_agent <app-name> --auto-approve`.

## 5. Local test (optional)
Copy `.env.example` to `.env`, set `DATABRICKS_CONFIG_PROFILE`, then `uv run start-app`. Run `uv run pytest` for unit tests.

## Notes
- `e2e-chatbot-app-next/` (chat UI) is bundled so the client VM does not need GitHub access.
  `node_modules` is excluded; the app installs and builds it at start (needs npm registry access).
  If the VM has no registry access, request an internal mirror.
- Python deps resolve from `uv.lock`; the VM needs access to PyPI or an internal mirror.
- No secrets are included in this package.
