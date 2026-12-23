# Converter benchmark: 10,000 rows

One controlled run on Windows 11, Python 3.13.17, using an experimental row-cap increase with other converter safety caps unchanged. Fictional dataset: 10,000 rows, four columns, 40,004 cells including headers; input XLSX 211,686 bytes. Each output was produced through a real authenticated localhost preview and download and independently reopened to compare every selected value. Leading-zero SKUs retained. No live business records were used.

| Source | Output | Preview (s) | Download (s) | Total (s) | Output bytes |
|---|---|---:|---:|---:|---:|
| xlsx | csv | 0.083 | 0.065 | 0.147 | 462,343 |
| xlsx | tsv | 0.071 | 0.092 | 0.164 | 462,343 |
| xlsx | xlsx | 1.273 | 1.370 | 2.643 | 219,373 |
| xlsx | json | 0.069 | 0.097 | 0.166 | 1,122,309 |
| xlsx | xml | 0.236 | 0.189 | 0.425 | 1,162,365 |
| xlsx | sqlite | 0.057 | 0.071 | 0.128 | 446,464 |
| sqlite view | xlsx | 1.292 | 1.349 | 2.641 | 219,372 |

Initial XLSX import: 1.135 seconds; approved SQLite view snapshot import: 0.371 seconds. Timings exclude input generation, server startup and independent output readback. They measure one synthetic run, not a guarantee or average across datasets.

All seven conversions preserved 10,000 rows and all 40,000 data values. The original spreadsheet bytes and SQLite source digest stayed unchanged. 10,001 selected rows were rejected. Word rejected 10,000 rows because its table limit remains 500 rows; PDF rejected the test because it would exceed 200 pages. The five-MiB import/export limits, 64-column limit, 50,000-cell limit, two-MiB selected text limit and format-specific constraints remain. A wider or text-heavy file may fit fewer rows. Separate transform studio remains capped at 5,000 data rows. Memory peak, sustained concurrent load, real business workloads and macOS are not qualified.

The previous eight-input/eight-output matrix covers compatible small synthetic data. The separate large benchmark exercised spreadsheet -> CSV, TSV, Excel, JSON, XML, SQLite and approved SQLite view -> Excel.
