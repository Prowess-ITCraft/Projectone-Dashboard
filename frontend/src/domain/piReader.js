/*
  Reads a proforma invoice from the positioned text of its PDF, by rules only, into the same shape as the sample
  extraction (data/fixtures/pi_sample.json), so extractionToDocument and the classification rules treat it the same.

  The order table is found by its header words, and their positions give the columns: row number, description and
  quantity. Project One holds no financial data (docs/adr/0009): what the price and amount columns say is never read
  (only whether a line has something there, to spot an extra item), and the table ends at the first "Total" label, so
  totals, taxes, terms and bank details are never reached.
*/
export const UNREADABLE_MESSAGE = 'Could not read this PDF, please enter the lines by hand';
/* Recorded on a document this reader filled in */
export const PI_READER = { name: 'pi reader', version: '1' };

/* A PDF with less text than this is a picture of a page (a scan) */
const MIN_TEXT = 40;
/* Text pieces whose baselines are this close are on the same visual line */
const SAME_LINE = 3;
/* A line of a description that fills this much of its column wraps onto the next line */
const RUNS_TO_EDGE = 0.9;
/* This close to RUNS_TO_EDGE, the width alone cannot tell a wrapped line from a short one */
const UNSURE_MARGIN = 0.03;
const CONTINUES = /(,|&|\bwith|\band)\s*$/i;
/* A line that starts with a plain lower case word is the middle of a sentence ("iDRAC" and the like are not) */
const MID_SENTENCE = /^[a-z]+(\s|,|$)/;
const BULLET = /^\s*[•●▪◦‣∙·*\-–\uf0b7\uf0a7\uf0d8]\s*/;

const SR_HEADER = /^\s*s[rl]\b\.?/i;
const DESCRIPTION_HEADER = /\b(components?|description)\b/i;
const QTY_HEADER = /^\s*(qty|quantity)\b/i;
const ROW_NUMBER = /^\s*(\d{1,3})\s*\.?\s*$/;
const QUANTITY = /^\s*\d+(\.\d+)?\s*$/;
const TOTAL_LABEL = /^\s*(sub[\s-]*|grand\s+)?total\b\s*(:|$)/i;
const TERMS = /^\s*terms\s*(&|and)/i;

/* Why a line asks the Admin to "Please check" it */
export const CHECK_REASONS = {
  extraItem: 'An extra item with its own price is listed in this row. It is kept in the specification.',
  split: 'Not sure where the item name ends and the specification starts.',
  pageBreak: 'This row continues over a page break.',
};

/* Pieces of text joined left to right, with a space where the page shows a gap */
function join(cells) {
  let out = '';
  let end = null;
  for (const c of cells) {
    if (end !== null && c.x - end > 1) out += ' ';
    out += c.text;
    end = c.x + c.width;
  }
  return out.replace(/\s+/g, ' ').trim();
}

/* The visual lines of one page, top to bottom, each with its pieces left to right */
export function toLines(items) {
  const lines = [];
  for (const item of [...items].sort((a, b) => b.y - a.y || a.x - b.x)) {
    const line = lines.at(-1);
    if (line && line.y - item.y <= SAME_LINE) line.cells.push(item);
    else lines.push({ y: item.y, cells: [item] });
  }
  lines.forEach((l) => {
    l.cells.sort((a, b) => a.x - b.x);
    l.text = join(l.cells);
  });
  return lines;
}

/* The columns of the order table when this line is its header, else null */
function headerColumns({ cells }) {
  const sr = cells.find((c) => SR_HEADER.test(c.text));
  const qty = cells.find((c) => QTY_HEADER.test(c.text));
  if (!sr || !qty || !cells.some((c) => DESCRIPTION_HEADER.test(c.text))) return null;
  const next = cells.find((c) => c.x > qty.x);
  return { description: sr.x + 15, quantity: qty.x - 10, end: next ? (qty.x + next.x) / 2 : qty.x + 30 };
}

/*
  The rows of the order table, across all pages: { no, qty, priced, pageBreak, text: [{ value, fill, extra }] }. `extra`
  marks an unnumbered line with a price of its own, in a row whose first line already has one.
*/
function tableRows(pages) {
  const rows = [];
  for (const [page, items] of pages.entries()) {
    // the header repeats on each page, sometimes with nothing under it, and the columns are read from it each time
    let columns = null;
    for (const line of toLines(items)) {
      const header = headerColumns(line);
      if (header) {
        columns = header;
        continue;
      }
      if (!columns) continue;
      if (line.cells.some((c) => c.x > columns.description + 40 && TOTAL_LABEL.test(c.text)) || TERMS.test(line.text)) return rows;

      const number = line.cells.find((c) => c.x < columns.description && ROW_NUMBER.test(c.text));
      const priced = line.cells.some((c) => c.x >= columns.end && /\d/.test(c.text));
      if (number) rows.push({ no: Number(ROW_NUMBER.exec(number.text)[1]), qty: null, priced, page, pageBreak: false, text: [] });
      const row = rows.at(-1);
      if (!row) continue;
      const description = line.cells.filter((c) => c.x >= columns.description && c.x < columns.quantity);
      if (description.length) {
        const left = description[0].x;
        const right = Math.max(...description.map((c) => c.x + c.width));
        row.text.push({
          value: join(description),
          fill: (right - left) / (columns.quantity - left),
          extra: !number && priced && row.priced,
        });
        if (page !== row.page) row.pageBreak = true;
      }
      const qty = line.cells.find((c) => c.x >= columns.quantity && c.x < columns.end && QUANTITY.test(c.text));
      if (qty && row.qty === null) row.qty = Number(qty.text);
    }
  }
  return rows;
}

/*
  The item name is the first line of a row plus the lines that continue it: the line before runs to the edge of the
  column or ends in a comma, "&", "with" or "and", or the line itself starts mid sentence. Everything from the first
  other line, bullet or extra item is the specification. `unsure` is true when only a width close to the limit decided.
*/
export function splitNameAndScope(text) {
  let n = 1;
  let unsure = false;
  for (; n < text.length; n++) {
    const before = text[n - 1];
    const line = text[n];
    if (line.extra || BULLET.test(line.value)) break;
    if (CONTINUES.test(before.value) || MID_SENTENCE.test(line.value)) continue;
    if (Math.abs(before.fill - RUNS_TO_EDGE) <= UNSURE_MARGIN) unsure = true;
    if (before.fill < RUNS_TO_EDGE) break;
  }
  return {
    title: text
      .slice(0, n)
      .map((t) => t.value)
      .join(' '),
    scope: text
      .slice(n)
      .map((t) => t.value.replace(BULLET, '').trim())
      .filter(Boolean),
    unsure,
  };
}

/* What is wrong with the row numbers, which must run 1, 2, 3: one short sentence for each problem */
export function rowNumberProblems(numbers) {
  const seen = new Set(numbers);
  const list = (rows) => `${rows.length === 1 ? 'Row' : 'Rows'} ${rows.join(', ')}`;
  const repeated = [...seen].filter((n) => numbers.indexOf(n) !== numbers.lastIndexOf(n));
  const missing = [];
  for (let n = 1; n < Math.max(0, ...numbers) && missing.length <= 5; n++) if (!seen.has(n)) missing.push(n);
  const problems = [];
  if (missing.length > 5) problems.push('Rows out of order.');
  else if (missing.length) problems.push(`${list(missing)} missing.`);
  if (repeated.length) problems.push(`${list(repeated)} repeated.`);
  if (!problems.length && numbers.some((n, i) => n !== i + 1)) problems.push('Rows out of order.');
  return problems;
}

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const DATE = String.raw`(\d{1,2}(?:st|nd|rd|th)?[\s-]+[A-Za-z]{3,9}\.?,?[\s-]*\d{4}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})`;

/* "10th July, 2024" or "10-07-2024" (day first) as 2024-07-10, or '' when it is not a real date */
export function toIsoDate(value) {
  const text = String(value ?? '');
  const words = /(\d{1,2})(?:st|nd|rd|th)?[\s-]+([A-Za-z]{3})[A-Za-z]*\.?,?[\s-]*(\d{4})/.exec(text);
  const numbers = /(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})/.exec(text);
  if (!words && !numbers) return '';
  const [, d, m, y] = words ?? numbers;
  const month = words ? MONTHS.indexOf(m.toLowerCase()) + 1 : Number(m);
  const date = new Date(Date.UTC(Number(y), month - 1, Number(d)));
  const real = month >= 1 && date.getUTCMonth() === month - 1 && date.getUTCDate() === Number(d);
  return real ? date.toISOString().slice(0, 10) : '';
}

const found = (lines, pattern) => {
  for (const line of lines) {
    const match = pattern.exec(line.text);
    if (match) return match[1].trim();
  }
  return '';
};

/* The labels of the right hand column (date and references), where the customer's block ends */
const RIGHT_COLUMN = /^\s*(date|pi\s*ref|quote\s*ref|po\s*(no|date))\b/i;
const PHONE_LABEL = /^(contact\s*(number|no\b\.?|phone|mobile|mob\b\.?|tel\b\.?)|phone|mobile|mob\b\.?|tel\b\.?|ph\b\.?)\s*[:.-]/i;
const MIN_PHONE_DIGITS = 6;

/* A phone number as written ("+91 98765 43210"), kept only when it has enough digits to be one */
function cleanPhone(value) {
  const text = String(value ?? '')
    .replace(/[^\d+()\-/ ]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return text.replace(/\D/g, '').length >= MIN_PHONE_DIGITS ? text : '';
}

/*
  The "Bill To" block: the lines under the label in the left hand column, up to "Ship To" or the greeting. The column
  ends where the right hand column (date, references) starts, whatever the page margin is. The block at the top right
  of the page is the issuer's own and is above the label and in the other column, so it is never read.
*/
function billTo(lines) {
  const customer = { name: '', address: '', gstin: '', contact: '', email: '', phone: '' };
  const at = lines.findIndex((l) => l.cells.some((c) => /^\s*bill\s*to\b/i.test(c.text)));
  if (at === -1) return customer;
  const label = lines[at].cells.find((c) => /^\s*bill\s*to\b/i.test(c.text));
  const right = lines.flatMap((l) => l.cells).filter((c) => c.x > label.x + 150 && RIGHT_COLUMN.test(c.text));
  const edge = right.length ? Math.min(...right.map((c) => c.x)) - 5 : label.x + 250;
  const address = [];
  for (const line of lines.slice(at + 1)) {
    const text = join(line.cells.filter((c) => c.x >= label.x - 5 && c.x < edge));
    if (/^(ship\s*to|dear\b|please\b|s[rl]\b)/i.test(text)) break;
    if (!text) continue;
    const field = (pattern) => pattern.exec(text)?.[1]?.trim();
    if (!customer.name) customer.name = text;
    else if (/^e-?mail/i.test(text)) customer.email = field(/:\s*(\S+@\S+)/) ?? '';
    else if (/^contact\s*person/i.test(text)) customer.contact = field(/:\s*(.+)$/) ?? '';
    else if (PHONE_LABEL.test(text)) customer.phone = customer.phone || cleanPhone(field(/[:.-]\s*(.+)$/));
    else if (/^contact/i.test(text)) continue;
    else if (/^gstin/i.test(text)) customer.gstin = field(/:\s*([0-9A-Z]{15})/i) ?? '';
    else address.push(text.replace(/,$/, ''));
  }
  return { ...customer, address: address.join(', ') };
}

/*
  The customer's details from the "Bill To" block of the first page, or null when there is none to read: a scan (no
  text) or a page without the block. It needs no order table, so it works on a PI the line reader cannot read.
*/
export function readCustomer(pages) {
  const characters = pages.flat().reduce((n, i) => n + i.text.replace(/\s/g, '').length, 0);
  if (characters < MIN_TEXT || !pages[0]) return null;
  const customer = billTo(toLines(pages[0]));
  return Object.values(customer).some(Boolean) ? customer : null;
}

/*
  `pages` is what extractPdfText returns. Returns { extraction, problems }. `extraction` is null when the file could
  not be read at all (a scan, or no order table). `problems` lists what the Admin has to fill in or check.
*/
export function readPi(pages) {
  const unreadable = { extraction: null, problems: [] };
  const characters = pages.flat().reduce((n, i) => n + i.text.replace(/\s/g, '').length, 0);
  if (characters < MIN_TEXT) return unreadable;
  const rows = tableRows(pages);
  if (!rows.length) return unreadable;

  const first = toLines(pages[0]);
  const number = found(first, /\bPI\s*(?:Ref(?:erence)?\.?\s*)?(?:No|Number)\s*[.:#]+\s*(\S+)/i);
  const date = toIsoDate(found(first, new RegExp(String.raw`(?<!PO\s*)\bDate\s*:\s*${DATE}`, 'i')));
  const lines = rows.map((row) => {
    const { title, scope, unsure } = splitNameAndScope(row.text);
    const check = [
      row.text.some((t) => t.extra) && CHECK_REASONS.extraItem,
      unsure && CHECK_REASONS.split,
      row.pageBreak && CHECK_REASONS.pageBreak,
    ].filter(Boolean);
    return {
      no: row.no,
      title,
      qty: row.qty ?? '',
      scope_items: scope,
      support_scope: false,
      ...(check.length && { check: check.join(' ') }),
    };
  });

  const problems = [];
  if (!number) problems.push('The PI number was not found.');
  if (!date) problems.push('The PI date was not found.');
  problems.push(...rowNumberProblems(lines.map((l) => l.no)));
  const noName = lines.filter((l) => !l.title).map((l) => l.no);
  if (noName.length) problems.push(`No description was read for line ${noName.join(', ')}.`);
  const noQty = lines.filter((l) => !(l.qty > 0)).map((l) => l.no);
  if (noQty.length) problems.push(`No quantity was read for line ${noQty.join(', ')}.`);

  return {
    extraction: {
      document_type: 'pi',
      issuer: '',
      number,
      date,
      quote_ref: found(first, /\bQuote\s*Ref(?:erence)?\.?\s*(?:No)?\s*[.:#]+\s*(\S+)/i),
      po_number: found(first, /\bPO\s*No\s*[.:#]+\s*(\S+)/i),
      po_date: toIsoDate(found(first, new RegExp(String.raw`\bPO\s*Date\s*:\s*${DATE}`, 'i'))),
      customer: billTo(first),
      lines,
    },
    problems,
  };
}
