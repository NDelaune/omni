# 10 MiB upload benchmark

**Passed:** an exact 10,485,760-byte (10 MiB) synthetic CSV and a 9,490,488-byte multisheet XLSX were imported using the real local HTTP application boundary, and their original bytes remained intact.

Windows 11, Python 3.13.17. Single controlled run; times exclude file generation, server startup and independent output readback. No business data.

| Fixture / action | Result | Seconds |
|---|---|---:|
| Exact 10 MiB CSV, manual preview | 10,000 data rows | 0.292 |
| Exact 10 MiB CSV, manual import | Stored original exact | 0.435 |
| Exact 10 MiB CSV, batch import | Stored original exact | 0.415 |
| 1,000 selected CSV rows to XLSX, preview + download | Exact cell readback | 0.353 |
| 9.49 MB XLSX, five sheets | Imported original exact | 0.839 |
| One full 1,000-row sheet to XLSX | Exact cell readback | 0.364 |

Both manual and batch imports rejected a 10 MiB plus one byte upload. Prior source version and bytes were preserved. The CSV's full long-text selection was intentionally refused at the existing 2 MiB selected-text limit; the successful selected 1,000 rows retained full values and leading zeros. The large XLSX import used a valid uncompressed Office ZIP package; conversion selected a complete sheet and explicitly disclosed the other four sheets.

## Limits retained

- 10 MiB raw upload, 14 MiB encoded HTTP JSON body.
- 5 MiB generated file and approved SQL/feed snapshot caps.
- 10,000 selected data rows, 64 columns, 50,000 cells including headers, 2 MiB selected text; lower DOCX/PDF target limits.
- Existing 24 MiB expanded Office archive limit, 20 MiB parsed evidence, parser time and concurrency guards, and per-company storage quota.

No large-file concurrency or hosted proxy performance was qualified. The benchmark is not proof that every file under 10 MiB can be fully converted: contents and independent security/complexity limits still matter.
