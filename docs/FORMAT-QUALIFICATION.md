# Synthetic document-format qualification

This is test evidence, not buyer acceptance or a claim that Omni reconstructs
arbitrary document layouts. Run the isolated fixtures from the repository root:

```sh
python -m unittest discover -s tests -p test_document_qualification.py -v
```

The test creates all files from synthetic data. It runs the normal preview,
import, report export, and source download through the application boundary.

| Input pattern | Verified behavior | Operator action or limit |
|---|---|---|
| Multi-page DOCX order with a hard page break, print-repeating headers, and a superseded table | Omni retains the original file and structural rows. Selecting the approved table imports only that table. Its merged total footer is excluded by the subtotal label. | Select the buyer-approved table. Omni does not infer which revision is authoritative, combine multiple tables, reconstruct printed pagination, or expand merged data cells. If a header is physically duplicated as a row, the preview exposes it but does not recognize it as a header. Keep that source reference-only or use an approved clean export. |
| XLSX receiving sheet with a print-repeat header, manual print break, and merged total footer | The three individual receipts are retained, SKU number formatting preserves `00042`, and the labeled merged subtotal is excluded. The report lists the receipt row ranges. | Use a single approved sheet and map actual line values. Print settings are not rows. A merged subtotal works because of its label; merged data values are not propagated to adjacent rows or columns. |
| Text PDF self-labeled “Page 1 of 2” containing ambiguous quantity `1?` | Omni exposes the text and locator **Page 1** as reference evidence. The same file cannot be imported as orders or receipts. Its ambiguous quantity does not affect the report. | Confirm missing pages and quantity from an authoritative source. Omni does not infer page completeness, reconstruct PDF line items, or perform OCR. |

## Hand-checked answer

For supplier **Merewick**, `PO-Q17` line `10`, the approved DOCX table orders
**10 cases of 12 = 120 units** at **Table 5, row 2**. The superseded eight-case
line is not used. Workbook lines **A2:H2**, **A3:H3** and **A4:H4** record
**48 + 36 + 12 = 96 units**, leaving **24 units outstanding**. The report traces
the four original locations. Neither the labeled total (96) nor the PDF
quantity contributes to the balance.

Before describing support for business files, repeat this test with buyer-approved
representative files and open the originals at the cited locations. A Word
locator identifies an XML body table and its row, not a printed page number.
