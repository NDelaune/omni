# Data transformation studio

In **Find information / Explore**, choose **Open transformation studio**. Select a structured source table you own and a new, unused .xlsx filename. The studio works on the source's current imported version and its selected header/end-row range. It never edits or overwrites the original. A second owned file can be appended only if the exact header names and order match. A shared read grant does not authorize creating a retained copy.

Choose the operations, in this order:

- Append the compatible second source (optional).
- Trim outer whitespace from one selected column (optional).
- Normalize one date column to YYYY-MM-DD using an explicitly selected format. Dates must exactly match the format. Ambiguous slash dates (e.g. 01/02/2026, which could denote January 2 or February 1) are blocked even with an explicit format, and impossible dates are rejected. Blank dates remain blank. Convert these to unambiguous source dates before import.
- Split a selected column into two new named columns with one explicitly supplied literal delimiter. The original remains intact. Every nonempty value must contain the delimiter exactly once. New names cannot conflict with existing headers.
- Remove exact duplicate rows, preserving the first occurrence. No fuzzy matching, implicit sorting, or type inference.

Preview the new headers and first 12 rows, plus exact input/output and removed-duplicate counts. Confirm the preview to save a separate normal Reference dataset. All workbook cells are explicitly literal strings (including formula-looking text and identifiers with leading zeros). No real formulas, invalid/excluded rows, hidden tables, subtotal labels or ragged rows wider than the header are accepted. The output is reopened and checked against the reviewed values before publication.

The derived workbook's document properties and the source revision configuration retain the input source IDs, exact revision hashes, table names and recipe. These travel with the derived copy if explicitly shared or downloaded; they do not grant access to original files. The app verifies source ownership, active version, filename collision and exact reviewed recipe/results again in the existing write transaction. A changed source, renamed output, stale preview or replay using an existing output name cannot save.

Limits: at most 5,000 data rows, 64 columns, 50,000 cells, 2 MiB of UTF-8 values, eight transformations, and 5 MiB generated XLSX. Existing source and workspace storage limits also apply. This local preview is not arbitrary code/SQL, external AI, a live data connector, or a full ETL scheduler. Excel's typed dates may have been extracted with a time suffix; the studio intentionally rejects unsupported forms. Use the separate visual relationship feature for key-based joins.
