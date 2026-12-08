# Synthetic close drills

These records are fictional and are not business acceptance. Use a fresh database for each close. Never copy a business reference or exported result here.

## December: walk the existing sample

1. Launch Omni against a new database. Select **Load example workspace** and save a baseline export.
2. In **Exceptions**, preview and confirm the documented W-42 supplier alias. Use **Trace** on each PO line. The [hand-checked answer key](../ANSWER-KEY.md) explains the four rows behind the 24-unit shortage and why line 20 is unknown.
3. Export evidence JSON from **Reports**. Use it together with `december-reference.csv` in the comparison command below. This built-in synthetic sample uses legacy file declarations; real pilots should set a warehouse and close scope.
4. Reimport the same sources with unchanged version/settings and confirm values and evidence are reproducible.

## October: give the second operator a separate close

1. Start with another new database. Set close scope for October 1–31, 2026, with **East** and **West**; the synthetic source period is UTC.
2. Import `october-orders.csv` as orders. Import `october-receipts-east.csv` as receipts using the full period for **East** and map the warehouse and kind fields. Export the baseline. With West missing, all final balances must be unknown.
3. Import `october-receipts-west.csv` as a full header-only receipt export, scoped to West for the entire period. In **Reports**, confirm that East has a receipt export and West has explicitly declared zero. Reimport the exact same sources with unchanged settings and verify stable totals.
4. Check these figures **before** comparing Omni's output: line 10 orders 30 units and has a 21-unit receipt minus a 2-unit supplier return, leaving **11**. Line 20 orders and receives 8, leaving **0**. Line 30 orders 5 and receives 7, leaving **−2**. Confirm that exported lines match `october-reference.csv`.

## Compare locally

Export JSON from Omni first. Set the output to a new file inside the approved workspace. On Windows, use `py` in place of `python3` if needed.

```sh
python3 pilot_compare.py --reference examples/pilot/october-reference.csv --report /approved/omni-reconciliation.json --output /approved/october-comparison.json
```

The CSV uses `supplier,po,line,sku,outstanding,unit`. Use base units and write `Unknown` explicitly when there is no reference balance. Keep text identifiers, including leading zeros. Keys match literally after trimming whitespace. Provide a nonzero `--tolerance` only if the buyer set it before import; differences at or below it are still listed. Exit 0 means the machine checks passed, 1 means the comparison was blocked, and 2 means an input or output error. Unknown agreements are counted separately from exact numeric matches. The tool checks line-level results and coverage only; it does not sign off on files, trace evidence, elapsed effort, or the purchasing close.
