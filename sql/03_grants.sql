-- Grants for the service principal of the app "agent-account-brief-app".
-- Application ID (service_principal_client_id from `databricks apps get agent-account-brief-app`):
--   990826b0-ce10-4987-8b11-63e5d580f204
-- Run once, as a user who can grant on bronze_mdsales_dev.
GRANT USE CATALOG ON CATALOG bronze_mdsales_dev TO `990826b0-ce10-4987-8b11-63e5d580f204`;
GRANT USE SCHEMA  ON SCHEMA  bronze_mdsales_dev.salescoach TO `990826b0-ce10-4987-8b11-63e5d580f204`;
GRANT SELECT ON TABLE bronze_mdsales_dev.salescoach.account_brief_test_view TO `990826b0-ce10-4987-8b11-63e5d580f204`;
-- The view runs with its owner's rights on the underlying table
-- (retail_ingest_v2_dev.bronze_salesforce.account), so the app principal does not need SELECT
-- on that table. The Training Guide is read from agent_server/training_guide.md, so no guide
-- table grant is needed.
