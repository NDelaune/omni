# Large CSV / JSON upload lab (local opt-in)

This is a local streaming milestone, **not a production release or unrestricted file-size increase**. The ordinary 10 MiB importer and existing converter limits remain unchanged. For synthetic-data testing only, launch the review candidate with:

    python app.py --db path/to/new-practice.sqlite3 --large-file-pilot

The flag is deliberately off by default and cannot be combined with shared mode. Choose **My files > Large CSV / JSON lab**, select a named UTF-8 CSV or flat JSON array file up to 500 MiB, and start a new upload. The browser reads 2 MiB slices, checks SHA-256 per chunk and sends them sequentially. Pause or close and reopen the page, select the same file and click Resume same file; the prior chunks are replayed and verified before more data is accepted. A different file or wrong chunk order is refused. After all bytes arrive, explicitly select Process verified upload. Refresh jobs or watch the status. Completed jobs offer verified Excel, SQLite and JSON downloads, independent of ordinary inventory/catalog storage. Discard an inactive synthetic job to reclaim space; two retained lab jobs per workspace and one running/queued/cancelling job at a time are permitted. Each account may retain at most 600 MiB in declared upload sizes. The admission check conservatively budgets up to 14 GiB of free disk space per full-size active job, including scratch space, and the worker checks free space during processing. Admission checks are not OS-level disk reservations or isolation.

The worker assembles the checked chunks on disk, verifies each digest, stages the CSV or JSON in bounded chunks and converts it using 1,000-row SQLite transactions and a write-only XLSX workbook. It checks every row digest, workbook contents, SQLite integrity, JSON readback and output SHA-256. Downloads recheck the caller and output integrity and stream server-side. Compatible browsers offer direct streamed save to a selected local file; otherwise Omni offers an explicitly acknowledged Blob download (which can buffer the output in browser memory). The pilot caps physical rows, cells, output size and disk usage; supported content is an ordinary single-line-record CSV with simple unique headers and literal text values, or a flat JSON array of objects with exactly the same unique fields in each record. JSON values are normalized to text: numbers preserve their lexical representation, booleans become lowercase text, null becomes blank, and strings preserve their content. Output JSON contains text values, not the original JSON types. Nested values, duplicate keys, inconsistent fields, malformed input and empty arrays are rejected. The lab remains capped at 1,100,000 data rows, 64 columns, five million cells including headers, 8 KiB per cell, and 64 KiB per record. The worker repeats the header on each additional sheet when a sheet reaches 1,048,575 data rows; workbook, SQLite, JSON and temporary XML output caps remain independently enforced. No arbitrary document/PDF/XLSX input or executable SQL in the large-file lab.

The job store is separate beside the workspace database, with account ownership scoped by tenant and user. Revoked accounts cannot use endpoints. Chunks are committed individually; uploads can resume after an HTTP/server interruption. A queued job can be explicitly restarted; a processing worker continues independently if the server restarts. Worker failure is recorded without raw file data, and failed jobs have no downloadable output. Cancel an active upload/job to retain checked chunks; a running conversion stops cooperatively at its next checkpoint. Retry an inactive failed/cancelled job using the same retained upload. A partial upload returns to uploading and requires choosing the same file; a complete upload reruns conversion from the beginning. Progress shows the current processing phase and rows handled in that phase. A completed conversion receipt includes the record count, sheet count, value digest, original file SHA-256 and SHA-256 for each verified output. A forcibly killed or hung running worker can leave its state unresolved: administrator review and safe cleanup are required before retrying. Cancellation is not an immediate process kill, and a large compression or integrity-check step can delay cancellation. Automatic interrupted-conversion checkpoint recovery, encryption of the disk/job files, expiry cleanup, distributed workers and real multi-user load remain unqualified. Protect the actual workspace and temporary storage with OS encryption and restricted ACLs before handling business records. Running authorization is checked on API access; processing may complete locally after a key is revoked but results cannot be accessed with the revoked key. Recovery backups of the ordinary Omni database do not contain these lab jobs. Do not put lab folders or source/output files on GitHub.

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

The actual browser interface also accepted a 3,147,026-byte, 3,000-row fictional CSV in two checked chunks, showed verified completion after background conversion, retained the job after reopening, and produced an Excel download whose 3,000 rows matched exactly. The full 100 MiB path was tested through the running authenticated HTTP API, not through the file chooser. Times measured locally with fictional repetitive data, not representative workload or networking guarantees. This confirms authenticated local HTTP streaming, not a public hosted deployment. Regular 10 MiB uploads are unaffected. Protected storage and resumable conversion recovery remain separate acceptance gates.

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

## Controlled 500 MiB CSV and JSON acceptance (December 24, 2026)

Both original 100 MiB baselines passed before enlarging the opt-in laboratory. For the 500 MiB benchmark, two sequential fictional inputs were generated, each exactly 524,288,000 bytes, with 100,000 records, four columns and 400,000 scalar text values. Deterministic pseudo-random note text avoided unrealistically tiny compressed workbooks. Each input was uploaded in 250 checked 2 MiB chunks, with the local HTTP server deliberately restarted after chunk 123. Replaying the identical last acknowledged chunk was idempotent; a mismatched replay was rejected.

| Measurement | CSV | Flat JSON |
|---|---:|---:|
| Upload including restart and rate pacing | 12.700 s | 12.661 s |
| Background conversion and worker verification | 43.706 s | 37.584 s |
| Three streamed downloads, summed | 2.083 s | 2.124 s |
| Independent Excel readback | 8.340 s | 8.240 s |
| Independent SQLite readback | 2.457 s | 2.458 s |
| Independent JSON readback | 2.424 s | 2.366 s |
| Excel output size | 396,872,138 bytes | 394,007,500 bytes |
| SQLite output size | 546,480,128 bytes | 546,480,128 bytes |
| JSON output size | 528,087,984 bytes | 524,288,000 bytes |

All 400,000 values in every output matched the independent record digest and leading-zero identities (2,400,000 values checked across the six downloads). Original and download SHA-256 digests matched; malformed CSV, duplicate-field JSON, oversize declaration (500 MiB + 1 byte), invalid chunk digest, mismatched replay, same-tenant peer and a different tenant were denied. Each format encountered one one-second quota backoff. Generated scratch data and jobs were removed.

Observed combined server-launcher and descendant working-set peak was **131.84 MiB**, sampled twice per second; independent client peak was 78.69 MiB. Sampled peak logical scratch-file bytes were 3,585,780,062 (~3.34 GiB including original, chunks and temporary/output files; hard links can be counted twice). The Windows virtual-environment launcher may spawn the actual server as a child, so the descendant process peak is not worker-only. These are one Windows local-run measurements, not guaranteed industry throughput or exact physical allocation.

Full-size acceptance used the authenticated HTTP path. A separate actual Edge walkthrough uploaded a 2.7 MiB fictional CSV across two chunks, cancelled the fully uploaded job, retried the retained input, displayed the receipt, and downloaded Excel. Independent readback matched all 3,000 rows/9,000 values; the compact dialog had no horizontal overflow. The direct browser file-save stream was exercised with JavaScript Web Streams and a mocked picker, including a truncated stream that aborts without replacing a previously saved file. The actual headless browser used the Blob fallback, not the native file picker.

The real Excel boundary test independently verified 1,048,576 single-column fictional records across Excel, SQLite and JSON. Excel split after 1,048,575 data rows plus the header; sheet two contained the repeated header and final record. The opt-in slow test ran in 67.387 seconds including synthetic generation, all three outputs and independent readback. It is a separate row-limit test, not the 500 MiB size benchmark.

Reproduce this benchmark from the reviewed source (use an isolated directory with at least 16 GiB free, outside the repo):

    python scripts/benchmark_large_500.py --scratch-parent path/to/practice --report path/to/new-benchmark.json

Machine-readable evidence: [HTTP-500MIB-RESULTS.json](HTTP-500MIB-RESULTS.json). The regular 10 MiB importer, 10,000-row converter, and shared-mode opt-in restriction remain unchanged. The pilot still needs OS-protected storage, production security assessment, live user acceptance and actual full-size browser qualification. Retry starts conversion again from the verified chunks, not an automatic checkpoint inside a partially completed conversion. No real business data was used.

Final Windows regression: 175 tests discovered, 174 passed in the normal run and the one intentionally skipped real sheet-boundary test passed separately. Six existing dashboard scenarios plus extended large-job and direct-save scenarios passed. Numbered map verification and the independent clean synthetic 3,000-row import/restart/rollback acceptance passed. The dependency-complete Python 3.13 test environment was used for the whole suite; the size benchmark used the existing Windows Python 3.15 streaming runtime.
