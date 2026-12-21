-- Databricks notebook source
-- MAGIC %md
-- MAGIC # 03 Explore bronze (end-of-week-1 check)
-- MAGIC
-- MAGIC Quick SQL checks that bronze holds what we expect, plus a sneak peek of
-- MAGIC the silver logic coming in week 2. Nothing here writes tables.

-- COMMAND ----------

-- Which MMS tables arrived, and how many rows of each?
-- Expect DISPATCH/PRICE and DISPATCH/REGIONSUM with 5 D rows per file (one per region).
SELECT report_name, report_subtype, report_version, record_type,
       count(*)                    AS rows,
       count(DISTINCT source_file) AS files
FROM   aemo.bronze.dispatchis_raw
WHERE  record_type IN ('I', 'D')   -- C rows are file headers and footers
GROUP  BY ALL
ORDER  BY report_subtype, record_type;

-- COMMAND ----------

-- Each file should list its own row count in the "END OF REPORT" footer.
-- Compare that to what we loaded. A mismatch means a truncated file.
WITH footer AS (
  SELECT source_file, CAST(split(raw_line, ',')[2] AS INT) AS expected_lines
  FROM   aemo.bronze.dispatchis_raw
  WHERE  record_type = 'C' AND raw_line LIKE 'C,"END OF REPORT"%'
),
loaded AS (
  SELECT source_file, count(*) AS loaded_lines
  FROM   aemo.bronze.dispatchis_raw
  GROUP  BY source_file
)
SELECT l.source_file, f.expected_lines, l.loaded_lines,
       f.expected_lines = l.loaded_lines AS complete
FROM   loaded l LEFT JOIN footer f USING (source_file)
ORDER  BY complete, l.source_file
LIMIT  20;

-- COMMAND ----------

-- Sneak peek of silver: 5-minute price by region.
-- In DISPATCH PRICE v5 the fields are:
--   [4] SETTLEMENTDATE  [6] REGIONID  [8] INTERVENTION  [9] RRP ($/MWh)
-- INTERVENTION = 0 keeps the normal market run (1 = AEMO intervention pricing).
SELECT to_timestamp(trim('"' FROM f[4]), 'yyyy/MM/dd HH:mm:ss') AS interval_end,
       f[6]                                                     AS region,
       CAST(f[9] AS DOUBLE)                                     AS price_aud_mwh
FROM  (SELECT split(raw_line, ',') AS f
       FROM   aemo.bronze.dispatchis_raw
       WHERE  record_type = 'D' AND report_name = 'DISPATCH' AND report_subtype = 'PRICE')
WHERE f[8] = '0'
ORDER BY interval_end DESC, region
LIMIT 25;

-- COMMAND ----------

-- Same idea for demand. In DISPATCH REGIONSUM v9: [9] TOTALDEMAND (MW).
SELECT to_timestamp(trim('"' FROM f[4]), 'yyyy/MM/dd HH:mm:ss') AS interval_end,
       f[6]                                                     AS region,
       CAST(f[9] AS DOUBLE)                                     AS total_demand_mw
FROM  (SELECT split(raw_line, ',') AS f
       FROM   aemo.bronze.dispatchis_raw
       WHERE  record_type = 'D' AND report_subtype = 'REGIONSUM')
WHERE f[8] = '0'
ORDER BY interval_end DESC, region
LIMIT 25;
