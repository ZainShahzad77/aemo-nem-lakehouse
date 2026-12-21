# Databricks notebook source
# MAGIC %md
# MAGIC # 02 Load landing files into bronze with Auto Loader
# MAGIC
# MAGIC Reads every new CSV in the landing volume and appends each **line** to the
# MAGIC Delta table `aemo.bronze.dispatchis_raw`, with the source file and load time.
# MAGIC
# MAGIC Why one row per line instead of parsing the CSV? AEMO files hold several
# MAGIC tables in one file (see `src/aemo_lakehouse/mms_csv.py`). Bronze keeps the
# MAGIC data exactly as received, so silver can be rebuilt from it at any time.
# MAGIC
# MAGIC SQL picture of this notebook:
# MAGIC ```sql
# MAGIC INSERT INTO aemo.bronze.dispatchis_raw
# MAGIC SELECT line, split(line, ',')[0] AS record_type, ..., file_path, now()
# MAGIC FROM   <only the files we have not loaded before>
# MAGIC ```
# MAGIC Auto Loader is the part that remembers "files we have not loaded before".

# COMMAND ----------

from pyspark.sql import functions as F

dbutils.widgets.text("landing_dir", "/Volumes/aemo/landing/nemweb/dispatchis")
dbutils.widgets.text("checkpoint_dir", "/Volumes/aemo/bronze/checkpoints/dispatchis_raw")
dbutils.widgets.text("target_table", "aemo.bronze.dispatchis_raw")

landing_dir = dbutils.widgets.get("landing_dir")
checkpoint_dir = dbutils.widgets.get("checkpoint_dir")
target_table = dbutils.widgets.get("target_table")

# COMMAND ----------

# 1. SOURCE: like FROM, but incremental.
#    format("cloudFiles") = Auto Loader. It lists the folder, keeps a record of
#    files already processed in the checkpoint, and only reads new ones.
#    cloudFiles.format = "text" means each line of a file becomes one row
#    with one string column called `value`.
raw_lines = (
    spark.readStream.format("cloudFiles")
    .option("cloudFiles.format", "text")
    .option("pathGlobFilter", "PUBLIC_*.CSV")        # WHERE file_name LIKE 'PUBLIC_%.CSV'
    .option("cloudFiles.includeExistingFiles", "true")  # first run loads the backlog too
    .load(landing_dir)
)

# COMMAND ----------

# 2. TRANSFORM: the SELECT list.
#    split(value, ',', 5) cuts at most 5 pieces: the first 4 fields that say
#    what kind of row this is, then everything else untouched.
#    F.get(array, i) is array[i] but returns NULL when the line is shorter
#    (the footer line `C,"END OF REPORT",1077` has only 3 fields). Plain
#    parts[3] would fail the whole load under ANSI SQL mode.
#    _metadata is a hidden column Databricks adds for file sources.
parts = F.split(F.col("value"), ",", 5)

bronze = raw_lines.select(
    F.col("value").alias("raw_line"),
    F.get(parts, 0).alias("record_type"),          # C, I or D
    F.get(parts, 1).alias("report_name"),          # e.g. DISPATCH
    F.get(parts, 2).alias("report_subtype"),       # e.g. PRICE, REGIONSUM
    F.get(parts, 3).alias("report_version"),       # schema version, e.g. 5
    F.col("_metadata.file_path").alias("source_file"),
    F.col("_metadata.file_modification_time").alias("source_file_modified_at"),
    F.current_timestamp().alias("ingested_at"),
)

# COMMAND ----------

# 3. SINK: like INSERT INTO, run as a streaming query.
#    trigger(availableNow=True) = process everything new, then stop. It behaves
#    like a batch job, so the cluster isn't kept busy waiting for files.
#    checkpointLocation is where Auto Loader stores its "already loaded" list.
#    Delete the checkpoint folder and the table together to reload from scratch.
query = (
    bronze.writeStream.format("delta")
    .option("checkpointLocation", checkpoint_dir)
    .trigger(availableNow=True)
    .toTable(target_table)
)
query.awaitTermination()
print(query.lastProgress and query.lastProgress.get("numInputRows"), "rows loaded in last batch")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Check the result

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT record_type, report_name, report_subtype, report_version, count(*) AS rows
# MAGIC FROM   aemo.bronze.dispatchis_raw
# MAGIC GROUP  BY ALL
# MAGIC ORDER  BY rows DESC

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Run notebook 01 then this notebook again: only the new files are added.
# MAGIC SELECT count(DISTINCT source_file) AS files, count(*) AS lines, max(ingested_at) AS last_load
# MAGIC FROM   aemo.bronze.dispatchis_raw
