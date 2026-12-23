# Omni delivery inventory

**December 7, 2026 · Working purchasing pilot**

The three-file acceptance test passes. PO-1048 line 10 orders 10 cases of SKU 00042 at 12 units per case. Three warehouse receipts total 96 units. After the buyer confirms the supplier-specific alias, Omni shows **24 units short** and identifies the four contributing rows. Reimporting all three files preserves the totals and evidence. This establishes the workflow on synthetic records. Validation against a business close is still open.

## Delivery milestones

| Milestone | Delivered | Remaining acceptance work |
|---|---|---|
| 1. Agree on the evidence | Synthetic supplier order, receiving workbook, sales export and independent hand-calculated answer sheet. Fixtures cover partial receipts, a repeated sale, a leading-zero identifier and a missing pack size. | The engineering fixture is complete. For business acceptance, the pilot owner must identify the authorized period, warehouse coverage and reference result. |
| 2. Local workbook explorer | Browser application, Windows launcher, persistent workspace, CSV/TSV/XLSX previews, column mapping, selected ranges, source history, saved searches and reports. Transactional publication protects the last successful version. | Run the supplied tests on macOS and perform a clean installation and browser walkthrough on the supported operating systems. Validate pilot-sized inputs. |
| 3. Cross-source report | PO-line and SKU reports, partial receipts, supplier returns, customer returns, duplicate evidence, alias preview and confirmation, exception queue, coverage notes, drill-down and downloads. | Business-user acceptance with the actual export. Broaden identifier, pack-size, price-conflict and coverage handling using observed exceptions. The walkthrough used the in-app browser. Dot was unavailable. |
| 4. Document evidence | DOCX body paragraphs and table rows, text-PDF page evidence, original-file retrieval, searchable text and mapped DOCX table imports. | End-to-end tests on representative multi-page supplier documents reconciled to Excel. Add reliable PDF line-item extraction, page completeness checks, confidence review, scanned-document OCR and broader layout support. |
| 5. Shared access and live connectors | Shared-server mode, provisioned user keys, company boundaries, source owner/read grants, recipient acceptance, revocation, audited exports, isolated shared parser and operator-run SQL snapshots. AWS Quick portable exports use the existing import path. | Production identity lifecycle, deployed infrastructure verification, native cloud file selection, upstream sharing and revocation checks, refresh jobs, and full connector acceptance. PostgreSQL snapshot code still needs a live integration test. |
| 6. Business close | Synthetic dry run and owner comparison procedure. AWS Quick file export selected as the pilot route. | Obtain an approved export and matching PO/receipt evidence, establish date and warehouse scope, reconcile against the existing close, resolve material differences, and measure accuracy, unresolved cases, elapsed imports and time saved. |

## What is implemented

| Area | Current behavior |
|---|---|
| Application and storage | Local and shared modes use the same browser UI, importers, calculations and SQLite transactional store. Original files, parsed records, mappings, active versions, alias confirmations, grants, saved searches, report snapshots and audit entries persist. |
| Sources | Preview tables and select a header, populated range and business role. Map custom column names. Record period, filters and warehouse coverage. Inspect owner, version, file modification date when supplied, import time and refresh warnings. Download historical originals by source ID and version. |
| Spreadsheets | Preserve leading-zero text SKUs and supported fixed-width numeric formats. Retain sheet names, row ranges, raw row text, formulas and cached results. Exclude hidden rows and recognized subtotal rows. Flag unavailable formula results. |
| Explore | Search permitted documents and tables. Filter and sort purchase lines, inspect source records, save a text search, group a selected table by one or two fields, count rows and sum a numeric field. Group results list contributing locations. |
| Business questions | The question box recognizes short, unresolved and completed purchase-order questions and returns matching lines with trace controls. Calculations run locally without an external AI service. |
| Reconciliation | Match orders by supplier, PO and line. Match receipts using the SKU or a confirmed supplier alias. Normalize supported units using the stated pack size. Aggregate shipments, account for returns, deduplicate stable event-line identifiers and flag conflicting records. Buyers can set a personal close period and expected warehouses, then combine authorized receipt exports covering the exact dates. Missing warehouses, stale reads and incompatible declarations keep balances unknown. Legacy workspaces retain the file-level declaration workflow. |
| Evidence | Inspect original quantities, conversion, source version, record location, file/import timestamps and alias confirmation. Keep corroborating rows even when an event counts once. Reports carry a calculation definition and rule version. |
| Reports and exports | PO-line detail, consolidated SKU summary, sales and returns, exceptions and source coverage. Download JSON evidence or an XLSX workbook. Spreadsheet text is written as literal text. Keep the five latest personal report snapshots and compare outstanding balances across them. |
| Permissions | Users receive keys scoped to an account and company. Owners share sources with named users. Each recipient accepts a source before it enters their reports. The server checks current access on source reads, derived reports, saved-history reads and download requests. Deletion removes active data, revisions and dependent snapshots. |
| File handling | Limits on original size, expanded archives, rows, columns, cells and processing time. Shared workers run in a read-only container without network or host mounts. Local workers run in a separate process with restricted environment and Python-level network controls. |
| Operations | Source and revision quotas, audit events, dependency pins, setup instructions and a backup/restore test. A CI workflow targets Windows, macOS, Linux and container parsing. |

## Verification completed

- All **13 automated tests passed on Windows** and the same **13 passed inside a Linux container**. These are the same cases on two platforms.
- Two existing end-to-end API cases also passed with the shared Docker parser enabled. They cover three-file reconciliation/reimport and access, revocation, deletion and restoration. Public HTTPS deployment remains untested.
- The browser walkthrough loaded the synthetic example, inspected the alias preview, confirmed the alias, followed the four evidence rows, recognized the unknown pack size and answered the purchasing question.
- The tests include incomplete coverage, supplier returns, conflicting quantities, canonical SKU collisions, hidden rows, subtotal rows, formula errors, zero-padded identifiers, failed imports, stale publication attempts, historical originals, literal-cell export, exact decimal grouping, DOCX split text and SQL record keys.
- Independent engineering and defensive security reviewers examined the backend and fixtures. Fixes included conservative receipt coverage, alias collision handling, historical file access, preservation of split Word identifiers, refusal to publish stale previews, recipient acceptance of shared sources, and binding the listening port before issuing a local key.
- Python lint and JavaScript syntax checks passed. The dependency audit found no published vulnerability in the pinned runtime package list at the time of the check. These checks do not certify a deployment.

## Remaining platform work

| Workstream | Work still required |
|---|---|
| Purchasing trust and review | Validate the warehouse and period declarations against live-system metadata and transaction dates. Add reviewed supplier pack mappings, effective dates, richer conflict resolution and reusable multi-system identifier namespaces. Expand fixture coverage for ambiguous lines, cross-file duplicates, complex subtotals and competing source values. |
| General analysis | Save complete query definitions with source selections, sorts, groups, pivots and filters. Extend the current limited purchasing questions to broader business questions. Add inspectable date, currency, tax, shipping and return definitions for financial metrics. Extend normalization beyond the purchasing schema. |
| Document fidelity | Test multi-page Word tables, merged cells, revised documents, printed page references and layout-dependent totals. Add PDF table reconstruction, OCR, extraction confidence, missing-page detection and approval of uncertain facts. |
| Google and Microsoft | Implement and verify user-authorized Drive/shared drives, Sheets, Docs, OneDrive, SharePoint, Excel and Word pickers, source links, version/change tracking, token storage, deletion and revocation handling. Test personal and business accounts separately. |
| SQL and Amazon | Verify PostgreSQL against a real approved view. Add managed SQL connection setup, parameterized filters, refresh state and withdrawal handling. SQL Server and MySQL remain planned. AWS Quick file export is the selected pilot. Seller Central, Vendor Central and Amazon Business are separate future integrations if a business question requires them. |
| Additional formats | Verify AWS Quick Docs and Sheets export fidelity on actual files. Add support as needed for scanned images, OpenDocument, legacy Excel, presentations, JSON, XML and Parquet. |
| Industry systems | Prioritize QuickBooks, Xero, Shopify, Square, Stripe, NetSuite and Dynamics according to the missing evidence in a real close. These are roadmap items. |
| Shared production release | Verify TLS and reverse-proxy configuration, encrypted storage, service accounts, secure credential issuance and expiry, token revocation, retention and backup expiry on the target infrastructure. Add production monitoring, job state, migrations, concurrency/load testing and deployment-specific recovery procedures. |
| Local release | Verify macOS installation and behavior, clean-machine packaging, accessibility and keyboard workflows, isolation for untrusted local files and performance with representative data. Current pilot limits include 10 MiB per uploaded source file, 40 sources per company and 48 MiB of retained source data per company. |
| Optional AI | If enabled later, restrict retrieval to authorized evidence, keep calculations deterministic and test that document instructions cannot trigger actions or disclosures. The current application uses no external AI. |
| Pilot sign-off | Obtain the actual export and its independent reference totals. Have the business owner trace material differences and sign off on scope and unresolved items. Measure results before choosing the next integration. |

**Next deliverable:** one owner's reconciliation of one AWS Quick export period. Supply the approved export, matching order and receipt records if held elsewhere, the covered dates and warehouses, and the existing close result. No cloud credentials are required for this route.

## Project references

- [Setup, usage and deployment](README.md)
- [Fixture and expected result](examples/ANSWER-KEY.md)
- [Application and access routes](app.py), [storage and grants](store.py)
- [File extraction](extract.py), [SQL snapshots](sql_snapshot.py)
- [Reconciliation rules](engine.py), [grouping and spreadsheet export](analysis_tools.py)
- [Workflow and access tests](tests/test_workspace.py), [calculation and extraction tests](tests/test_analysis.py)
- [Cross-platform verification workflow](.github/workflows/verify.yml)

