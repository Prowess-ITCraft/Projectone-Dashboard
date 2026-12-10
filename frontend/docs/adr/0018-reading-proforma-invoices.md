# 0018. Reading proforma invoice PDFs

Date: 2026-12-10
Status: Accepted. Changes 0009 only in that a proforma invoice PDF is now read; no financial data is, as before.

## Context

The Admin typed every order line of a proforma invoice by hand.

## Decision

- The PDF is read **in the browser** by rules, with `pdfjs-dist` (Apache-2.0), loaded only when a PDF is read. No AI and no service. The server is unchanged.
- The reader (`domain/piReader.js`) produces the shape of the sample extraction, so `extractionToDocument` and the classification rules apply as they are.
- The order table is found by its header words (Sr No, Components or Description, Qty), re-read on each page. Their positions give the columns. It ends at the first "Total" label.
- **Price and amount columns are never looked at**, and nothing after the table is read (0009).
- A row's name is its first line plus the lines that continue it: the line before fills the column or ends in a comma, "&", "with" or "and", or the line starts with a plain lower case word. The rest is the specification (scope bullets).
- A fully read document has the status "Lines read". If the number, date, a quantity or a description is missing, or row numbers skip, it is "Needs details" and the form opens with what was read. A scan or unknown layout says "Could not read this PDF, please enter the lines by hand". The file is always kept. Nothing is confirmed by the reader.
- Only proforma invoices are read, not purchase orders.

## Consequences

- Built from one vendor's template. Another layout is likely to need more header words or rules; until then it falls back to typing.
- The name and specification split is a judgement from line widths; the Admin corrects it in review.
- A missed last row cannot be detected, because totals are not read.
- Tests generate their PDFs (`test/makePdf.js`, `test/makePi.js`); no real document is in the repository.
