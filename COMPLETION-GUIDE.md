# How to finish Omni

**Start with one purchasing close.** Pick a period the buyer has already reconciled and gather the approved AWS Quick export, the supplier’s PO lines, the warehouse receipts and the buyer’s final balances. That gives you a way to tell whether Omni gets a real answer right before investing in more connectors.

There are three finish lines: **a buyer can trust one close** (steps 1–4), **a second operator can reproduce a different close and run the local release** (steps 5–8; shared deployment is separate), and **Omni supports the broader analysis workflows you choose to sell** (steps 9–10). The local app, synthetic example, source tracing, warehouse coverage checks and shared-mode prototype already exist. See the [feature inventory](STATUS.md) and [setup instructions](README.md).

## 1. Choose the close and write down what counts as correct

**You and the purchasing owner.** Choose the inclusive dates, time zone, suppliers and expected warehouses. Keep approved business files in the business’s controlled workspace. Use a fresh Omni database for this period. Record the export filters, when the files were produced, and where each came from. Include sales only if you will evaluate sales and returns.

Before importing, have the buyer freeze and approve a dated, versioned reference from the reconciled close. Record expected quantities and units by supplier, PO and line, including known shortages, over-receipts and unresolved cases. Write down what counts as a material difference and any targets for elapsed import time or staff effort. Do not derive the reference from Omni's output. Correct a reference only with source evidence and a new buyer-approved version.

**Sign-off blockers:** any unexplained material difference, any unexplained missing or extra line, or any missing warehouse evidence shown as a confirmed balance. Faster processing does not offset a blocker. **Done when** the buyer approves the reference, scope and pass/fail rules before the first import.

## 2. Reproduce the result in Omni

**Buyer with Codex assisting.** First run the synthetic example and trace the 24-unit shortage to its four source rows. Then import the real orders and receipts through **Sources**, map the columns, and use **Set close scope** to enter the period and warehouses from step 1. Check that event IDs identify individual transaction lines and that case quantities have a supported pack size. Close dates describe the coverage of the export. Select the correct period in the source system before importing.

### Record receipts and zero activity separately

Record one entry per expected warehouse and receipt source; include the inclusive dates, time zone, export version, filters and reviewer. Use these three states:

| Coverage state | Required evidence | Treatment |
|---|---|---|
| Export received | Authorized receipt export covers the named warehouse and full period. | Use the mapped receipt rows with their source references. |
| Zero activity confirmed | Source-generated header-only export or explicit confirmation from the source owner tied to the warehouse, dates and filters. | Record zero only for that scoped source. An attestation in this checklist does not by itself change Omni; use a supported evidence import or keep the in-app balance unknown. |
| Evidence missing | No qualifying export or confirmation, or an export with incomplete or conflicting scope. | Keep affected balances **Unknown**, show observed receipts separately and name the warehouse, source and gap in the review record. |

A blank file, a view with restrictive filters, or a warehouse absent from another warehouse's export is not proof of zero. Save the coverage record with the controlled pilot files, not in GitHub. Check **Reports** for missing coverage and confirm that the exported result still distinguishes unknown from confirmed zero.

Preview alias corrections under **Exceptions**. Save an untouched baseline report, apply only evidence-backed corrections, export the result and repeat the import. **Done when** each quantity can be traced, missing warehouse evidence leaves the balance unknown, and unchanged files reproduce the same figures. [Synthetic answer sheet](examples/ANSWER-KEY.md)

## 3. Compare the two closes line by line

**Purchasing owner.** Match the buyer’s reference to Omni by supplier, PO and line. Include lines appearing on only one side. A matching grand total can hide two errors that cancel each other out. Export Omni evidence JSON and run the [local line comparator](examples/pilot/README.md#compare-locally) against the buyer-approved CSV. Use the same base units and buyer-approved tolerance. The comparator flags candidates for review but never grants sign-off.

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

## 5. Reproduce a second close and qualify the local release

**Dry run first.** [December and October synthetic close drills](examples/pilot/README.md) let two operators practice independently without real data. Synthetic results do not satisfy the real-close gate.

**Second close before release.** Use the first close to fix bugs and mappings. Freeze the candidate commit, mapping rules and acceptance criteria, then run an independently reconciled period or supplier not used for those fixes. A second operator should follow the README and this guide without coaching, starting from a fresh database. Record the source versions, scope, results and discrepancies. Have the buyer apply the same sign-off rules. If the team tunes the rules against the second close, use a fresh held-out close for the release decision. A green synthetic suite alone does not pass this gate.

**Codex and a tester with clean machines.** Establish a green automated baseline first. The recorded local suite passed on Windows and in a Linux container. GitHub reported a startup failure for the push run on commit `c54af91`; inspect its annotations, address the reported cause and rerun the workflow. A macOS runner in the workflow definition alone does not establish a successful macOS test. [GitHub Actions run](https://github.com/NDelaune/omni/actions/runs/47969891134)

Run `python -m unittest discover -s tests -v` with the dependencies installed. On clean Windows, macOS and Linux installations, launch Omni, import the sample, complete the review by keyboard, export the report, restart and reopen the same data. Run the [synthetic candidate verifier](docs/RELEASE-CANDIDATE.md#verify-the-extracted-candidate) to exercise a pilot-sized workbook, a cancelled upload, a file above the documented limit and a successful retry. Complete the keyboard/browser walkthrough separately. See [local backup and restoration](docs/LOCAL-RECOVERY.md) for the documented recovery drill. **Done when** the release record identifies the tested commit, OS, installation method, results and observed import times; failures leave the last successful version available.

## 6. Qualify the document types the release will advertise

**Codex and receiving staff.** Start with a representative multi-page Word PO and its Excel receipt. The [synthetic format checks](docs/FORMAT-QUALIFICATION.md) record tested cases and known manual-review limits. Test repeated headers, merged cells, revised lines and page breaks. Compare extracted SKUs and quantities against a hand-checked answer sheet and open the cited row. Text PDFs currently provide searchable page evidence. Qualify PDF line-item extraction separately, then OCR for scans if needed. Test a missing page and an ambiguous quantity before allowing extracted figures into an approved report.

**Done when** every advertised format has a documented capability table, representative fixture and passing evidence check. If a format supports only manual review for this release, label it that way in the import screen and README.

## 7. Prepare and verify the shared installation separately

**Deployment administrator, Codex and independent reviewers.** Choose the host, administrator and backup owner. Configure HTTPS, encrypted storage, least-privilege service accounts, isolated parsing and a credential issuance, expiry and revocation process. Implement outstanding operational pieces for the chosen deployment, including migrations, refresh job state, monitoring and backup expiry. Use the [shared staging checklist](docs/SHARED-STAGING.md) and [access-key lifecycle](docs/KEY-LIFECYCLE.md). The two-tenant synthetic check is not a hosted staging sign-off.

On staging, use two companies and users with different source grants. Grant, accept and revoke access. Repeat searches, previews, joins, snapshots, original-file downloads and exports after revocation and source deletion. Exercise concurrent imports and restore a backup into a separate environment. **Done when** restored balances, permissions and audit history match the reference, the intended workload runs within measured limits, and the engineering and security reviewers have dispositioned release-blocking findings.

## 8. Release the edition that passed acceptance

**Product owner and administrator.** Record the exact commit, supported formats, operating systems, file limits, known issues and support contact. Publish installation, upgrade, backup, restore and rollback instructions for that edition. Build and verify a [commit-pinned release candidate](docs/RELEASE-CANDIDATE.md), then run its acceptance example from a fresh installation. For a shared deployment, repeat the access and recovery checks on the target infrastructure before onboarding the team.

**Local release exit:** the second close is signed off, and a second operator can install the tagged version, reproduce the fixture, recover the workspace and explain where users report a discrepancy. Shared rollout and new connectors are separate milestones; neither substitutes for local acceptance. Keep the buyer’s acceptance record with the release and the deployment test results with the edition they cover.

## 9. Add live connectors in business-question order

**Product owner selects; Codex implements.** Ask which missing record prevented the buyer from explaining a difference. Use that answer to choose the next connector. AWS Quick file export is already the chosen pilot route.

| Connector work remaining | Acceptance evidence |
|---|---|
| Google Drive, shared drives, Sheets and Docs; Microsoft OneDrive, SharePoint, Excel and Word | Test personal and business accounts separately. Select an authorized file, refresh a revision, withdraw access and verify that downstream answers honor the change. |
| SQL | Exercise the existing PostgreSQL snapshot code against a real approved read-only view. Add managed connection setup, parameterized filters, bounded refresh and withdrawal handling. Qualify SQL Server and MySQL when selected. |
| Amazon and industry systems | Treat Seller Central, Vendor Central and Amazon Business as distinct products. Prioritize accounting, sales or warehouse platforms such as QuickBooks, Xero, Shopify or NetSuite when their records complete a pilot question. |

**Done for each connector when** its records answer the chosen question, stable keys prevent duplicate counting, partial reads are visible, the last successful import survives failure, and expired credentials, deletions and access changes pass end-to-end tests.

## 10. Complete the broader analysis product

**Product owner and Codex.** Choose an acceptance question for each additional workflow. For example, have a department define “sales this month,” including date basis, currency, returns, tax and shipping. Save the full analysis definition with its source selections, filters, groups, sorts and pivots. Reopen it after a refresh and trace the result. Use **Sources → Group and summarize → Save analysis**, then **Explore → Saved analyses** to rerun a single-source recipe against the currently authorized revision. This does not yet save multi-source joins or arbitrary sort and pivot layouts. Flat [JSON and XML records](docs/STRUCTURED-IMPORT.md) are qualified for synthetic line matching and evidence; OpenDocument, legacy Excel, presentations, and Parquet need separate format qualification. Verify actual AWS Quick export fidelity before claiming native support.

If external AI is selected, give it authorized evidence and verified calculations. Test that instructions inside a supplier document cannot trigger actions or expose another source. **Platform exit:** each workflow in the agreed release scope has an owner, a reproducible answer, a permission test, published support limits and an accepted business result. Keep unselected integrations on the roadmap.

**Your first handoff:** one approved period, the expected warehouse list, the line-level exports and the buyer’s existing reconciliation. Codex can independently work on the CI startup failure and synthetic document fixtures while the buyer prepares that packet.

## Pilot record template

Copy this blank form into the business's controlled workspace. Do not commit filled-in exports, reconciliations or sign-off records to this repository.

- [ ] **Scope approved:** Close ID, inclusive dates, time zone, supplier(s), expected warehouses and receipt sources.
- [ ] **Reference frozen:** Buyer, approval date, reference version, quantity units, materiality threshold and any timing targets.
- [ ] **Coverage recorded:** For each warehouse/source, record the state above, source evidence and any missing date range or filter.
- [ ] **Baseline and rerun saved:** Omni commit, mapping version, source versions, baseline export and post-review export.
- [ ] **Line comparison complete:** Exact matches / checked lines; missing and extra lines; unresolved material differences; affected unknown balances; import time and staff minutes.
- [ ] **Buyer decision:** Pass or blocked, reasons, accepted report version, and owner and next action for every unresolved item.
- [ ] **Second close reproduced:** Close ID, independent operator, frozen commit and rules, and buyer decision. Required for local release, not for first-pilot sign-off.


## Verification boundaries

| Guide area | What can be verified with synthetic data | What still needs acceptance |
|---|---|---|
| 1–4 · Purchasing validation | Two example closes, buyer-CSV comparison, unknown-vs-zero and reimport checks | Buyer-approved scope, real exports, a second real operator and purchasing sign-off |
| 5 · Local install | Clean local environment, end-to-end demo and workbook, restart and oversized replacement checks | macOS runner; clean-machine and operator checks for the exact candidate; interruption drill on the target |
| 6 · Formats | Qualified synthetic Word/Excel fixtures, flat JSON/XML, PDF evidence-only | Representative business documents; PDF line extraction/OCR and any additional format before advertising support |
| 7 · Shared staging | Two-tenant lifecycle, refresh/restore tests, and operator-controlled key expiry/revocation | Approved host, TLS, encrypted storage, isolated parser on that host, monitored jobs, migrations/retention drill, independent review |
| 8 · Release | Commit-pinned packaging, hashes, local backup/restore, upgrade and rollback instructions | Select an approved edition, support owner, acceptance record and tagged release |
| 9 · Connectors | Offline exports and synthetic provenance checks | Select the first missing business record and authorize its actual read-only source; qualify refresh and withdrawal before claiming live support |
| 10 · Analysis | Save/rerun a single-source definition with grouping, optional sum and filter against current authorized evidence | Broader saved pivots, sort/join state, additional formats, and owner-approved analyses or external AI |
