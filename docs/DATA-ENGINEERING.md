# Work with your business data

Open Find information (Explore) in Omni. Select the appropriate imported Reference datasets. The original files and their revisions stay intact. Use a new name when creating a derived dataset.

- **Transform data:** preview the selected cleanup steps on an owned, current, structured table. Then explicitly save a new named dataset; data provenance is recorded. Check identifiers and dates before saving.
- **Data relationships:** select two tables and their key columns. Omni compares exact text, preserving leading zeros. Review matched and unmatched records and duplicate-key warnings. The preview does not change either source.
- **Build a SQL database:** choose owned, current structured tables, selected columns, SQL types, identifiers, primary keys and any foreign-key relationships. Preview validation and rows, then download a standalone SQLite database. Data types and key choices require explicit review; identifiers remain text by default. It never exports Omni's account tables or private system records. A downloaded database is a separate copy; store it in a controlled workspace.

Practice flow: remove duplicate rows from a synthetic product file, normalize dates, relate the cleaned products to a store count sheet, and export the two tables with enforced primary-key and foreign-key constraints. Verify leading-zero SKU 00007 is retained, quantities are integers, source bytes have not changed, and an inaccessible or changed dataset cannot be exported.

Scope: local data engineering with existing source permissions. No live POS/AWS connection, external SQL server writes, automated cross-tenant merging or unrestricted SQL execution. A database export is not an encrypted backup. Production deployment, real close acceptance and independent staff usability remain separate gates.
