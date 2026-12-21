-- Databricks notebook source
-- MAGIC %md
-- MAGIC # 00 Set up Unity Catalog objects
-- MAGIC
-- MAGIC Run once. Creates the catalog, one schema per medallion layer, and the
-- MAGIC volumes (governed folders) for raw files and stream checkpoints.
-- MAGIC
-- MAGIC Unity Catalog uses a three-level name: `catalog.schema.object`,
-- MAGIC like `database.schema.table` in SQL Server.
-- MAGIC
-- MAGIC If `CREATE CATALOG` fails with an error about a storage location, use the
-- MAGIC `MANAGED LOCATION` version below (week 1 guide, step 4).

-- COMMAND ----------

CREATE CATALOG IF NOT EXISTS aemo
COMMENT 'AEMO NEM electricity market lakehouse (portfolio project)';

-- If the line above fails, comment it out and use this one instead, with the
-- external location you created in the guide:
-- CREATE CATALOG IF NOT EXISTS aemo
--   MANAGED LOCATION 'abfss://lakehouse@<storageaccount>.dfs.core.windows.net/aemo';

-- COMMAND ----------

USE CATALOG aemo;

CREATE SCHEMA IF NOT EXISTS landing COMMENT 'Raw files exactly as downloaded from nemweb';
CREATE SCHEMA IF NOT EXISTS bronze  COMMENT 'Raw records loaded into Delta, no business logic';
CREATE SCHEMA IF NOT EXISTS silver  COMMENT 'Typed, cleaned, de-duplicated tables';
CREATE SCHEMA IF NOT EXISTS gold    COMMENT 'Business-level aggregates for dashboards and the AI agent';

-- COMMAND ----------

-- A volume is a governed folder for files (not tables).
-- Path form: /Volumes/<catalog>/<schema>/<volume>/...
CREATE VOLUME IF NOT EXISTS aemo.landing.nemweb
COMMENT 'Unzipped AEMO CSVs, partitioned by report and day';

CREATE VOLUME IF NOT EXISTS aemo.bronze.checkpoints
COMMENT 'Auto Loader checkpoints and schema tracking';

-- COMMAND ----------

SHOW SCHEMAS IN aemo;

-- COMMAND ----------

SHOW VOLUMES IN aemo.landing;
