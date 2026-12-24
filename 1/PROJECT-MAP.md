# Folder 1 — Omni master project map

**133 active numbered files**. Labels begin at 0001 and are stable; they are references, not renamed files.
Read this first before modifying the application. The authoritative machine-readable index is [FILE-INDEX.json](FILE-INDEX.json).

## Start here

Omni is a local-first business import, inventory, reconciliation and data-engineering workspace. Follow the existing module boundaries, protect actual business data, and test with synthetic inputs. Current release acceptance limits are in STATUS.md and docs/SECURITY-HARDENING.md.

| Need to work on | Start with these numbered files |
|---|---|
| Start or run the software | **0004** [`README.md`](../README.md); **0033** [`Start Omni.cmd`](../Start%20Omni.cmd); **0005** [`app.py`](../app.py); **0006** [`store.py`](../store.py) |
| Dashboard / visual UI | **0007** [`static/index.html`](../static/index.html); **0008** [`static/app.js`](../static/app.js); **0009** [`static/style.css`](../static/style.css); **0067** [`tests/test_daily_dashboard.cjs`](../tests/test_daily_dashboard.cjs) |
| Import and clean data | **0010** [`extract.py`](../extract.py); **0018** [`batch_import.py`](../batch_import.py); **0016** [`transform_studio.py`](../transform_studio.py); **0092** [`tests/test_transform_studio.py`](../tests/test_transform_studio.py) |
| Relate and export SQL | **0015** [`data_relationships.py`](../data_relationships.py); **0014** [`database_export.py`](../database_export.py); **0068** [`tests/test_data_engineering_pipeline.py`](../tests/test_data_engineering_pipeline.py); **0036** [`docs/DATA-ENGINEERING.md`](../docs/DATA-ENGINEERING.md) |
| Convert business documents | **0120** [`document_converter.py`](../document_converter.py); **0121** [`docs/DOCUMENT-CONVERTER.md`](../docs/DOCUMENT-CONVERTER.md); **0123** [`tests/test_document_converter.py`](../tests/test_document_converter.py); **0122** [`scripts/verify_conversion_matrix.py`](../scripts/verify_conversion_matrix.py) |
| Large CSV / JSON streaming pilot | **0127** [`large_file_jobs.py`](../large_file_jobs.py); **0129** [`scripts/large_file_pilot.py`](../scripts/large_file_pilot.py); **0128** [`docs/LARGE-CSV-LAB.md`](../docs/LARGE-CSV-LAB.md); **0130** [`tests/test_large_file_jobs.py`](../tests/test_large_file_jobs.py); **0132** [`tests/test_large_file_engine_500.py`](../tests/test_large_file_engine_500.py); **0131** [`scripts/benchmark_large_500.py`](../scripts/benchmark_large_500.py) |
| Inventory and stock review | **0012** [`inventory.py`](../inventory.py); **0027** [`stock_review.py`](../stock_review.py); **0026** [`stock_balance.py`](../stock_balance.py); **0022** [`inventory_mappings.py`](../inventory_mappings.py) |
| Product codes and corrections | **0021** [`inventory_identity.py`](../inventory_identity.py); **0019** [`inventory_correction.py`](../inventory_correction.py); **0023** [`inventory_movement.py`](../inventory_movement.py); **0020** [`inventory_discrepancy.py`](../inventory_discrepancy.py) |
| Purchasing reconciliation | **0011** [`engine.py`](../engine.py); **0024** [`pilot_compare.py`](../pilot_compare.py); **0017** [`analysis_tools.py`](../analysis_tools.py); **0096** [`examples/ANSWER-KEY.md`](../examples/ANSWER-KEY.md) |
| Security and access | **0013** [`security_controls.py`](../security_controls.py); **0006** [`store.py`](../store.py); **0050** [`docs/SECURITY-HARDENING.md`](../docs/SECURITY-HARDENING.md); **0085** [`tests/test_security_controls.py`](../tests/test_security_controls.py) |
| Backup and release | **0114** [`scripts/encrypted_backup.py`](../scripts/encrypted_backup.py); **0115** [`scripts/storage_readiness.py`](../scripts/storage_readiness.py); **0063** [`scripts/workspace_backup.py`](../scripts/workspace_backup.py); **0059** [`scripts/package_release.py`](../scripts/package_release.py); **0110** [`docs/ENCRYPTED-RECOVERY.md`](../docs/ENCRYPTED-RECOVERY.md) |
| Scheduled feed integration | **0113** [`scripts/approved_feed_runner.py`](../scripts/approved_feed_runner.py); **0025** [`sql_snapshot.py`](../sql_snapshot.py); **0060** [`scripts/sql_refresh_runner.py`](../scripts/sql_refresh_runner.py); **0112** [`docs/LIVE-DATA-INTEGRATION.md`](../docs/LIVE-DATA-INTEGRATION.md) |
| Inventory forecast | **0108** [`inventory_forecast.py`](../inventory_forecast.py); **0023** [`inventory_movement.py`](../inventory_movement.py); **0027** [`stock_review.py`](../stock_review.py); **0111** [`docs/INVENTORY-FORECAST.md`](../docs/INVENTORY-FORECAST.md) |
| Acceptance and next steps | **0034** [`COMPLETION-GUIDE.md`](../COMPLETION-GUIDE.md); **0058** [`STATUS.md`](../STATUS.md); **0047** [`docs/OPERATIONS-CONTROLS.md`](../docs/OPERATIONS-CONTROLS.md) |

## Full numbered directory

Each entry shows its exact repository-relative location and responsibility. **Repo only** files are intentionally excluded from the packaged candidate. Test and synthetic fixtures remain clearly marked.

| Label | File location | Purpose | Category | Packaging |
|---:|---|---|---|---|
| 0001 | [`1/PROJECT-MAP.md`](../1/PROJECT-MAP.md) | Start here: master file map, workflow routes, stable numbered labels. | Project directory | Release |
| 0002 | [`1/FILE-INDEX.json`](../1/FILE-INDEX.json) | Machine-readable ID-to-path registry; preserves retired labels. | Project directory | Release |
| 0003 | [`AGENTS.md`](../AGENTS.md) | Repository-specific working guidance for humans and coding agents. | Project directory | Release |
| 0004 | [`README.md`](../README.md) | Overview, installation, user-facing features, and documentation links. | Documentation | Release |
| 0005 | [`app.py`](../app.py) | WSGI server, authenticated routes, access, imports and local/shared startup. | Application code | Release |
| 0006 | [`store.py`](../store.py) | SQLite schema, account keys, access checks, source versions, audit and snapshots. | Application code | Release |
| 0007 | [`static/index.html`](../static/index.html) | Browser shell, navigation, status and dialog containers. | Browser interface | Release |
| 0008 | [`static/app.js`](../static/app.js) | All beginner-friendly screens, forms, request handling and dashboard rendering. | Browser interface | Release |
| 0009 | [`static/style.css`](../static/style.css) | Layout, responsive styling, accessibility and visual design. | Browser interface | Release |
| 0010 | [`extract.py`](../extract.py) | Bounded extraction of spreadsheets, CSV, documents and structured records. | Application code | Release |
| 0011 | [`engine.py`](../engine.py) | Deterministic purchasing reconciliation, normalization and evidence calculations. | Application code | Release |
| 0012 | [`inventory.py`](../inventory.py) | Store identity, access, count previews, saved inventory and history. | Application code | Release |
| 0013 | [`security_controls.py`](../security_controls.py) | Strict request parsing, bounded quotas, authorization boundary, response headers and sampled detections. | Application code | Release |
| 0014 | [`database_export.py`](../database_export.py) | Preview and build portable SQLite tables with types and validated primary/foreign keys. | Application code | Release |
| 0015 | [`data_relationships.py`](../data_relationships.py) | Read-only exact-key table relationship preview and mismatch diagnostics. | Application code | Release |
| 0016 | [`transform_studio.py`](../transform_studio.py) | Preview and save new literal-text XLSX datasets with transformation provenance. | Application code | Release |
| 0017 | [`analysis_tools.py`](../analysis_tools.py) | Grouping, summaries, exact decimals and literal-cell Excel export. | Application code | Release |
| 0018 | [`batch_import.py`](../batch_import.py) | Independent reference-file batch import with no implicit replacement. | Application code | Release |
| 0019 | [`inventory_correction.py`](../inventory_correction.py) | Manager-reviewed reversal of erroneous count batches with audit trail. | Application code | Release |
| 0020 | [`inventory_discrepancy.py`](../inventory_discrepancy.py) | Evidence-based expected versus actual count comparison. | Application code | Release |
| 0021 | [`inventory_identity.py`](../inventory_identity.py) | Approved alternate-item-code mappings and future-count provenance. | Application code | Release |
| 0022 | [`inventory_mappings.py`](../inventory_mappings.py) | Saved spreadsheet column layouts for store counts. | Application code | Release |
| 0023 | [`inventory_movement.py`](../inventory_movement.py) | Approved movement ledger and expected-stock reconciliation. | Application code | Release |
| 0024 | [`pilot_compare.py`](../pilot_compare.py) | Independent purchasing-close reference comparison. | Application code | Release |
| 0025 | [`sql_snapshot.py`](../sql_snapshot.py) | Approved read-only relational database snapshot import. | Application code | Release |
| 0026 | [`stock_balance.py`](../stock_balance.py) | Read-only cross-store balancing suggestions with donor limits. | Application code | Release |
| 0027 | [`stock_review.py`](../stock_review.py) | Inventory attention, recent counts and low-stock review. | Application code | Release |
| 0028 | [`.dockerignore`](../.dockerignore) | Limits Docker build context for isolated parser. | Build/configuration | Repo only |
| 0029 | [`.github/workflows/verify.yml`](../.github/workflows/verify.yml) | GitHub Actions fixture, syntax, map and isolated-parser checks. | Build/configuration | Repo only |
| 0030 | [`.gitignore`](../.gitignore) | Excludes local databases, logs, environment files and confidential exports. | Build/configuration | Repo only |
| 0031 | [`Dockerfile.parser`](../Dockerfile.parser) | Container recipe for network-isolated parsing. | Build/configuration | Release |
| 0032 | [`requirements.txt`](../requirements.txt) | Pinned Python runtime dependencies. | Build/configuration | Release |
| 0033 | [`Start Omni.cmd`](../Start%20Omni.cmd) | Windows launcher; prepares the local environment and starts Omni. | Build/configuration | Release |
| 0034 | [`COMPLETION-GUIDE.md`](../COMPLETION-GUIDE.md) | Functional completion requirements and acceptance criteria. | Documentation | Release |
| 0035 | [`docs/BUSINESS-CONTROLS.md`](../docs/BUSINESS-CONTROLS.md) | Import firewall, discrepancy detective and stock balancing. | Documentation | Release |
| 0036 | [`docs/DATA-ENGINEERING.md`](../docs/DATA-ENGINEERING.md) | User guide to transform, relate and export datasets. | Documentation | Release |
| 0037 | [`docs/DATA-RELATIONSHIPS.md`](../docs/DATA-RELATIONSHIPS.md) | Exact matching, cardinality, duplicate and blank-key diagnostics. | Documentation | Release |
| 0038 | [`docs/DATA-TRANSFORMATION.md`](../docs/DATA-TRANSFORMATION.md) | Transformation options, preview, ownership and provenance. | Documentation | Release |
| 0039 | [`docs/DATABASE-EXPORT.md`](../docs/DATABASE-EXPORT.md) | SQLite export schema, primary/foreign keys, types and constraints. | Documentation | Release |
| 0040 | [`docs/FORMAT-QUALIFICATION.md`](../docs/FORMAT-QUALIFICATION.md) | Supported formats, limitations and qualification evidence. | Documentation | Release |
| 0041 | [`docs/INVENTORY-CORRECTIONS.md`](../docs/INVENTORY-CORRECTIONS.md) | Reviewed count reversal and audit behavior. | Documentation | Release |
| 0042 | [`docs/KEY-LIFECYCLE.md`](../docs/KEY-LIFECYCLE.md) | Issue, expire, rotate and revoke individual access keys. | Documentation | Release |
| 0043 | [`docs/LOCAL-RECOVERY.md`](../docs/LOCAL-RECOVERY.md) | Local backup and restoration procedures. | Documentation | Release |
| 0044 | [`docs/MOVEMENT-LEDGER.md`](../docs/MOVEMENT-LEDGER.md) | Review and import movement evidence; reconcile physical counts. | Documentation | Release |
| 0045 | [`docs/OMNI-QUICK-START.md`](../docs/OMNI-QUICK-START.md) | Plain-language beginner quick start. | Documentation | Release |
| 0046 | [`docs/OMNI-TRAINING-FLOW.canvas`](../docs/OMNI-TRAINING-FLOW.canvas) | Visual Obsidian Canvas training workflow. | Documentation | Release |
| 0047 | [`docs/OPERATIONS-CONTROLS.md`](../docs/OPERATIONS-CONTROLS.md) | Integrated identity, correction and movement-ledger design. | Documentation | Release |
| 0048 | [`docs/PRODUCT-IDENTITIES.md`](../docs/PRODUCT-IDENTITIES.md) | Review alternate codes and apply scoped future mappings. | Documentation | Release |
| 0049 | [`docs/RELEASE-CANDIDATE.md`](../docs/RELEASE-CANDIDATE.md) | Release archive, validation and acceptance procedure. | Documentation | Release |
| 0050 | [`docs/SECURITY-HARDENING.md`](../docs/SECURITY-HARDENING.md) | Implemented defensive controls and remaining deployment risks. | Documentation | Release |
| 0051 | [`docs/SHARED-STAGING.md`](../docs/SHARED-STAGING.md) | Shared staging setup and acceptance checks. | Documentation | Release |
| 0052 | [`docs/SQL-REFRESH.md`](../docs/SQL-REFRESH.md) | Read-only SQL refresh and operational rules. | Documentation | Release |
| 0053 | [`docs/STORE-ACCESS.md`](../docs/STORE-ACCESS.md) | Store-specific owner, staff and manager access. | Documentation | Release |
| 0054 | [`docs/STORE-INVENTORY.md`](../docs/STORE-INVENTORY.md) | Three-step physical inventory count walkthrough. | Documentation | Release |
| 0055 | [`docs/STORE-PILOT.md`](../docs/STORE-PILOT.md) | Store pilot procedure and reviewer validation. | Documentation | Release |
| 0056 | [`docs/STORE-WORKFLOW.md`](../docs/STORE-WORKFLOW.md) | Daily dashboard, smart import and item trend workflow. | Documentation | Release |
| 0057 | [`docs/STRUCTURED-IMPORT.md`](../docs/STRUCTURED-IMPORT.md) | CSV, spreadsheet, JSON/XML and other structured inputs. | Documentation | Release |
| 0058 | [`STATUS.md`](../STATUS.md) | Delivery history, verification and remaining acceptance gates. | Documentation | Release |
| 0059 | [`scripts/package_release.py`](../scripts/package_release.py) | Build and verify allowlisted release ZIP and checksum manifest. | Operations scripts | Release |
| 0060 | [`scripts/sql_refresh_runner.py`](../scripts/sql_refresh_runner.py) | Scheduled read-only SQL refresh runner. | Operations scripts | Release |
| 0061 | [`scripts/update_project_map.py`](../scripts/update_project_map.py) | Assign new labels and verify the Markdown/JSON project map is current. | Operations scripts | Release |
| 0062 | [`scripts/verify_candidate.py`](../scripts/verify_candidate.py) | Run synthetic release acceptance and 3,000-row import drill. | Operations scripts | Release |
| 0063 | [`scripts/workspace_backup.py`](../scripts/workspace_backup.py) | Validate and restore consistent SQLite backups without overwriting. | Operations scripts | Release |
| 0064 | [`tests/test_analysis.py`](../tests/test_analysis.py) | Synthetic regression coverage: analysis. | Regression tests | Release |
| 0065 | [`tests/test_batch_import.py`](../tests/test_batch_import.py) | Synthetic regression coverage: batch import. | Regression tests | Release |
| 0066 | [`tests/test_catalog.py`](../tests/test_catalog.py) | Synthetic regression coverage: catalog. | Regression tests | Release |
| 0067 | [`tests/test_daily_dashboard.cjs`](../tests/test_daily_dashboard.cjs) | Synthetic regression coverage: daily dashboard. | Regression tests | Release |
| 0068 | [`tests/test_data_engineering_pipeline.py`](../tests/test_data_engineering_pipeline.py) | Synthetic regression coverage: data engineering pipeline. | Regression tests | Release |
| 0069 | [`tests/test_data_relationships.py`](../tests/test_data_relationships.py) | Synthetic regression coverage: data relationships. | Regression tests | Release |
| 0070 | [`tests/test_database_export.py`](../tests/test_database_export.py) | Synthetic regression coverage: database export. | Regression tests | Release |
| 0071 | [`tests/test_document_qualification.py`](../tests/test_document_qualification.py) | Synthetic regression coverage: document qualification. | Regression tests | Release |
| 0072 | [`tests/test_import_firewall.py`](../tests/test_import_firewall.py) | Synthetic regression coverage: import firewall. | Regression tests | Release |
| 0073 | [`tests/test_inventory.py`](../tests/test_inventory.py) | Synthetic regression coverage: inventory. | Regression tests | Release |
| 0074 | [`tests/test_inventory_correction.py`](../tests/test_inventory_correction.py) | Synthetic regression coverage: inventory correction. | Regression tests | Release |
| 0075 | [`tests/test_inventory_discrepancy.py`](../tests/test_inventory_discrepancy.py) | Synthetic regression coverage: inventory discrepancy. | Regression tests | Release |
| 0076 | [`tests/test_inventory_identity.py`](../tests/test_inventory_identity.py) | Synthetic regression coverage: inventory identity. | Regression tests | Release |
| 0077 | [`tests/test_inventory_mappings.py`](../tests/test_inventory_mappings.py) | Synthetic regression coverage: inventory mappings. | Regression tests | Release |
| 0078 | [`tests/test_inventory_movement.py`](../tests/test_inventory_movement.py) | Synthetic regression coverage: inventory movement. | Regression tests | Release |
| 0079 | [`tests/test_inventory_roles.py`](../tests/test_inventory_roles.py) | Synthetic regression coverage: inventory roles. | Regression tests | Release |
| 0080 | [`tests/test_key_lifecycle.py`](../tests/test_key_lifecycle.py) | Synthetic regression coverage: key lifecycle. | Regression tests | Release |
| 0081 | [`tests/test_operations_controls.py`](../tests/test_operations_controls.py) | Synthetic regression coverage: operations controls. | Regression tests | Release |
| 0082 | [`tests/test_package_release.py`](../tests/test_package_release.py) | Synthetic regression coverage: package release. | Regression tests | Release |
| 0083 | [`tests/test_pilot_compare.py`](../tests/test_pilot_compare.py) | Synthetic regression coverage: pilot compare. | Regression tests | Release |
| 0084 | [`tests/test_saved_analysis.py`](../tests/test_saved_analysis.py) | Synthetic regression coverage: saved analysis. | Regression tests | Release |
| 0085 | [`tests/test_security_controls.py`](../tests/test_security_controls.py) | Synthetic regression coverage: security controls. | Regression tests | Release |
| 0086 | [`tests/test_smart_import.py`](../tests/test_smart_import.py) | Synthetic regression coverage: smart import. | Regression tests | Release |
| 0087 | [`tests/test_sql_refresh_runner.py`](../tests/test_sql_refresh_runner.py) | Synthetic regression coverage: sql refresh runner. | Regression tests | Release |
| 0088 | [`tests/test_staging_acceptance.py`](../tests/test_staging_acceptance.py) | Synthetic regression coverage: staging acceptance. | Regression tests | Release |
| 0089 | [`tests/test_stock_balance.py`](../tests/test_stock_balance.py) | Synthetic regression coverage: stock balance. | Regression tests | Release |
| 0090 | [`tests/test_store_operations.py`](../tests/test_store_operations.py) | Synthetic regression coverage: store operations. | Regression tests | Release |
| 0091 | [`tests/test_structured_import.py`](../tests/test_structured_import.py) | Synthetic regression coverage: structured import. | Regression tests | Release |
| 0092 | [`tests/test_transform_studio.py`](../tests/test_transform_studio.py) | Synthetic regression coverage: transform studio. | Regression tests | Release |
| 0093 | [`tests/test_verify_candidate.py`](../tests/test_verify_candidate.py) | Synthetic regression coverage: verify candidate. | Regression tests | Release |
| 0094 | [`tests/test_workspace.py`](../tests/test_workspace.py) | Synthetic regression coverage: workspace. | Regression tests | Release |
| 0095 | [`tests/test_workspace_backup.py`](../tests/test_workspace_backup.py) | Synthetic regression coverage: workspace backup. | Regression tests | Release |
| 0096 | [`examples/ANSWER-KEY.md`](../examples/ANSWER-KEY.md) | Expected outputs for the bundled fictional reconciliation. | Synthetic fixtures | Release |
| 0097 | [`examples/inventory/counts.csv`](../examples/inventory/counts.csv) | Fictional store count rows; no real inventory. | Synthetic fixtures | Release |
| 0098 | [`examples/pilot/december-reference.csv`](../examples/pilot/december-reference.csv) | Expected results of synthetic December reference close. | Synthetic fixtures | Release |
| 0099 | [`examples/pilot/october-orders.csv`](../examples/pilot/october-orders.csv) | Synthetic October purchase orders. | Synthetic fixtures | Release |
| 0100 | [`examples/pilot/october-receipts-east.csv`](../examples/pilot/october-receipts-east.csv) | Synthetic October East warehouse receipts. | Synthetic fixtures | Release |
| 0101 | [`examples/pilot/october-receipts-west.csv`](../examples/pilot/october-receipts-west.csv) | Synthetic October West warehouse receipts. | Synthetic fixtures | Release |
| 0102 | [`examples/pilot/october-reference.csv`](../examples/pilot/october-reference.csv) | Expected results of synthetic October reference close. | Synthetic fixtures | Release |
| 0103 | [`examples/pilot/README.md`](../examples/pilot/README.md) | Synthetic two-close pilot setup and validation. | Synthetic fixtures | Release |
| 0104 | [`examples/sales-export.csv`](../examples/sales-export.csv) | Synthetic sales and returns export. | Synthetic fixtures | Release |
| 0105 | [`examples/supplier-orders.csv`](../examples/supplier-orders.csv) | Synthetic supplier order lines. | Synthetic fixtures | Release |
| 0106 | [`examples/warehouse-receiving.xlsx`](../examples/warehouse-receiving.xlsx) | Synthetic warehouse receiving workbook. | Synthetic fixtures | Release |
| 0107 | [`tests/test_project_map.py`](../tests/test_project_map.py) | Regression tests for stable IDs, retired entries, exact map and release inclusion. | Regression tests | Release |
| 0108 | [`inventory_forecast.py`](../inventory_forecast.py) | Read-only reviewed stock-demand planning with evidence and uncertainty gates. | Application code | Release |
| 0109 | [`docs/CONNECTED-RECOVERY.md`](../docs/CONNECTED-RECOVERY.md) | Manager and operator walkthrough for the connected recovery candidate. | Documentation | Release |
| 0110 | [`docs/ENCRYPTED-RECOVERY.md`](../docs/ENCRYPTED-RECOVERY.md) | Encrypted archive credentials, verification, safe offline restore and limits. | Documentation | Release |
| 0111 | [`docs/INVENTORY-FORECAST.md`](../docs/INVENTORY-FORECAST.md) | Evidence requirements and deterministic store reorder planning assumptions. | Documentation | Release |
| 0112 | [`docs/LIVE-DATA-INTEGRATION.md`](../docs/LIVE-DATA-INTEGRATION.md) | Configure and test scheduled approved file and SQL feed imports. | Documentation | Release |
| 0113 | [`scripts/approved_feed_runner.py`](../scripts/approved_feed_runner.py) | Schedule approved SQL and local export snapshots with freshness and provenance checks. | Operations scripts | Release |
| 0114 | [`scripts/encrypted_backup.py`](../scripts/encrypted_backup.py) | Authenticated encrypted workspace backup, verification and offline recovery. | Operations scripts | Release |
| 0115 | [`scripts/storage_readiness.py`](../scripts/storage_readiness.py) | Windows read-only check of selected BitLocker volume protection. | Operations scripts | Release |
| 0116 | [`tests/test_approved_feed_runner.py`](../tests/test_approved_feed_runner.py) | Synthetic regression coverage: approved feed runner. | Regression tests | Release |
| 0117 | [`tests/test_encrypted_backup.py`](../tests/test_encrypted_backup.py) | Synthetic regression coverage: encrypted backup. | Regression tests | Release |
| 0118 | [`tests/test_inventory_forecast.py`](../tests/test_inventory_forecast.py) | Synthetic regression coverage: inventory forecast. | Regression tests | Release |
| 0119 | [`tests/test_storage_readiness.py`](../tests/test_storage_readiness.py) | Synthetic regression coverage: storage readiness. | Regression tests | Release |
| 0120 | [`document_converter.py`](../document_converter.py) | Authorized version-pinned document conversion preview and eight-format downloads. | Application code | Release |
| 0121 | [`docs/DOCUMENT-CONVERTER.md`](../docs/DOCUMENT-CONVERTER.md) | Input/output compatibility, preview steps, data preservation and limitations. | Documentation | Release |
| 0122 | [`scripts/verify_conversion_matrix.py`](../scripts/verify_conversion_matrix.py) | Independent synthetic 8-by-8 local HTTP matrix and output readback. | Operations scripts | Release |
| 0123 | [`tests/test_document_converter.py`](../tests/test_document_converter.py) | Synthetic regression coverage: document converter. | Regression tests | Release |
| 0124 | [`docs/CONVERTER-BENCHMARK.md`](../docs/CONVERTER-BENCHMARK.md) | Measured 10,000-row conversion timings and exact value checks. | Documentation | Release |
| 0125 | [`docs/UPLOAD-BENCHMARK.md`](../docs/UPLOAD-BENCHMARK.md) | Exact 10 MiB upload and large workbook measurement with preserved safety limits. | Documentation | Release |
| 0126 | [`tests/test_upload_capacity.py`](../tests/test_upload_capacity.py) | Synthetic regression coverage: upload capacity. | Regression tests | Release |
| 0127 | [`large_file_jobs.py`](../large_file_jobs.py) | Opt-in local account-bound checked chunk upload and separate conversion jobs. | Application code | Release |
| 0128 | [`docs/LARGE-CSV-LAB.md`](../docs/LARGE-CSV-LAB.md) | Opt-in dashboard flow, verified large upload and security boundaries. | Documentation | Release |
| 0129 | [`scripts/large_file_pilot.py`](../scripts/large_file_pilot.py) | Bounded disk-streaming CSV and flat JSON to SQLite, Excel and JSON worker. | Operations scripts | Release |
| 0130 | [`tests/test_large_file_jobs.py`](../tests/test_large_file_jobs.py) | Synthetic regression coverage: large file jobs. | Regression tests | Release |
| 0131 | [`scripts/benchmark_large_500.py`](../scripts/benchmark_large_500.py) | Reproduce exact-size fictional 500 MiB HTTP benchmarks with independent readback and timing. | Operations scripts | Release |
| 0132 | [`tests/test_large_file_engine_500.py`](../tests/test_large_file_engine_500.py) | Check streaming limits, workbook sheet rollover and cancellation with fictional records. | Regression tests | Release |
| 0133 | [`docs/HTTP-500MIB-RESULTS.json`](../docs/HTTP-500MIB-RESULTS.json) | Machine-readable synthetic HTTP benchmark timings, checksums and resource measurements. | Documentation | Release |

## Folder overview

- `.` — 32 files: 0003, 0004, 0005, 0006, 0010, 0011, 0012, 0013, 0014, 0015, 0016, 0017, 0018, 0019, 0020, 0021, 0022, 0023, 0024, 0025, 0026, 0027, 0028, 0030, 0031, 0032, 0033, 0034, 0058, 0108, 0120, 0127
- `.github/workflows` — 1 files: 0029
- `1` — 2 files: 0001, 0002
- `docs` — 32 files: 0035, 0036, 0037, 0038, 0039, 0040, 0041, 0042, 0043, 0044, 0045, 0046, 0047, 0048, 0049, 0050, 0051, 0052, 0053, 0054, 0055, 0056, 0057, 0109, 0110, 0111, 0112, 0121, 0124, 0125, 0128, 0133
- `examples` — 4 files: 0096, 0104, 0105, 0106
- `examples/inventory` — 1 files: 0097
- `examples/pilot` — 6 files: 0098, 0099, 0100, 0101, 0102, 0103
- `scripts` — 11 files: 0059, 0060, 0061, 0062, 0063, 0113, 0114, 0115, 0122, 0129, 0131
- `static` — 3 files: 0007, 0008, 0009
- `tests` — 41 files: 0064, 0065, 0066, 0067, 0068, 0069, 0070, 0071, 0072, 0073, 0074, 0075, 0076, 0077, 0078, 0079, 0080, 0081, 0082, 0083, 0084, 0085, 0086, 0087, 0088, 0089, 0090, 0091, 0092, 0093, 0094, 0095, 0107, 0116, 0117, 0118, 0119, 0123, 0126, 0130, 0132

## Keep the map updated

Register new tracked files with Git before regenerating the map. Existing IDs never change for the same path; removed paths reserve their labels. A moved file receives a new ID, and the old one is retired.

```sh
python scripts/update_project_map.py --update
python scripts/update_project_map.py --check
```

Do not add real workspaces, credentials, raw business exports, backups, runtime logs, caches, or dependency environments just to make them appear here. This index is for the project source tree only. In an extracted release, the map also lists repository-only configuration so agents can distinguish the full source tree from packaged files.
