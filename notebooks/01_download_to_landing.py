# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # 01 Download AEMO dispatch files into the landing volume
# MAGIC
# MAGIC Pulls every new 5-minute `PUBLIC_DISPATCHIS_*.zip` from nemweb, unzips it,
# MAGIC and writes the CSV to `/Volumes/aemo/landing/nemweb/dispatchis/<YYYYMMDD>/`.
# MAGIC
# MAGIC Safe to re-run: files already in landing are skipped.
# MAGIC This step is plain Python, not Spark. Spark starts in notebook 02.

# COMMAND ----------

# Make the repo's src/ folder importable from this notebook.
import os
import sys

sys.path.append(os.path.abspath("../src"))

from aemo_lakehouse import nemweb

# COMMAND ----------

# Widgets are notebook parameters. Jobs can override them later.
dbutils.widgets.text("landing_dir", "/Volumes/aemo/landing/nemweb/dispatchis")
dbutils.widgets.text("max_files", "0")  # keep the first run small

landing_dir = dbutils.widgets.get("landing_dir")
max_files = int(dbutils.widgets.get("max_files")) or None  # 0 means no limit

# COMMAND ----------

written = nemweb.sync_current_dispatchis(landing_dir, max_files=max_files)
print(f"Wrote {len(written)} new CSV files")
for path in written[:5]:
    print("  ", path)

# COMMAND ----------

# MAGIC %md
# MAGIC Check what is in landing. `LIST` is the SQL way to look inside a volume.

# COMMAND ----------

# MAGIC %sql
# MAGIC LIST '/Volumes/aemo/landing/nemweb/dispatchis/'
