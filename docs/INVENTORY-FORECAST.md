# Forecast and reorder (manager review)

Open **Store inventory**, select a store you own or manage, and choose **Forecast and reorder**. Enter the exact item code (including leading zeros) and a 14–90 day completed sales window ending yesterday, based on the Omni server date. Enter supplier lead days (1–90) and optional extra coverage days (0–30). Check the three attestations only after reviewing the evidence:

- The approved movement ledger covers every sale in the selected store/item/date window, including known zero-sale days. Approving individual movements alone does not prove completeness.
- The item was available for sale throughout the period; past stockouts or missing availability records can make sales underestimate demand.
- Today's unique, non-voided physical count is current and no stock movement occurred after it.

Omni will withhold a recommendation when any evidence is missing or unconfirmed, the history is stale, the current count is ambiguous or stale, a movement is recorded today (date-only records cannot establish sequence), more than 5,000 matching movements need review, or there are no recorded sales. Unknown is not zero. It is valid to request a smaller 14–90 day window if the record limit is exceeded, provided the narrower coverage is verified. Counts and sales are store-scoped; a manager's permission is rechecked on every request. No private source names/rows are disclosed.

## How the estimate works

The model is a deterministic trailing average, not a trained prediction model. Sum approved **gross sale** movement quantities; divide by all reviewed days (including confirmed days with zero sales). Returns, transfers and receipts are not treated as sales. Displays show two decimal places; all whole-unit target arithmetic uses the exact integer ratio and rounds up.

- Lead demand = ceiling(sales units × lead days / history days).
- Target = ceiling(sales units × (lead days + extra coverage days) / history days).
- Suggested order = maximum of 0 and target minus today's count.
- Estimated stock days = today's count / average daily sales.

Flags identify an at/below-reorder-point count, projected lead-time shortage, a doubled weekly sales rate (at least five recent units) or a halved rate (at least five prior units), sparse sale days and recorded non-sales stock outflows. These are simple review cues, not statistical anomaly detection. For example, a fictional 14-day history of 14 units sold, today's count of 3, a lead time of 7 days and 3 extra buffer days yields 1 unit/day, a target of 10, and a suggestion for 7 units. A real buyer must check open purchase orders, promotions, seasonality, future changes, supplier minimum quantities and other non-sales stock movements.

**No purchase order is placed or created; nothing is saved or changed.** This is not a live inventory balance. There is no automatic connection to a real POS or independent verification of attestations. Test against approved representative history with the buyer before operational reliance.

API: POST /api/inventory-forecast with authenticated store, sku, start/end ISO dates, lead_days, buffer_days, and boolean complete, available, count_current. Only the inventory owner or assigned manager may call it. Result includes status estimate or unknown, reasons, flags, reviewed window/count dates, gross sales and derived planning metrics; unavailable metrics remain null.
