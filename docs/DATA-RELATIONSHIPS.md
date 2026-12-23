# Connect imported tables (read-only)

Open **Explore > Data relationships > Connect two tables**. Select a left file (every usable row stays in view), a right lookup file, and an existing key column on each side. Example: a purchase-order export with many rows per SKU and a product catalog with one row per SKU.

- Choose many-to-one to allow repeated nonblank left keys. One-to-one requires both sides unique. Both modes block the entire joined preview if the right has any duplicate nonblank key; there is no many-to-many fanout.
- Text is matched exactly as imported, including leading zeros, case, and surrounding spaces. Empty and whitespace-only keys never match. The original input is not rewritten; no automatic numeric conversions, joins, or fuzzy merges occur.
- Only the currently configured visible tabular selection is eligible; choose and verify its header/range when importing. Hidden rows, totals, spreadsheet errors and unavailable formula results remain excluded. Even cached spreadsheet formulas are not used as relationship keys; formula-key rows are excluded from usable rows and reported separately when not already excluded.
- The diagnostic totals cover the complete selected range up to Omni's existing extraction cap. Unmatched counts refer to nonblank keys; blank counts are separate. Duplicate-key rows count all rows belonging to a repeated key, not only excess rows.
- The result is a left-join preview: one record per usable left row, with right values missing when there is no match. The first 20 rows and first five non-key columns per side are shown, with long text clipped to 160 characters plus an ellipsis. Diagnostic examples show up to ten keys or locations; all counts cover the complete selection. Source row locations identify the original records.
- All requests check current access to both sources, active versions, refresh warnings, and the session under the existing transaction. Accepted source grants allow viewing the preview, but grants can be revoked. No saved recipe, source mutation, derived table, or file export is performed by this feature.

A preview is not proof that two keys refer to the same real product or customer. Review the original evidence before using a relationship in operational decisions. SQL export and transformation workflows are separate.
