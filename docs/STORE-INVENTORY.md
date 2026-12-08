# Store inventory in three steps

Use **Store inventory** from the Import catalog. Add each store once.

1. **Choose a store and a file.** Select the store, then upload a count file or use an existing import that you own. Excel workbooks can be imported as `.xlsx`. Use an authorized AWS Quick export or an approved SQL snapshot the same way. Leave the file as **reference** unless you also use it for purchasing reports.
2. **Preview counts.** Set the date stock was actually counted. Omni recognizes common column names, including `sku`, `item_name`, `on_hand`, and `reorder_at`. Check the item code and quantity. The name and low-stock threshold are optional.
3. **Save counts.** Confirm the store and date. The store table shows the latest count date for each item, with filters for low and out-of-stock items. **Count history** shows the source file/version for each saved count.

Try the [fake count spreadsheet data](../examples/inventory/counts.csv) in a test store. It gives one item with 12 on hand, one low, and one explicitly out of stock.

## What a count means

- A file updates only the item codes it lists. An omitted item keeps its previous observation; only an explicit zero is out of stock.
- Use one row per item code, whole nonnegative quantities and text SKU/barcode fields if they have leading zeros. Omni rejects duplicate item codes and invalid quantities before saving anything.
- Older count dates are retained as history rather than replacing a newer observation. On the same date, the most recently saved count for an item wins. Repeating the same source/version/date/mapping is a no-op.
- A positive count at or below its optional threshold is low. A blank threshold does not infer one. The latest count is not a real-time sales or shipment balance.
- Deleting a source deletes its linked inventory counts; keep the source for as long as you need its count history. Use a new file or a new revision to correct counts, and back up the workspace.

## Where the SQL data lives

Omni adds `inventory_stores`, `inventory_batches`, and `inventory_count_rows` to its existing SQLite workspace database. Each batch records the store, count date, and source revision; item rows retain original row references. One operator can track multiple stores. Store lists and counts are private to that workspace account; shared store roles across logins, warehouse transfer ledgers and scheduled inventory alerts are not part of this version. Omni does not write back to source databases or require staff to know SQL. Back up the whole database with the [local recovery tool](LOCAL-RECOVERY.md).
