# Flat JSON and XML files

Omni supports a portable table in either of these shapes. Import it like CSV, then select a record type and check the column mapping. Scope an orders/receipts run using the existing source declarations. Omni does not infer dates, currencies, inventory units or field meanings from the file format.

```json
[
  {"supplier":"Cove Sample","po":"PO-8","line":"10","sku":"00007","quantity":12.10,"unit":"each"}
]
```

```xml
<records>
  <record>
    <supplier>Cove Sample</supplier><po>PO-8</po><line>10</line>
    <sku>00007</sku><event>S1</event><quantity>5.10</quantity><unit>each</unit>
    <warehouse>East</warehouse>
  </record>
</records>
```

**Evidence.** Omni retains the original file and cites `Record 1`, `Record 2`, and so on. Use strings for identifiers such as `"00007"`. JSON decimal text is retained without binary-float rounding; the reconciliation engine still requires its normal plain decimal quantities and units. Fields omitted from a sparse object and JSON null values appear blank, not zero.

**Limits.** Use one nonempty array of flat JSON objects, or one XML `records` element containing flat `record` elements with scalar children. Nested objects or arrays, duplicate or ambiguous field names, XML attributes or namespaces, and empty exports are unsupported. For a declared zero-receipts source use a scoped header-only CSV or supported spreadsheet. The same file size, row, column and cell limits as other formats apply. Importing an approved portable file does not verify a live vendor connector.
