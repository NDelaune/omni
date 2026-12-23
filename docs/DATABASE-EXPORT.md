# Build a standalone SQLite database

In **Find information**, open **Database export → Build SQL database**. Add your own
imported structured datasets, select the columns you need, choose SQL table and
column names, set data types, and optionally choose a primary key per table. If
one table refers to another, add a foreign-key relationship pointing to the
other table's primary key. Preview the database before selecting **Download
SQLite database**.

- Only the signed-in user's **owned** imported sources, active versions, and
  configured visible table ranges are eligible. Shared file access is not
  permission to create a durable database copy. An import warning, changed
  revision, or withdrawn workspace key blocks the export.
- Names must use ASCII letters, digits, and underscores, start with a letter or
  underscore, and not start with `sqlite_`. Table and column names are unique
  within their respective scopes regardless of capitalization.
- TEXT is the default. Keep SKU, barcode, postal codes, exact decimal money
  strings and date strings as text. No inference or trimming changes leading
  zeros. INTEGER is a signed 64-bit whole number; padded IDs and out-of-range
  values are rejected. REAL stores an approximate binary floating-point number;
  non-finite values and decimals that would visibly change on round-trip
  conversion are refused. Use integer minor units or exact text for money.
  Primary keys must use TEXT or INTEGER.
- Blank cells become SQL NULL. Duplicate, blank or missing primary-key values
  fail validation. Foreign keys must use the same type as a selected primary
  key, and each non-null reference must exist in the exported parent table.
- Hidden rows and labeled total/subtotal rows are skipped and counted in the
  preview. Invalid source rows and selected formulas block export. Inspect the
  source's configured range and confirm it covers the intended records.
- The preview shows column mappings, keys, relationships, all validated row
  counts, and up to five sample rows; long sample values are shortened on
  screen, not in the downloaded database. Changing/configuring data requires
  a new preview. The authorization receipt is host-process-local and bound to
  the account, exact schema, source versions and data.
- Limits: eight datasets, 40 selected columns per table, 24 relationships,
  12,000 rows and 160,000 selected cells total, 12 MiB of selected text and a
  16 MiB SQLite output. Output uses STRICT SQL tables with bound parameters,
  foreign-key checks and an integrity check. No user-supplied SQL runs.
- Download produces a separate, ordinary unencrypted SQLite file containing
  only the selected tables; it does not contain Omni accounts, credentials,
  source documents, or system records. It creates no saved derived source and
  leaves the original imports untouched. After download, Omni cannot enforce
  its access controls on that copy. Keep it local and protect it as you would
  the original business data. Use `PRAGMA foreign_keys=ON` when opening SQLite
  with other software to enforce the declared relationships on writes.

This feature emits a SQLite database, not a PostgreSQL/SQL Server dump or a
live data synchronization system. A supported Python build with SQLite STRICT
tables and database serialization is required. It was tested with synthetic
data only.
