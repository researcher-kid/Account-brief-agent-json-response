-- Run on SQL warehouse e2b88ac184419e17 by a user who can CREATE VIEW in the target schema.
-- The agent reads PascalCase columns (Id, Name, Type, ...). The bronze Salesforce table has
-- lowercase columns, so this view renames the required ones and passes every other column through.
--
-- STEP 0 - verify the source column names first, and edit the list below if any differ:
--   DESCRIBE TABLE retail_ingest_stage.bronze_salesforce.account;
-- Required: id, name, type, industry, billingcity, billingstate, billingcountry, lastmodifieddate.
-- (If lastmodifieddate does not exist, use systemmodstamp AS LastModifiedDate.)
--
-- To expose only specific fields (recommended for production), replace the "* EXCEPT" line with an
-- explicit column list.

CREATE OR REPLACE VIEW retail_ingest_stage.bronze_salesforce.v_account_brief AS
SELECT
  id                AS Id,
  name              AS Name,
  type              AS Type,
  industry          AS Industry,
  billingcity       AS BillingCity,
  billingstate      AS BillingState,
  billingcountry    AS BillingCountry,
  lastmodifieddate  AS LastModifiedDate,
  * EXCEPT (id, name, type, industry, billingcity, billingstate, billingcountry, lastmodifieddate)
FROM retail_ingest_stage.bronze_salesforce.account
WHERE coalesce(isdeleted, false) = false;
