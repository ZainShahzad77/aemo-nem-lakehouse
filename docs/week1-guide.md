# Week 1 build guide: Azure, Databricks and the bronze layer

**Goal for the week:** by Sunday you have real AEMO dispatch data landing in a
Unity Catalog volume and loading into a bronze Delta table with Auto Loader.
You can also explain every line of it in an interview.

**Time:** about 8 to 10 hours over the week.
**Cost:** A$0 if you follow the guardrails. Azure gives you US$200 of credit for 30
days, and the Databricks trial makes Databricks usage (DBUs) free for 14 days.

| Day | What you do | Section |
|-----|-------------|---------|
| 1 | Azure account, budget alert, resource group | 1, 2 |
| 2 | Storage account and Databricks workspace | 3 |
| 3 | Unity Catalog: credential, external location, catalog | 4 |
| 4 | Cluster, Git folder, run notebook 00 | 5, 6 |
| 5 | Download AEMO data (notebook 01) | 7 |
| 6 | Auto Loader into bronze (notebook 02), explore (03) | 8, 9 |
| 7 | Practise explaining it, commit, write your notes | 10, 11 |

---

## 0. What you're building this week

```
 nemweb.com.au                     Unity Catalog: catalog "aemo"
 ┌────────────────────┐   01       ┌─────────────────────────────────────────┐
 │ DispatchIS_Reports │ ───────▶   │ landing.nemweb (volume)                 │
 │ one zip / 5 minutes│ download   │   dispatchis/20261221/PUBLIC_...CSV     │
 └────────────────────┘ + unzip    │                 │ 02 Auto Loader         │
                                   │                 ▼                        │
                                   │ bronze.dispatchis_raw (Delta table)      │
                                   │   one row per line + file + load time    │
                                   └─────────────────────────────────────────┘
          (week 2: silver.dispatch_price, silver.region_demand ... then gold)
```

**About the data.** AEMO runs the National Electricity Market (NEM) dispatch
engine every 5 minutes. It publishes the results as a zip at
`https://nemweb.com.au/Reports/Current/DispatchIS_Reports/`. Each zip has one
CSV (about 160 KB), so a day adds up to about 288 files, or 45 MB. The folder keeps
about the last 2 days. Older data moves to `/Reports/Archive/DispatchIS_Reports/`
as one zip per day.

The CSV is in AEMO's **MMS format**. One file holds several tables:

```
C,NEMP.WORLD,DISPATCHIS,AEMO,PUBLIC,2026/12/19,...      <- C: comment / header / footer
I,DISPATCH,PRICE,5,SETTLEMENTDATE,RUNNO,REGIONID,...    <- I: column names for the next rows
D,DISPATCH,PRICE,5,"2026/12/19 19:00:00",1,NSW1,...     <- D: data rows
I,DISPATCH,REGIONSUM,9,SETTLEMENTDATE,...,TOTALDEMAND   <- the next table starts
D,DISPATCH,REGIONSUM,9,"2026/12/19 19:00:00",1,NSW1,...,7911.62,...
C,"END OF REPORT",1077                                   <- footer with the line count
```

A real file we downloaded had 7 tables. The two you care about are
`DISPATCH,PRICE` (price per region, `RRP` in $/MWh) and `DISPATCH,REGIONSUM`
(demand per region, `TOTALDEMAND` in MW). Bronze keeps the file as raw lines
because no normal CSV reader can handle several tables in one file. Silver
splits them out next week.

---

## 1. Create the Azure account (day 1)

1. Sign up at <https://azure.microsoft.com/pricing/purchase-options/azure-account>.
   You need a credit or debit card (not prepaid) to verify your identity. You get **US$200 of credit for 30 days**.
2. **Upgrade to pay-as-you-go straight away** (Portal → Subscriptions → your
   subscription → Upgrade). Databricks clusters won't start on a "Free Trial"
   subscription because of its spending limit. Upgrading keeps the
   remaining credit, and you only pay once the credit is used up or has expired.
3. Check your vCPU quota: Portal → **Quotas** → Compute → filter to region
   **Australia East**. You need at least **8 vCPUs** of *Total Regional vCPUs*
   and of the *Standard DDSv5 Family*. If either is lower, click it and
   request an increase to 8. Approval is usually automatic and takes minutes.

> **Why Australia East?** It keeps Australian market data in Australia. That's a small
> but nice detail to mention in an interview.

## 2. Cost guardrails (day 1, before you create anything else)

Once you upgrade to pay-as-you-go, there's no spending limit any more. These guardrails replace it.

| Guardrail | How | Why |
|-----------|-----|-----|
| **Budget alert** | Portal → Cost Management → Budgets → Add. Monthly, **A$30**, alerts at 50%, 90% and 100% to your email | Budgets only *alert*. They don't stop spending, so read the emails |
| **One resource group** | Create `rg-aemo-lakehouse` in Australia East and put everything in it | You can see all the cost in one place, and delete it all with one click when you're done |
| **No NAT gateway** | When you create the workspace (step 3), turn **Secure Cluster Connectivity (No Public IP)** off | With it on, Azure adds a NAT gateway that costs about US$30+ a month even when nothing is running |
| **Single-node cluster, 15-minute auto-terminate** | Step 5 | Idle clusters are the main way people burn credit |
| **Batch-style streams** | `trigger(availableNow=True)` in notebook 02 | The stream processes new files, then stops. It never runs all day |
| **Trial end reminder** | Put a calendar reminder at **day 12** of the Databricks trial | From day 15, DBUs are charged. See "After the trial" below |

**After the trial (from about week 3).** You have two options. Option A: keep going on
pay-as-you-go. With a single node that auto-terminates, a 2-hour session costs
roughly A$2–4 (check the [Azure Databricks pricing page](https://azure.microsoft.com/pricing/details/databricks/)
for current rates). Option B: build in
[Databricks Free Edition](https://learn.microsoft.com/azure/databricks/getting-started/free-trial-vs-free-edition), which
has no time limit, and use Azure only for the final demo. Free Edition only allows outbound
traffic to a short list of trusted sites, so it probably can't reach nemweb, so you'd run `scripts/download_local.py` on your laptop and upload the
files. The code in this repo works unchanged on both.

## 3. Storage account and Databricks workspace (day 2)

**3a. Storage account (your data lake).**
Portal → Create → *Storage account*:
- Resource group `rg-aemo-lakehouse`, name e.g. `staemolake<yourinitials>` (must be globally unique, lowercase)
- Region Australia East, Performance **Standard**, Redundancy **LRS** (cheapest)
- **Advanced tab → tick "Enable hierarchical namespace"**. This is what makes it
  ADLS Gen2, which gives you real folders and is what Databricks expects.
- After it's created, go to Containers → **+ Container** → name it `lakehouse`.

**3b. Access Connector for Azure Databricks.** This is a managed identity, so you don't need keys.
Portal → Create → search "Access Connector for Azure Databricks" → name
`ac-aemo-lakehouse`, same resource group and region.
Then on the **storage account** → Access control (IAM) → Add role assignment →
**Storage Blob Data Contributor** → Assign access to *Managed identity* →
pick `ac-aemo-lakehouse`.

**3c. Databricks workspace.**
Portal → Create → *Azure Databricks*. The **Basics** tab:
- Resource group `rg-aemo-lakehouse`, workspace name `dbw-aemo-lakehouse`, region Australia East
- **Workspace type: Hybrid.** The portal selects *Serverless* by default, so change it.
  Hybrid is the classic workspace this guide uses, with clusters you configure
  yourself (step 5). It's also the workspace that the 14-day Trial tier is documented for.
- **Pricing tier: Trial (Premium – 14-Days Free DBUs).** The dropdown starts on
  *Premium*, so open it and pick *Trial*. If you don't see Trial, see the note below.
- **Networking tab:** set *Deploy with Secure Cluster Connectivity (No Public IP)* to **No**
  (this is the NAT gateway guardrail). Leave VNet injection off.
- Review + Create. It takes about 5 minutes. If it fails, delete the failed workspace and try again.

> **Serverless or Hybrid?** A *Serverless* workspace (in preview at the time of writing)
> has no clusters to configure and no NAT gateway, and it comes with Databricks-managed storage.
> It's simpler, and every notebook in this repo also runs on serverless compute. We use
> Hybrid for three reasons. The free Trial DBUs are documented for it. Configuring a cluster
> is on the Data Engineer Associate exam. And "I sized and configured the cluster myself"
> is a stronger interview answer.
>
> **No Trial option?** Pick *Premium* instead, and keep the cluster guardrails in step 5
> strictly. You'll pay for DBUs from day one, roughly a few dollars per 2-hour session,
> which comes out of the US$200 credit.

Launch the workspace. New Azure workspaces come with **Unity Catalog
already enabled**. In the left sidebar, click **Catalog** and you'll see a
catalog named after your workspace.

## 4. Unity Catalog setup (day 3)

**What Unity Catalog is, in SQL terms:** one place that holds the permissions
and metadata for tables *and* files. It uses three-part names: `catalog.schema.table`.
It's like `database.schema.table`, but it covers every workspace and the storage underneath too.

You'll register your storage account with Unity Catalog, so that your `aemo` catalog keeps
its data in *your* lake. This is the step where you can say "I configured Unity Catalog
with a managed identity and an external location" in an interview.

1. **Storage credential:** Catalog → ⚙ (gear) → **Credentials** → Create credential →
   type *Azure Managed Identity* → name `cred_aemo_lake` → paste the Access
   Connector's **Resource ID** (Portal → `ac-aemo-lakehouse` → Overview → JSON view, or Properties).
2. **External location:** Catalog → ⚙ → **External locations** → Create →
   name `loc_aemo_lake`, URL `abfss://lakehouse@<storageaccount>.dfs.core.windows.net/`,
   credential `cred_aemo_lake` → **Test connection** (all green).
3. Open `notebooks/00_setup_unity_catalog.sql` (after step 6) and use the
   `MANAGED LOCATION` version of `CREATE CATALOG`, pointing at
   `abfss://lakehouse@<storageaccount>.dfs.core.windows.net/aemo`.

> **If you're short on time:** the plain `CREATE CATALOG IF NOT EXISTS aemo` often
> works without steps 1 and 2, because the workspace has default storage. Do the full version
> anyway when you can. It's the governance story recruiters ask about.

## 5. Cluster (day 4)

Compute → Create compute:

| Setting | Value | Why |
|---------|-------|-----|
| Policy | Unrestricted | |
| **Single node** | ✔ | One VM that does both jobs (driver and worker). Plenty for MBs of data |
| Access mode | **Dedicated** (single user) | Works with Unity Catalog, and only you use it |
| Databricks runtime | The newest version marked **LTS** | LTS = long-term support, which is the stable option |
| Photon | Off | Costs more DBUs, and you don't need it at this data size |
| Node type | `Standard_D4ds_v5` (4 vCPU, 16 GB) | Small and cheap. If you only have quota for another family, pick a 4-vCPU one from it |
| **Terminate after** | **15** minutes of inactivity | Guardrail |

## 6. Connect this repo as a Git folder (day 4)

1. In Databricks: avatar → **Settings → Linked accounts → Git integration**, then pick GitHub
   and either link with the GitHub app or paste a personal access token (fine-grained, scoped to the
   `aemo-nem-lakehouse` repo, with *Contents: read and write*).
2. Workspace → your user folder → **Create → Git folder** → paste the repo URL.
3. Open `notebooks/00_setup_unity_catalog.sql`, attach the cluster, and **Run all**.
   You should see schemas `landing, bronze, silver, gold` and volumes
   `landing.nemweb` and `bronze.checkpoints`.

From now on, you edit code locally or in Databricks and commit from either one. Make a small
commit every day. Recruiters look at the commit history.

## 7. Download AEMO data into landing (day 5)

Open `notebooks/01_download_to_landing.py` and run it. The first run downloads
50 files (the `max_files` widget). Set it to `0` to download everything in
`Current/`, which is about 2 days or 576 files, in a few minutes.

What the code does (`src/aemo_lakehouse/nemweb.py`):

1. **Reads the directory listing** (an HTML page) and pulls out every `PUBLIC_DISPATCHIS_*.zip`
   link with a regular expression. SQL picture: `SELECT DISTINCT name, url FROM listing ORDER BY stamp`.
2. **Skips files it already has.** It checks whether the CSV already exists in landing.
   SQL picture: `WHERE NOT EXISTS (SELECT 1 FROM landing WHERE ...)`. Because of this,
   re-running is safe, which is called **idempotent**. That word comes up in interviews.
3. **Unzips in memory** and writes the CSV to `.../dispatchis/<YYYYMMDD>/`. It writes to a
   temporary name first, then renames, so Auto Loader never picks up a half-written file.
4. **Handles nested zips**, because the Archive folder has daily zips that contain the 5-minute zips.
5. **Skips files that disappeared.** The oldest files leave `Current/` every 5 minutes,
   so a file in the listing can be gone a second later. It returns 404, and we skip it.

Why is this plain Python and not Spark? Because it's a handful of small HTTP calls.
Spark is for processing data in parallel, not for downloading 20 KB files. Knowing when *not*
to use Spark is a good thing to show in an interview.

**Check:** `LIST '/Volumes/aemo/landing/nemweb/dispatchis/'` shows day folders, and
`Catalog → aemo → landing → nemweb` lets you click through to the files.

## 8. Auto Loader into bronze (day 6)

Open `notebooks/02_bronze_autoloader.py` and run it. Then run notebook 01 again (to get new
files) and 02 again. Only the new files are loaded.

### Every PySpark line, in SQL terms

```python
raw_lines = (
    spark.readStream.format("cloudFiles")        # FROM <new files only>  (Auto Loader)
    .option("cloudFiles.format", "text")         # each line of each file = one row, column `value`
    .option("pathGlobFilter", "PUBLIC_*.CSV")    # WHERE file_name LIKE 'PUBLIC_%.CSV'
    .load(landing_dir)                           # the folder to watch
)
```

| PySpark | SQL equivalent | Notes |
|---------|----------------|-------|
| `spark.readStream` | A query that runs incrementally | "Stream" here means *only new input each run*. It doesn't have to run forever |
| `.format("cloudFiles")` | `FROM read_files(...)` but stateful | Auto Loader. It remembers which files it has processed |
| `cloudFiles.format = text` | One `STRING` column called `value` | We don't parse CSV in bronze on purpose |
| `F.split(col, ",", 5)` | `split(value, ',', 5)` | The same function exists in Databricks SQL. A limit of 5 means "cut at the first 4 commas only" |
| `F.get(parts, 0)` | `get(split(value, ','), 0)` | Element 0, the first one. `get` returns NULL when the line has fewer fields instead of failing the whole load (the footer line has only 3 fields) |
| `.alias("record_type")` | `AS record_type` | |
| `F.col("_metadata.file_path")` | `_metadata.file_path` | A hidden column with the source file's path, its lineage |
| `F.current_timestamp()` | `current_timestamp()` | When we loaded it. This is audit info |
| `.select(...)` | `SELECT ...` | |
| `writeStream.format("delta")` | `INSERT INTO` a Delta table | Delta = Parquet files + a transaction log, which gives you ACID, time travel and MERGE |
| `.option("checkpointLocation", ...)` | (no SQL equivalent) | The folder where Auto Loader stores which files are done. **This is how you get exactly-once loading** |
| `.trigger(availableNow=True)` | Run it like a batch job | Process everything new, then stop. It's cheap, and you can schedule it in week 3 |
| `.toTable("aemo.bronze.dispatchis_raw")` | `INSERT INTO aemo.bronze.dispatchis_raw` | Creates the table on the first run |
| `query.awaitTermination()` | Wait until the INSERT finishes | |

The pure SQL version, which you can mention in an interview, would be a streaming table in
Lakeflow Declarative Pipelines, which you'll do in week 3:

```sql
CREATE OR REFRESH STREAMING TABLE bronze_dispatchis_raw AS
SELECT value AS raw_line, split(value, ',')[0] AS record_type, _metadata.file_path AS source_file, current_timestamp() AS ingested_at
FROM STREAM read_files('/Volumes/aemo/landing/nemweb/dispatchis/', format => 'text');
```

### Bronze design decisions (have these ready)

- **Raw lines, not parsed columns.** The file holds 7 tables with different columns. If you parse in
  bronze, a schema change from AEMO breaks ingestion. Keeping raw lines means bronze never breaks, and you can rebuild silver
  from it.
- **Lineage columns** (`source_file`, `source_file_modified_at`, `ingested_at`). You can trace
  any number in a dashboard back to the exact AEMO file it came from.
- **The landing folder is partitioned by day.** It's easy to delete or re-load one day, and file listings stay fast.
- **The checkpoint lives in a UC volume.** It's governed and backed up along with everything else, and
  it isn't hidden in DBFS.

## 9. Explore and check (day 6)

Run `notebooks/03_explore_bronze.sql`. It:

1. Counts rows per MMS table. Expect 5 `D` rows per file for PRICE and REGIONSUM (one per region:
   NSW1, QLD1, SA1, TAS1, VIC1).
2. **Checks completeness.** Each file's footer (`C,"END OF REPORT",1077`) gives its line count.
   The query compares that with the rows actually loaded. This is your first data quality check, and in week 3 it
   becomes a pipeline *expectation*.
3. Gives a sneak peek of silver: the 5-minute price and demand per region, pulled out with `split` in plain SQL.

## 10. Interview questions you can now answer

1. *"Walk me through your ingestion."* nemweb → Python downloader (idempotent, atomic writes) →
   UC volume partitioned by day → Auto Loader (text) → bronze Delta with lineage columns.
2. *"How do you avoid loading a file twice?"* The downloader skips files it already has, and the Auto Loader
   checkpoint records every processed file, so you get exactly-once loading into bronze.
3. *"Why Auto Loader and not `spark.read`?"* `spark.read` re-reads everything. Auto Loader
   only reads new files and scales to millions of files.
4. *"Why keep raw lines in bronze?"* The source has several tables per file, and AEMO changes
   schemas. Bronze has to stay loadable and replayable no matter what.
5. *"What does Unity Catalog give you?"* Access control and lineage for tables *and* files in one place,
   with storage access through a managed identity instead of keys.
6. *"How did you control cost?"* Single node, auto-terminate, `availableNow`, no NAT gateway,
   a budget alert, everything in one resource group.

## 11. End-of-week checklist

- [ ] Budget alert set, and the trial end date is in your calendar
- [ ] `aemo` catalog with landing, bronze, silver and gold schemas
- [ ] At least one full day of data in `aemo.bronze.dispatchis_raw`
- [ ] The completeness check in notebook 03 shows `complete = true` for every file
- [ ] Re-running 01 then 02 adds only new files
- [ ] `pytest` passes locally (`pip install -r requirements-dev.txt && pytest`)
- [ ] At least 3 commits pushed, and the README "Status" section updated
- [ ] Cluster terminated 🙂

**Next week (week 2):** silver tables (`dispatch_price`, `region_demand`) with proper types,
de-duplication with `MERGE`, and your first gold table.
