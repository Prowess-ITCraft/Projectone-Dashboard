# 0018. Reading proforma invoice PDFs

Date: 2026-12-10
Status: Accepted. Changes 0009 only in that a proforma invoice PDF is now read; no financial data is, as before.

## Context

The Admin typed every order line of a proforma invoice by hand.

## Decision

- The PDF is read **in the browser** by rules, with `pdfjs-dist` (Apache-2.0), loaded only when a PDF is read. No AI and no service. The server is unchanged.
- The reader (`domain/piReader.js`) produces the shape of the sample extraction, so `extractionToDocument` and the classification rules apply as they are.
- The order table is found by its header words (Sr No, Components or Description, Qty), re-read on each page. Their positions give the columns. It ends at the first "Total" label.
- **What the price and amount columns say is never read**, and nothing after the table is read (0009). The reader only notices whether a line has something there: an unnumbered line with a price of its own, in a row that already has one, is an extra item. It is kept as a specification line, never joined to the name.
- A row's name is its first line plus the lines that continue it: the line before fills the column or ends in a comma, "&", "with" or "and", or the line starts with a plain lower case word. The rest is the specification (scope bullets).
- A line is marked "Please check", with the reason, when it holds an extra item, continues over a page break, or its name and specification were split on a width close to the limit (90% of the column, give or take 3%). The mark goes once a person edits or saves the line, or the lines are confirmed.
- A fully read document has the status "Lines read". If the number, date, a quantity or a description is missing, or row numbers do not run 1, 2, 3, it is "Needs details", says why, and the form opens with what was read. A scan or unknown layout says "Could not read this PDF, please enter the lines by hand". The file is always kept, and reading is given up after 30 seconds. Nothing is confirmed by the reader.
- The number read is used by the duplicate check at upload, so a repeated PI waits for the Admin's decision straight away.
- Only proforma invoices are read, not purchase orders.

## Consequences

- Built from one vendor's template. Another layout is likely to need more header words or rules; until then it falls back to typing.
- The name and specification split is a judgement from line widths; the Admin corrects it in review.
- A missed last row cannot be detected, because totals are not read.
- Tests generate their PDFs (`test/makePdf.js`, `test/makePi.js`); no real document is in the repository.
