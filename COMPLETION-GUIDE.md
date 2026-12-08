# How to finish Omni

**Start with one purchasing close.** Pick a period the buyer has already reconciled and gather the approved AWS Quick export, the supplier’s PO lines, the warehouse receipts and the buyer’s final balances. That gives you a way to tell whether Omni gets a real answer right before investing in more connectors.

There are three finish lines: **a buyer can trust one close** (steps 1–4), **a team can operate the released product** (steps 5–8), and **Omni supports the broader analysis workflows you choose to sell** (steps 9–10). The local app, synthetic example, source tracing, warehouse coverage checks and shared-mode prototype already exist. See the [feature inventory](STATUS.md) and [setup instructions](README.md).

## 1. Choose the close and write down what counts as correct

**You and the purchasing owner.** Choose the inclusive dates, time zone, suppliers and expected warehouses. Keep approved business files in the business’s controlled workspace. Use a fresh Omni database for this period. Record the export filters, when the files were produced, and where each came from. Include sales only if you will evaluate sales and returns.

Before importing, have the buyer record expected quantities by supplier, PO and line, including known shortages, over-receipts and unresolved cases. Agree on what constitutes a material difference and what timing and coverage would make the pilot useful. **Done when** the buyer can identify both the source of each reference balance and which warehouses were expected to report, including those with zero receipts.

## 2. Reproduce the result in Omni

**Buyer with Codex assisting.** First run the synthetic example and trace the 24-unit shortage to its four source rows. Then import the real orders and receipts through **Sources**, map the columns, and use **Set close scope** to enter the period and warehouses from step 1. Check that event IDs identify individual transaction lines and that case quantities have a supported pack size. Close dates describe the coverage of the export. Select the correct period in the source system before importing.

Preview alias corrections under **Exceptions**. Save an untouched baseline report, apply only evidence-backed corrections, export the result and repeat the import. **Done when** each quantity can be traced, missing warehouse evidence leaves the balance unknown, and unchanged files reproduce the same figures. [Synthetic answer sheet](examples/ANSWER-KEY.md)

## 3. Compare the two closes line by line

**Purchasing owner.** Match the buyer’s reference to Omni by supplier, PO and line. Include lines appearing on only one side. A matching grand total can hide two errors that cancel each other out.

| Record for each difference | What to enter |
|---|---|
| Identity and quantities | Supplier, PO, line, SKU, expected balance, Omni balance and unit |
| Evidence | Order row, receipt rows, pack conversion, file version and coverage |
| Disposition | Business-record correction, mapping change, software defect or unresolved question |
| Follow-up | Named owner and the evidence needed to close it |

Report exact agreements out of independently checked lines, missing or extra lines, unresolved matches, elapsed import time, and staff minutes for both processes. **Done when** the buyer has traced every material difference and recorded a disposition. Unexplained material differences keep the pilot open.

## 4. Fix demonstrated gaps and get pilot sign-off

**Codex implements; the buyer accepts.** Turn each software defect into a small anonymized regression fixture with the expected result. Prioritize errors that change a balance: reused line IDs across systems, conflicting receipts, mixed case sizes, or a subtotal counted as a shipment. If pack sizes change over time, test a supplier-specific mapping with effective dates and evidence. If the export supplies transaction dates or upstream coverage metadata, use them to check the importer’s declarations.

Rerun the comparison on the original period after each material fix. Ask the buyer to explain a shortage, a complete line and an unknown balance through the interface without coaching. **Pilot exit:** the buyer accepts the differences, coverage and measured effort against the criteria from step 1. Record the accepted report version, remaining manual steps and owner decision.

## 5. Qualify a local release on all supported systems

**Codex and a tester with clean machines.** Establish a green automated baseline first. The recorded local suite passed on Windows and in a Linux container. GitHub reported a startup failure for the push run on commit `c54af91`; inspect its annotations, address the reported cause and rerun the workflow. A macOS runner in the workflow definition alone does not establish a successful macOS test. [GitHub Actions run](https://github.com/NDelaune/omni/actions/runs/47969891134)

Run `python -m unittest discover -s tests -v` with the dependencies installed. On clean Windows, macOS and Linux installations, launch Omni, import the sample, complete the review by keyboard, export the report, restart and reopen the same data. Try a pilot-sized workbook, an interrupted import and a file above the documented limit. **Done when** the release record identifies the tested commit, OS, installation method, results and observed import times; failures leave the last successful version available.

## 6. Qualify the document types the release will advertise

**Codex and receiving staff.** Start with a representative multi-page Word PO and its Excel receipt. Test repeated headers, merged cells, revised lines and page breaks. Compare extracted SKUs and quantities against a hand-checked answer sheet and open the cited row. Text PDFs currently provide searchable page evidence. Qualify PDF line-item extraction separately, then OCR for scans if needed. Test a missing page and an ambiguous quantity before allowing extracted figures into an approved report.

**Done when** every advertised format has a documented capability table, representative fixture and passing evidence check. If a format supports only manual review for this release, label it that way in the import screen and README.

## 7. Prepare and verify the shared installation

**Deployment administrator, Codex and independent reviewers.** Choose the host, administrator and backup owner. Configure HTTPS, encrypted storage, least-privilege service accounts, isolated parsing and a credential issuance, expiry and revocation process. Implement outstanding operational pieces for the chosen deployment, including migrations, refresh job state, monitoring and backup expiry.

On staging, use two companies and users with different source grants. Grant, accept and revoke access. Repeat searches, previews, joins, snapshots, original-file downloads and exports after revocation and source deletion. Exercise concurrent imports and restore a backup into a separate environment. **Done when** restored balances, permissions and audit history match the reference, the intended workload runs within measured limits, and the engineering and security reviewers have dispositioned release-blocking findings.

## 8. Release the edition that passed acceptance

**Product owner and administrator.** Record the exact commit, supported formats, operating systems, file limits, known issues and support contact. Publish installation, upgrade, backup, restore and rollback instructions for that edition. Run the acceptance example from the packaged release. For a shared deployment, repeat the access and recovery checks on the target infrastructure before onboarding the team.

**Release exit:** a second operator can install the tagged version, reproduce the fixture, recover the workspace and explain where users report a discrepancy. Keep the buyer’s acceptance record and the deployment test results with the release.

## 9. Add live connectors in business-question order

**Product owner selects; Codex implements.** Ask which missing record prevented the buyer from explaining a difference. Use that answer to choose the next connector. AWS Quick file export is already the chosen pilot route.

| Connector work remaining | Acceptance evidence |
|---|---|
| Google Drive, shared drives, Sheets and Docs; Microsoft OneDrive, SharePoint, Excel and Word | Test personal and business accounts separately. Select an authorized file, refresh a revision, withdraw access and verify that downstream answers honor the change. |
| SQL | Exercise the existing PostgreSQL snapshot code against a real approved read-only view. Add managed connection setup, parameterized filters, bounded refresh and withdrawal handling. Qualify SQL Server and MySQL when selected. |
| Amazon and industry systems | Treat Seller Central, Vendor Central and Amazon Business as distinct products. Prioritize accounting, sales or warehouse platforms such as QuickBooks, Xero, Shopify or NetSuite when their records complete a pilot question. |

**Done for each connector when** its records answer the chosen question, stable keys prevent duplicate counting, partial reads are visible, the last successful import survives failure, and expired credentials, deletions and access changes pass end-to-end tests.

## 10. Complete the broader analysis product

**Product owner and Codex.** Choose an acceptance question for each additional workflow. For example, have a department define “sales this month,” including date basis, currency, returns, tax and shipping. Save the full analysis definition with its source selections, filters, groups, sorts and pivots. Reopen it after a refresh and trace the result. Apply the same evidence tests to new formats such as OpenDocument, legacy Excel, presentations, JSON, XML and Parquet. Verify actual AWS Quick export fidelity before claiming native support.

If external AI is selected, give it authorized evidence and verified calculations. Test that instructions inside a supplier document cannot trigger actions or expose another source. **Platform exit:** each workflow in the agreed release scope has an owner, a reproducible answer, a permission test, published support limits and an accepted business result. Keep unselected integrations on the roadmap.

**Your first handoff:** one approved period, the expected warehouse list, the line-level exports and the buyer’s existing reconciliation. Codex can independently work on the CI startup failure and synthetic document fixtures while the buyer prepares that packet.
