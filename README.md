# Omni

**Developers and AI assistants:** start with [Folder 1: numbered project map](1/PROJECT-MAP.md).

Omni is a local **import catalog** for files and approved database snapshots. It keeps original files, extracted records, source versions, and catalog labels together. The optional Reconciliation workspace answers purchasing questions when you map imports as orders, receipts, or sales. For everything else, leave the import as **reference** and use the catalog or Explore.

In the included example, the purchase order for Northline Supply lists **10 cases of SKU `00042`**. Each case holds 12 units. The warehouse receives 48, 36 and 12 units in three shipments. Once the buyer confirms that the warehouse code `W-42` refers to the same product, Omni shows **120 ordered − 96 received = 24 outstanding**. A different order line has a missing pack size, so its balance stays **Unknown**.

Omni is a working pilot. The local edition runs in your browser on one computer. The shared edition uses the same calculations and adds company accounts and source sharing. The example uses synthetic records. Validation against a real purchasing close and deployment on a production server are still pending. [Delivery status and roadmap](STATUS.md)

## New to Omni?

Start on the **Start here** screen. Open **Store inventory**, **My files**, or **Find information**. **Help & practice** explains the three-step count workflow. The [quick start](docs/OMNI-QUICK-START.md) and [Obsidian training canvas](docs/OMNI-TRAINING-FLOW.canvas) are optional training materials.

**Today's actions** shows inventory and file issues at a glance. The smart import assistant explains column matches and asks you to check changed layouts. In Store inventory, **View history** shows actual saved counts and changes for each item. [Store workflow guide](docs/STORE-WORKFLOW.md).

New practice business controls: an import quality review gate, read-only discrepancy detective, and cross-store balancing suggestions. [Business controls guide](docs/BUSINESS-CONTROLS.md).

The operations controls add approved product identities, reviewed inventory count reversals and an inventory movement ledger. [Operations controls](docs/OPERATIONS-CONTROLS.md). The local candidate also includes hardened request handling, access-key revocation checks and sampled security detection logs. [Security checklist](docs/SECURITY-HARDENING.md).

In **Find information**, use the data engineering tools to preview cleanup steps, compare table relationships and export a standalone SQL database. [Data engineering guide](docs/DATA-ENGINEERING.md).

The connected-recovery candidate adds an encrypted backup/restore workflow, scheduled approved reference feeds and read-only inventory forecasting. Start with the [connected recovery and planning guide](docs/CONNECTED-RECOVERY.md). This is still an offline synthetic pilot, not a production-qualified system.

**Convert business documents** (Find information) previews a selected imported table or text section, then downloads CSV, TSV, Excel, JSON, XML, Word, PDF or SQLite. Formats preserve supported reviewed values, not original styles, formulas, images or layout. See [converter guide and compatibility](docs/DOCUMENT-CONVERTER.md). The **Large CSV / JSON lab** is a separate local opt-in pilot for up to 500 MiB chunked CSV/JSON uploads, with checked replay/resume, background processing, cancel/retry and verified downloads; see [Large CSV / JSON lab](docs/LARGE-CSV-LAB.md). It is disabled by default and unavailable in shared mode.

## What you can do in each workspace

| Workspace | What you can do |
|---|---|
| **Reconciliation** | Ask about short, completed or unresolved orders. Filter PO lines by status, see ordered and received quantities, and select **Trace** to inspect the source rows, unit conversions and original files. Set the dates and warehouses expected for a close. |
| **Sources / Import catalog** | Import a file, assign a source type, collection and tags, and search or filter the catalog. Inspect parsed rows, download an original or prior version, or reimport a revised copy. A new name keeps same-named inputs separate. |
| **Explore** | Search across accessible documents and tables. Look up orders by PO, supplier, SKU, description or status, change the sort order, and save a text search for later. |
| **Cross-reference** | Inspect confirmed supplier SKU aliases and the evidence behind them. Open proposed matches for review. |
| **Exceptions** | Investigate conflicting event IDs, unmatched receipt lines, missing quantities or pack sizes, unavailable formula results and excluded rows. Preview the effect of a proposed SKU alias before confirming it. For a source-data error, correct the original file and reimport it. |
| **Reports** | Review the SKU summary, calculation definition, covered sources and warehouse gaps. Export an Excel workbook for review or JSON for the full evidence record. Save a snapshot before a refresh and compare its outstanding balances with today’s results. |

The question box recognizes a small set of purchasing questions. For a custom inspection log or another table outside the purchasing model, import it as **reference** and use search or **Group and summarize**. You can select two grouping fields, filter rows, count records, sum a numeric column and inspect the source locations behind each group. These features run without an external AI service.

## Track counts per store

Open **Store inventory**, add a store, and choose a count file. Preview the item codes and quantities, then save. Omni keeps store counts and their history in SQL behind the scenes. [Three-step store walkthrough and sample](docs/STORE-INVENTORY.md).

## What goes into the catalog

- **AWS Quick:** Download an authorized CSV or Excel export, or a supported Word/text-PDF document. Choose **AWS Quick export** as its source type. A PDF provides searchable pages for reference rather than imported line items. Omni can schedule importing an approved local CSV export once an authorized upstream process has delivered it. Omni does not connect directly to the AWS account or generate Quick exports on its own. [AWS Quick visual exports](https://docs.aws.amazon.com/quicksuite/latest/userguide/exporting-data.html)
- **Microsoft Excel:** Import an `.xlsx` workbook directly, select the sheet or range to use, and inspect other supported tables in the retained file. Omni does not need Excel installed or a Microsoft account to read that file. Legacy `.xls` is not supported.
- **SQL:** An administrator can bring in an approved read-only SQLite or PostgreSQL view as a CSV snapshot. The snapshot appears under **SQL snapshot** and retains source record keys; it is not a live mirror of the database. SQLite is exercised in the synthetic tests; live PostgreSQL qualification is separate. See [SQL snapshots](#approved-sql-snapshots).

**Import several files** queues up to 20 independent reference imports and reports the result for each. Repeating identical bytes is a no-op; a different file with the same name is not overwritten. Use the single-file flow for explicit mapping or replacement.

Use **Collection** for a workstream (for example, Receiving or Monthly Close), and **Tags** for flexible labels (for example, October and East). Catalog labels/options are private to each workspace user and don't change file history. Only currently accessible sources appear. Reimport under the same name to publish a version, or enter a different name in the import dialog to keep sources side by side. **Version history** lists up to 100 stored revisions, including the active version, and lets you download the original bytes. This is a versioned import workspace, not an unbounded data warehouse.

## Open the local edition

On Windows, open **Start Omni.cmd**. The launcher uses the installed Python interpreter to create a private environment in LocalAppData, installs the pinned dependencies on first use and opens your browser. Keep its console open while working. The local database lives in `~/.omni/workspace.sqlite3`. It persists across restarts. Starting another instance on the same port fails before rotating the access key.

On macOS or Linux, run these commands from this directory using Python 3.11 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open **My files** and select **Load example workspace** in an empty training workspace, or choose **Import a file** for your own files. To keep a pilot period separate from the demonstration, start with `python app.py --db /path/to/pilot.sqlite3`. A local workspace trusts the operating-system account running it.

## Reproduce the acceptance result

1. The [answer sheet](examples/ANSWER-KEY.md) defines the synthetic December close. The sample command imports the same three files supplied under `examples/`. For a manual import, choose **orders**, **receipts**, and **sales** respectively, accept the matching column names, and confirm full East-warehouse coverage on the receiving file.
2. Open **Exceptions**. Preview the W-42 alias. The receiving note identifies supplier product 00042. Check the preview, then confirm it. A confirmation belongs to the current user, supplier and supporting source versions.
3. Open **Reconciliation**, ask “Which purchase orders are still short?”, and trace PO-1048 line 10. Ten cases at 12 each give 120 ordered. Receipt lines of 48, 36 and 12 give 96 received. The balance is 24 units. The missing pack size on line 20 leaves its balance unknown.
4. Open **Reports** to see quantities by SKU, download the workbook or evidence JSON, or save a snapshot before refreshing. Reimporting unchanged content with unchanged import settings preserves its version. A changed selection, coverage statement or file modification timestamp creates a new version. Reconfirm an alias when its supporting versions change.

## AWS Quick file-export pilot

Use an authorized export of the actual period. For Quick Sight, export a line-level table visual with transaction-line keys. The export inherits the visible fields and filters. Record the dates, warehouses, filters and expected coverage in the import dialog. For a multi-warehouse close, select **Set close scope** on Reconciliation, enter inclusive dates and name every expected warehouse. At receipt import, enter the dates and warehouse names only if the export covers all receipts for that scope. Omni combines matching declarations across your authorized receipt files, checks mapped warehouse values and lists missing or incompatible evidence. For coverage, select the full export with its header first and map a warehouse column on multi-warehouse exports. A warehouse with no rows in a multi-warehouse export stays missing. To declare zero receipts, import a full header-only export scoped to that one warehouse and the full close period. **Reports** and the Excel **Warehouse evidence** tab show the status and source version for each warehouse; conflicting declarations leave final balances unknown. These dates describe export coverage. They do not filter transactions or orders. In a legacy workspace using only the single-file completeness checkbox, the confirmed file must cover **all** expected orders in the analysis. For partial coverage, Omni can show observed receipts and leaves the final balance unknown. Generated Quick documents are accepted as downloaded files, with the fidelity in the table below. Verify their contents against the business records before treating them as orders. [AWS Quick Sight export documentation](https://docs.aws.amazon.com/quicksuite/latest/userguide/exporting-data.html) · [AWS Quick document downloads](https://docs.aws.amazon.com/quick/latest/userguide/document-and-visual-creation.html)

Use the owner's closing reconciliation as the comparison. Record the number of independently checked lines, exact agreements, unresolved matches, material differences with their evidence, minutes spent, input rows and elapsed import time. The example is synthetic and supplies no business accuracy or time-savings estimate. For repeatable grouping, use **Save analysis** in **Group and summarize**, then rerun it from **Explore → Saved analyses**. Omni recalculates from the current authorized source revision; changed columns and failed refreshes block a rerun. Use the [two synthetic close drills and offline comparator](examples/pilot/README.md) to practice; see the [completion guide](COMPLETION-GUIDE.md) for buyer sign-off.

## Source capabilities

| Input | What Omni retains | Calculation and refresh |
|---|---|---|
| UTF-8 CSV and TSV | Original bytes, populated rows, fields and physical ending line numbers | Map headers and a range. Manual versioned reimport. |
| Flat JSON and XML | Original bytes, scalar fields and record ordinals | Map an array of JSON objects or flat XML records. Nested fields and empty exports are unsupported; use a header-only CSV for zero receipts. [Examples](docs/STRUCTURED-IMPORT.md) |
| XLSX | Original workbook, worksheets, row ranges, values, formula text and stored results | One selected table per source. Hidden rows, exact total labels and SUBTOTAL formulas are excluded. Unavailable formula results enter review. Macros are rejected and external links are never refreshed. |
| DOCX | Original document, body paragraphs, table cells and logical row references | Map a selected table like an order sheet. References identify Word structure. Printed pagination, nested tables and layout reconstruction have limited coverage. |
| Text PDF | Original PDF, extracted page text and page references | Searchable reference evidence. Verify quantities manually. OCR and automatic PDF line-item reconstruction are pending. |
| SQLite and PostgreSQL views | Selected view, stable record key, extraction timestamp, CSV snapshot and original values in the snapshot | Operator-run snapshot refresh. SQLite integration tested locally. PostgreSQL requires the optional psycopg driver and a configured read-only database account. |
| Google, Microsoft, Amazon and other systems | Supported portable exports | Uploaded copies use Omni ownership and sharing. Native file pickers, provider ACL synchronization, live change feeds and automatic refresh remain open work. |

All files are snapshots. The imported file's last-modified date, when supplied by the browser, describes that copy. Source-system freshness must come from the business export. A local SQL owner must explicitly remove an imported snapshot when its underlying grant or source is withdrawn. The approved-feed runner can schedule reference snapshots from an explicitly configured local export or SQLite view; those snapshots are not live physical counts. Additional source formats and industry integrations remain subject to pilot demand.

## Map your own files

Your column names can differ from Omni’s. During import, select a record type and map the columns that carry these values.

| Record type | Required fields | Example or detail |
|---|---|---|
| **Orders** | Supplier, PO, line, SKU, quantity, unit | For an order in cases, also map **pack** to the number of individual units per case. |
| **Receipts** | Supplier, PO, line, SKU, event, quantity, unit | **Event** identifies one receipt line. Separate partial shipments have separate IDs. Map **warehouse** to check rows against the declared warehouse list. Use **kind** for a supplier return. |
| **Sales** | Supplier, SKU, event, kind, quantity, unit | Use **sale** or **customer return** as the kind. Copies of the same transaction line should carry the same event ID and accounting values. |
| **Reference** | No business-field mappings required | Keep a price list, inspection log or document available for searches and evidence lookup. |

Choose the header and ending row from the populated rows shown in the preview. Keep identifiers such as `00042` intact. For an Excel workbook, select the sheet and detail range you intend to analyze. The pilot accepts uploaded source files up to **10 MiB** and supports up to **40 active sources per company**.

## How to read a balance

| Status | Meaning |
|---|---|
| **Short** | Ordered units exceed net received units. The positive balance is the quantity still due. |
| **Complete** | The quantities match and receipt coverage is sufficient. The balance is zero. |
| **Over** | Net received units exceed ordered units. A negative balance shows the overage. |
| **Review** | Omni needs more evidence to determine the balance. Check the line’s trace, receipt coverage and exceptions. |

**Outstanding units = ordered units − (received units − units returned to the supplier).** An observed receipt quantity can still be useful when the final balance is unknown. Sales and customer returns are reported separately. In the sample, two rows support the same 18-unit sale, and a separate row records a two-unit customer return. The 24-unit PO shortage stays the same.

## Matching and source selection

Orders use supplier, PO and PO line. Receipts also require a matching canonical SKU and stable receipt-line event ID. Sales use supplier and a stable sale-line event ID. Within each role, the event identifier must identify a single line across all imported systems. If a supplier reuses invoice numbers, create a stable composite line identifier in its approved export or database view. Collisions with different values enter review. Identical corroborating lines count once. Sales never reduce unreceived PO quantities. A supplier return reduces received units. A customer return appears in the sales summary.

Quantities use decimal arithmetic and case conversions use the pack size on the approved source row. Fix a missing pack size by correcting the source and publishing a new version. The pilot does not infer a pack size. In the source explorer, “Group and summarize” operates on the selected populated range. It supports two grouping columns, row counts, exact sums and a row text filter. Each result lists its source locations. Workbooks with nonstandard subtotal conventions require the importer to select detail-only rows before using the result.

## Shared server pilot

Run a single application host on a private encrypted volume with restricted OS access. The application binds to loopback. Terminate HTTPS at a reverse proxy and preserve the public Host header. Use an administrator-controlled isolated/rootless container runtime for parsing. Users cannot submit SQL, connector manifests, parser flags or image names to the web server.

```sh
docker build -f Dockerfile.parser -t omni-parser:1 .
python app.py --db /private/omni/team.sqlite3 --issue-key Acme buyer
python app.py --db /private/omni/team.sqlite3 --issue-key Acme receiving
python app.py --db /private/omni/team.sqlite3 --shared-origin https://omni.example.com
```

Issue each key through a private administrative channel. A key grants that user's session access until rotated. Reissuing the company/user key revokes its predecessor. Only its hash is stored. Shared parser jobs have no network, mounts or credentials and use a read-only filesystem, resource limits and an unprivileged UID. Missing isolation causes shared imports to fail. Local parsing uses a subprocess, clean environment, time and file limits, and Python network restrictions. It retains the local user's OS privileges. Use shared-mode isolation for untrusted external uploads. External AI is absent from these workflows.

The owner grants read access from **Sources → Manage**. The recipient selects the offered source before it affects their calculations. Revocation is evaluated server-side for joins, raw records, previews, original-file download, reports, snapshots and exports. The browser retains what it has already displayed. A previously downloaded file remains with the recipient. Grants include historical versions of that source while active.

## Approved SQL snapshots

For recurring snapshots, see [scheduled read-only refresh](docs/SQL-REFRESH.md). Its operator config and last-run status stay outside GitHub. No refresh job runs until an administrator configures a schedule.

An operator places a JSON manifest on the server and runs `python sql_snapshot.py manifest.json --db /private/omni/team.sqlite3`. The owner must already exist in Omni. The source connection opens a preselected view in a read-only transaction with time and row limits. Rows must have unique non-null keys. The first-party snapshot is a CSV representation. Database-native types and SQL NULL need application-specific mappings where an empty string has business significance.

```json
{
  "driver": "sqlite", "database": "/approved/warehouse.sqlite3",
  "view": "approved_receiving_lines", "key": "receipt_line_id",
  "company": "Acme", "owner": "receiving", "snapshot": "east-receipts.csv",
  "role": "receipts", "coverage": "December close, East warehouse only",
  "complete": false,
  "columns": {"supplier":"supplier","po":"po","line":"line","sku":"sku",
              "quantity":"quantity","unit":"unit","event":"receipt_line_id"}
}
```

SQL receipt manifests can include a `receipt_scope` object with ISO `start` and `end` dates and a `warehouses` list.

For PostgreSQL install `psycopg[binary]` in the operator environment, set `driver` to `postgresql`, replace `database` with a libpq `service` name, and provide `schema` if needed. Keep credentials in the operator's protected libpq configuration. Grant SELECT only on approved views.

## Storage, recovery and release checks

SQLite transactions publish originals, parsed data and version metadata together. The workspace caps stored source revisions at 48 MiB per company. Originals and extracted revisions are retained until source deletion. Deletion also removes grants, dependent saved reports and alias confirmations. The five newest report snapshots per user are retained. Audit records retain the actor, action, source ID and time. There is no external search index or server response cache. Deletion is logical and SQLite pages, WAL files, exported copies and existing backups have separate lifetimes.

Use SQLite's online backup API for an active database. Store backups on encrypted storage with an owner-defined expiry. Restore into a separate directory before switching traffic. The included restore test verifies totals, revocation and audit history. Shared production release still needs a host-specific TLS, key-handling, backup-retention and restore exercise. Local SQLite storage is plaintext at the application layer. OS volume encryption and service account permissions must be provided by the deployment.

Run `python -m unittest discover -s tests -v` from this directory. Tests cover the fixture, permissions, saved-report revocation, failed and repeated imports, conflicts, file types, literal-cell spreadsheet export, pivots, approved SQLite views and backup restoration. CI configuration includes Windows, macOS, Linux and the Linux parser image. All 13 tests passed on Windows and in a Linux container. The three-file and access/restore cases also passed with the shared Docker worker. macOS verification remains pending. Production SSO, recurring refresh, native cloud permissions, OCR, PDF table extraction, broader connectors and a measured live business close remain later milestones.

