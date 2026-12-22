# Store inventory in three steps

Use **Store inventory** from the Import catalog. Add each store once.

1. **Choose a store and a file.** Select the store, then upload a count file or use an existing import that you own. Excel workbooks can be imported as `.xlsx`. Use an authorized AWS Quick export or an approved SQL snapshot the same way. Leave the file as **reference** unless you also use it for purchasing reports.
2. **Preview counts.** Set the date stock was actually counted. Omni recognizes common column names, including `sku`, `item_name`, `on_hand`, and `reorder_at`. Check the item code and quantity. The name and low-stock threshold are optional. Select **Remember these columns for this store** to reuse your choices. Omni matches unique header names after columns move; unfamiliar layouts require another review.
3. **Save counts.** Confirm the store and date. The store table shows the latest count date for each item, with filters for low and out-of-stock items. **Count history** shows past count dates and files you can access. **Stock review** shows low, out-of-stock, and overdue counts across the stores assigned to you. The default is 7 days since the last count. It is an in-app list, not email or automatic reordering.

Try the [fake count spreadsheet data](../examples/inventory/counts.csv) in a test store. It gives one item with 12 on hand, one low, and one explicitly out of stock.

## What a count means

- A file updates only the item codes it lists. An omitted item keeps its previous observation; only an explicit zero is out of stock.
- Use one row per item code, whole nonnegative quantities and text SKU/barcode fields if they have leading zeros. Omni rejects duplicate item codes and invalid quantities before saving anything.
- Older count dates are retained as history rather than replacing a newer observation. On the same date, the most recently saved count for an item wins. Repeating the same source/version/date/mapping is a no-op.
- A positive count at or below its optional threshold is low. A blank threshold does not infer one. The latest count is not a real-time sales or shipment balance.
- Deleting a source deletes its linked inventory counts; keep the source for as long as you need its count history. Use a new file or a new revision to correct counts, and back up the workspace.

## Where the SQL data lives

Omni adds `inventory_stores`, `inventory_batches`, and `inventory_count_rows` to its existing SQLite workspace database. Each batch records the store, count date, and source revision; item rows retain original row references. One operator can track multiple stores. In local mode, store lists and counts belong to that account. In shared mode an administrator provisions stores, and the owner assigns [staff or managers](STORE-ACCESS.md) using individual accounts. Warehouse transfers and automatic inventory notifications are not part of this version. Omni does not write back to source databases or require staff to know SQL. Back up the whole database with the [local recovery tool](LOCAL-RECOVERY.md).


### Investigate an inventory discrepancy

Open **Store inventory**, choose the store, then select **View history** beside an item and **Investigate discrepancy**. Pick two distinct saved count dates and a previously imported Reference file. The dialog shows the store ID for the movement file.

Import a full visible table with literal values, headers on the first row and no hidden, subtotal, formula, or excluded rows. Use exactly these six columns, in this order:

- \`store_id\`: the numeric Omni store ID
- \`sku\`: exact text, including any leading zeros
- \`movement_date\`: YYYY-MM-DD
- \`movement_id\`: unique nonblank event ID within the entire file (repeated IDs block the result)
- \`kind\`: receipt, sale, transfer_in, transfer_out, return_in, or return_out
- \`quantity\`: unsigned whole number (including explicit zero), max 1,000,000,000

At most 5,000 movement rows are supported. An independent movement export with complete, non-overlapping evidence is required; Omni cannot establish completeness by examining the counts. Review only the selected store and item. Confirm both coverage for the exact interval and that neither count date had movement: the snapshots are dated, not timed, so boundary-day transactions or multiple counts on either date make the final variance unknown. Changes to the file version, invalid rows, negative expected stock, missing snapshots, or insufficient confirmation also block the result.

Receipt, transfer_in and return_in add units; sale, transfer_out and return_out subtract units. Only dated movements strictly between the opening and closing count dates contribute. Expected closing = opening saved count + signed movement total. Variance = actual saved closing count - expected closing count. A positive variance is more stock than expected; a negative variance is less; neither establishes a cause. Zero movements are accepted only with confirmed complete evidence. Trace rows and file version are shown to authorized users; store access does not grant access to private movement source files. This is a read-only comparison, not a live stock feed or a stock adjustment.
