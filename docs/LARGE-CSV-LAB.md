# Large CSV / JSON upload lab (local opt-in)

This is the first integrated streaming milestone, **not a production release or unrestricted file-size increase**. The ordinary 10 MiB importer and existing converter limits remain unchanged. For synthetic-data testing only, launch the review candidate with:

    python app.py --db path/to/new-practice.sqlite3 --large-file-pilot

The flag is deliberately off by default and cannot be combined with shared mode. Choose **My files > Large CSV / JSON lab**, select a named UTF-8 CSV or flat JSON array file up to 100 MiB, and start a new upload. The browser reads 2 MiB slices, checks SHA-256 per chunk and sends them sequentially. Pause or close and reopen the page, select the same file and click Resume same file; the prior chunks are replayed and verified before more data is accepted. A different file or wrong chunk order is refused. After all bytes arrive, explicitly select Process verified upload. Refresh jobs or watch the status. Completed jobs offer verified Excel, SQLite and JSON downloads, independent of ordinary inventory/catalog storage. Discard an inactive synthetic job to reclaim space; two retained lab jobs per workspace and one running/queued job at a time are permitted.

The worker assembles the checked chunks on disk, verifies each digest, stages the CSV or JSON in bounded chunks and converts it using 1,000-row SQLite transactions and a write-only XLSX workbook. It checks every row digest, workbook contents, SQLite integrity, JSON readback and output SHA-256. Downloads recheck the caller and output integrity and stream server-side. The browser uses a bounded output blob for its native download; native gigabyte-sized client streaming remains to be qualified. The pilot caps physical rows, cells, output size and disk usage; supported content is an ordinary single-line-record CSV with simple unique headers and literal text values, or a flat JSON array of objects with exactly the same unique fields in each record. JSON values are normalized to text: numbers preserve their lexical representation, booleans become lowercase text, null becomes blank, and strings preserve their content. Output JSON contains text values, not the original JSON types. Nested values, duplicate keys, inconsistent fields, malformed input and empty arrays are rejected. The lab remains capped at 250,000 rows, 64 columns, one million cells, and 8 KiB per cell. No arbitrary document/PDF/XLSX input or executable SQL in the large-file lab.

The job store is separate beside the workspace database, with account ownership scoped by tenant and user. Revoked accounts cannot use endpoints. Chunks are committed individually; uploads can resume after an HTTP/server interruption. A queued job can be explicitly restarted; a processing worker continues independently if the server restarts. Worker failure is recorded without raw file data, and failed jobs have no downloadable output. A killed running worker can leave its state unresolved: administrator review and safe cleanup are required before retrying. Automatic interrupted-conversion checkpoint recovery, encryption of the disk/job files, expiry cleanup, distributed workers and real multi-user load remain unqualified. Protect the actual workspace and temporary storage with OS encryption and restricted ACLs before handling business records. Running authorization is checked on API access; processing may complete locally after a key is revoked but results cannot be accessed with the revoked key. Recovery backups of the ordinary Omni database do not contain these lab jobs. Do not put lab folders or source/output files on GitHub.

## Controlled 100 MiB HTTP acceptance

One Windows run, synthetic 104,857,600 bytes / 100,000 rows / 4 columns, 400,000 values:

| Check | Result |
|---|---|
| Authenticated upload including intentional server restart, replay and resume | 3.652 s |
| Asynchronous conversion through verified completion | 12.365 s |
| Streamed downloads of both verified outputs | 0.212 s |
| Excel and SQLite independent readback against source digest | 400,000 values matched |
| Cross-tenant upload, worker, download and discard operations | Rejected |
| 100 MiB plus one byte declared size | Rejected |
| Source SHA-256 and cleanup | Unchanged; temporary job discarded |

The actual browser interface also accepted a 3,147,026-byte, 3,000-row fictional CSV in two checked chunks, showed verified completion after background conversion, retained the job after reopening, and produced an Excel download whose 3,000 rows matched exactly. The full 100 MiB path was tested through the running authenticated HTTP API, not through the file chooser. Times measured locally with fictional repetitive data, not representative workload or networking guarantees. This confirms authenticated local HTTP streaming, not a public hosted deployment. Regular 10 MiB uploads are unaffected. The next milestones are protected storage and resumable conversion recovery before larger benchmarks.

## Controlled 100 MiB JSON HTTP acceptance

One Windows run, synthetic 104,857,600 bytes / 100,000 rows / 4 columns, 400,000 values:

| Check | Result |
|---|---|
| Authenticated chunk upload | 2.281 s |
| Background conversion and verification | 13.238 s |
| Download all three verified outputs | 0.439 s |
| Independent Excel, SQLite and JSON readback | All 400,000 text values matched in each |
| Source integrity and cross-tenant download | Original unchanged; outsider denied |

The actual browser separately uploaded a 3,147,003-byte fictional JSON file in two chunks, displayed 3,000 verified rows, and downloaded JSON. Independent readback matched all 12,000 values. The full-sized JSON test was via authenticated HTTP, not the browser file chooser. Output JSON was 105,057,600 bytes. No live business data or hosted deployment was tested. These are single-machine synthetic measurements, not performance guarantees.
