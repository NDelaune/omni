# Store workflow: daily actions, spreadsheet guidance, item trends

Omni shows saved observations, not a live point-of-sale feed.

- **Today's actions** on **Start here** lists out-of-stock, low stock, overdue counts (seven days), import warnings and pending sharing invitations. Flags can overlap; distinct store/item pairs are counted once. Only accessible stores and files appear. Unavailable totals are not shown as zero.
- **Smart import assistant** on Store inventory explains recognized, missing and ambiguous columns. It reuses private store/operator-approved layouts when headings still match. Changed layouts require explicit selection. Preview before saving; only remember a layout when requested. Preserve leading zeros by storing item codes as text in Excel.
- **View history** beside an item shows up to the latest 100 actual count snapshots for that store. Missing dates are unknown. A saved zero means zero. Changes are between the last two observations, not live sales or transfers; same-day counts appear newest-saved first. Managers can view assigned counts without accessing original staff files.

## Practice checks
Use a separate synthetic workspace. Count notebook 00007 as four units on day one and 12 ten days later; record one low item and one zero item on day one, then omit both in the later file. Expected: notebook change +8, omitted items retain their last actual counts. Reordered columns match; a changed layout needs reselection. Re-saving an exact snapshot is a no-op.

Run `python -m unittest discover -s tests -q` and `node tests/test_daily_dashboard.cjs`. Real staff training and production acceptance remain separate.
