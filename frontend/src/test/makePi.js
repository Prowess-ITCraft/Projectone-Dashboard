/*
  An invented proforma invoice laid out like the template the reader knows: the columns Sr No, Components, Qty, Price
  and Amount, a total block and terms after the table. Customer XXXXXX; the products and amounts are made up.
*/
import { makePdf } from './makePdf';

const X = { label: 63, sr: 65, rowNo: 71, description: 87, qty: 398, qtyValue: 404, price: 450, amount: 524, right: 391 };
const at = (x, y, text) => ({ x, y, text });

/* A line long enough to reach the edge of the description column, as a wrapped sentence does */
export const FULL_LINE = 'XXXXXX Windows Setup Installation, Configuration along wide Domain';

export const SERVER_ROW = {
  qty: 1,
  text: ['XXXXXX Tower Server', 'Processor 8 Core', '32 GB memory', '2 x 960 GB disks'],
};
export const SETUP_ROW = { qty: 1, text: [FULL_LINE, 'Setup, User creation and Group Policy'] };
export const CLIENT_ROW = { qty: 9, text: ['XXXXXX Endpoint Protection XDR for Client 1 Year'] };
export const SUPPORT_ROW = {
  qty: 1,
  text: ['XXXXXX one time setup charges', '• Weekly portal check', '• Monthly report'],
};
export const ROWS = [SERVER_ROW, SETUP_ROW, CLIENT_ROW, SUPPORT_ROW];

/*
  The customer block under "Bill To," in the templates the reader knows. `margin` is where the left column starts (63 on
  a Letter page, 18 on a page with a narrow margin). `block` is how much of it the template prints: "basic" name and
  address only, "default" also the contact person and GSTIN, "labelled" every labelled line (email, contact person,
  contact number, GSTIN), "none" no Bill To block at all. The issuer's own block at the top right is printed too when
  `issuer` is true. Everything is invented.
*/
export const ISSUER = { phone: '000 0000 000', email: 'issuer-test@example.invalid', gstin: '99ZZZZZ9999Z9Z9' };
export const CUSTOMER = {
  email: 'contact@xxxxxx.example.invalid',
  phone: '+91 90000 00000',
};

function headFor({ margin, block, issuer }) {
  const x = margin;
  const right = margin === 63 ? 391 : 396;
  const top = [at(250, 694, 'PROFORMA INVOICE')];
  if (issuer)
    top.push(
      at(right, 760, '1/A-1, Example Road, Sample City'),
      at(right, 747, `Ph: ${ISSUER.phone}`),
      at(right, 734, `Email: ${ISSUER.email}`),
      at(right, 721, `GSTIN No: ${ISSUER.gstin}`),
    );
  if (block === 'none') return top;
  const lines = ['Bill To,', 'M/S XXXXXX Limited', 'Plot 1, Example Estate,', 'Sample City 400001'];
  if (block === 'default') lines.push('Contact Person Name: A. Contact', 'GSTIN/UIN : 27AAAAA0000A1Z5');
  if (block === 'labelled') {
    lines.push(
      `Email ID: ${CUSTOMER.email}`,
      'Contact Person Name: A. Contact',
      `Contact Number: ${CUSTOMER.phone}`,
      'GSTIN/UIN : 27AAAAA0000A1Z5',
    );
  }
  return [
    ...top,
    ...lines.map((text, i) => at(x, 678 - i * 13, text)),
    at(x, 678 - lines.length * 13 - 20, 'Ship To,'),
    at(x, 678 - lines.length * 13 - 33, 'M/S XXXXXX Limited'),
  ];
}

const tableHeader = (y) => [
  at(X.sr, y, 'Sr No'),
  at(210, y, 'Components'),
  at(X.qty, y, 'Qty'),
  at(X.price, y, 'Price'),
  at(X.amount, y, 'Amount'),
];

/*
  `pages` is a list of pages, each a list of rows { no?, qty, text, extra? }. `extra` names the line of `text` that has
  a price of its own. A row with `continued` has no number or quantity: its text carries on from the page before.
  `number` and `date` can be left empty.
*/
export function makePi({
  pages = [ROWS],
  number = 'TEST/PI/0001',
  date = '5th March, 2026',
  trailingHeaderPage = false,
  margin = 63,
  block = 'default',
  issuer = true,
} = {}) {
  const head = headFor({ margin, block, issuer });
  const right = margin === 63 ? X.right : 396;
  let no = 0;
  const built = pages.map((rows, i) => {
    const out =
      i === 0
        ? [
            ...head,
            at(right, 645, `Date : ${date}`),
            at(right, 632, `PI Ref No: ${number}`),
            at(right, 619, 'Quote Ref No: TEST/Q/0001'),
            at(right, 560, 'PO Date : 04-03-2026'),
            at(right, 547, 'PO No : TEST-PO-1'),
            ...tableHeader(500),
          ]
        : tableHeader(760);
    let y = i === 0 ? 485 : 745;
    for (const row of rows) {
      if (!row.continued) {
        no = row.no ?? no + 1;
        out.push(at(X.rowNo, y, String(no)));
        if (row.qty !== null) out.push(at(X.qtyValue, y, String(row.qty)));
        out.push(at(X.price, y, '11,111.00'), at(X.amount, y, '22,222.00'));
      }
      for (const [k, text] of row.text.entries()) {
        out.push(at(X.description, y, text));
        // an extra item has no row number but a price of its own
        if (k > 0 && row.extra === text) out.push(at(X.price, y, '44,444.00'), at(X.amount, y, '55,555.00'));
        y -= 13;
      }
    }
    if (i === pages.length - 1) {
      out.push(
        at(473, y - 10, 'Total:'),
        at(520, y - 10, '33,333.00'),
        at(450, y - 23, 'GST @ 18%:'),
        at(443, y - 36, 'Grand Total:'),
        at(X.label, y - 60, 'Terms & Conditions:'),
        at(X.label, y - 73, '• Payment in advance'),
        at(X.label, y - 99, 'Bank Name: XXXXXX Bank'),
        at(X.label, y - 112, 'A/C No.: 000011112222'),
      );
    }
    return out;
  });
  if (trailingHeaderPage) built.push(tableHeader(760));
  return makePdf(built);
}
