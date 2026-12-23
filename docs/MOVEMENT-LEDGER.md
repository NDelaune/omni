# Movement ledger (local review candidate)

A manager or the store owner can approve an **owned** Reference export to publish its reviewed movement facts to that store's ledger. This is a separate record of business movements; neither approval nor reconciliation edits physical count snapshots. This is not POS, AWS Quick or ERP synchronization.

## Beginner workflow

1. In Store inventory select a store and open **Movement ledger**. Note the store ID shown on the approval screen.
2. In My files import a Reference CSV, with a full visible table and these exact columns:

       store_id,sku,movement_date,movement_id,kind,quantity
       1,0007,2026-10-02,example-receipt-001,receipt,10
       1,0007,2026-10-03,example-sale-001,sale,3

   The example IDs and quantities are fictional. Replace the store ID with the selected store's actual ID. Use the exact SKU used in saved counts (canonical code if an alias was applied), ISO dates, unique stable business movement IDs and whole unsigned quantities. Allowed kinds are receipt, sale, transfer_in, transfer_out, return_in, return_out. Use transfer_in at the receiving store and transfer_out at the sending store; this does not perform the transfer itself. Do not use a multi-store file. Split it by store first.

3. A store owner/manager who owns that imported source chooses **Approve movement file** and previews it. Check the entire original file if the preview shows only the first 100 rows. Approve explicitly. Approval creates immutable, separate movement facts. Retrying an already approved source version adds nothing. Reused movement IDs (even identical records in a different file) block the whole batch. No automatic merge or replacement is allowed. A changed source version or server restart invalidates a stale preview.
4. Search the ledger by item code or movement ID, movement type or date range. Each row identifies approval actor/time and signed quantity. Assigned store members may read approved movement facts. Original source pointers and row locations are shown only while the user has independent source access. An accepted read grant does not grant authority to publish another user's file as permanent store facts.
5. For a physical comparison, choose **Compare expected stock**, exact SKU, two distinct saved count dates, and confirm that all relevant movements for the store/item are in the ledger without overlaps and none occurred on either count date. Omni calculates opening count + signed movements versus the closing physical count. Missing or multiple active snapshots, unconfirmed completeness, boundary-day movements, negative expected stock and excess movement rows produce Unknown, not zero. A count reversed through the correction center is never used.

The ledger preserves the approved source/version ID, row location, approval identity/time and movement facts. The original remains independently permission-controlled. If an original is removed, approved facts remain in the store ledger and the pointer/row location is hidden; removing an original file is not a movement correction. Do not approve sensitive extra information or suspected errors. This candidate has no ledger-batch edit/undo, event ordering inside a day, automatic unit conversion, or movement completeness detector; approval and interval confirmation are human judgments. Use validated exports and stable movement IDs only. The ledger stores up to 100,000 movements per store, 5,000 per approval, and at most 5,000 rows per count reconciliation. Search pagination is 100 rows.

## Synthetic verification

API tests use isolated temporary workspaces. They check receipt/sale/transfer/return signs, idempotent replay, all-or-nothing collision handling, stale source previews, missing confirmations, malformed and mixed-store data, role and tenant checks, restricted original evidence, restart persistence, expected 11 vs counted 12 (+1 variance), unknown intervals and voided count exclusion. No external data, production deployment or live inventory changes.
