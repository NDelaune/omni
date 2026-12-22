# Practice business controls

These are decision-support features for saved observations, not automated purchasing, stock adjustments, or a live sales feed.

## Inventory import quality firewall

Preview every count. Omni blocks invalid quantities, missing required fields, empty data and duplicate item codes. A preview also warns when a current count file omits more than half of at least ten known items, or a counted item's quantity changes by at least 50 units AND 75 percent. A partial count can be correct: absent items remain unchanged. A warning requires you to acknowledge the exact tested preview before saving; if its source or store baseline changes, preview again. A restart invalidates the temporary review receipt. An acknowledged warning is recorded in the workspace audit log.

The count format does not record store IDs; selecting the correct store remains the operator's responsibility. A single store spreadsheet cannot establish whether other stores are missing. Use actual source completeness evidence before relying on portfolio-wide metrics.

## Cross-store stock balancing

Open Stock review, then Balance stock between stores. The planner considers recent, saved counts for stores you can access. It uses an exact matching item code AND item name, with nonblank names and known low-stock thresholds. A donor retains at least its threshold plus one; the recipient gets up to its threshold plus one. Quantities are allocated without reusing the donor's available units. Old observations, missing thresholds and uncertain identity are excluded. Verify physical quantities and item identity before any real movement. No transfer or purchase order is created.

## Discrepancy detective

Compare two saved snapshots and an authorized movement export. A complete interval and known count-date boundaries are essential. An incomplete or ambiguous record cannot establish a final variance; do not treat omitted movements as zero. This view is read-only. Full instructions and evidence requirements appear in the discrepancy screen.

## Verification

Use a separate practice workspace. Synthetic answer key: store A's notebook count increases from 4 to 12. Verified receipts of 10 and sales of 3 imply expected stock 11 and +1 variance (only if coverage and boundaries are confirmed). A store B with 18 pens and threshold 4 can suggest 3 to store A with 2 pens and threshold 4, retaining 15 at B and bringing A to 5. A one-item count file for 13 known items must prompt quality review; none of the 12 omitted items become zero.

Real operational use still requires independent store-employee acceptance and source qualification.
