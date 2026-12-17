export const DOCUMENT_TYPES = { pi: 'Proforma invoice', po: 'Purchase order', prismsuite: 'PrismSuite report' };

/* Shown (and sent by the server as pi_locked) when someone tries to remove the PI or PO a project was made from */
export const PI_LOCKED = 'The PI cannot be removed after the project is created.';

/*
  The first thing an order document still needs before its details can be saved, top to bottom as the form shows it, or
  null. `message` says what is wrong and `prompt` names the field. `field` is 'number', 'date', 'title' or 'qty' (none
  when there is no line at all); `line` is the index of the line it is on.
*/
export function missingDetail(header, lines) {
  if (!header.number?.trim())
    return { field: 'number', message: 'Enter the document number.', prompt: 'Please fill in the document number.' };
  if (!header.date) return { field: 'date', message: 'Enter the document date.', prompt: 'Please fill in the document date.' };
  if (!lines.length) return { message: 'Add at least one order line.', prompt: 'Please add an order line.' };
  for (const [line, l] of lines.entries()) {
    const no = line + 1;
    if (!l.title?.trim())
      return { field: 'title', line, message: `Line ${no} needs a description.`, prompt: `Please fill in the description of line ${no}.` };
    if (!(Number(l.qty) > 0))
      return {
        field: 'qty',
        line,
        message: `Line ${no} needs a quantity above zero.`,
        prompt: `Please fill in a quantity above zero for line ${no}.`,
      };
  }
  return null;
}

/*
  Turns the JSON a parser produced (the shape of the sample extractions) into a document record plus raw lines.
  The extraction's own kind, module and pairing fields are ignored: classification is done by the rules, and the
  extraction's values are what the tests compare the rules against. Project One holds no financial data, so rates,
  amounts, totals, payment terms and bank details in an extraction are never read, even when the file carries them.
*/
export function extractionToDocument(json) {
  if (json.document_type === 'prismsuite') {
    return {
      document: {
        type: 'prismsuite',
        number: '',
        date: json.date ?? '',
        issuer: 'PrismSuite',
        billTo: { name: json.customer ?? '', address: json.location_printed ?? '', gstin: '', contact: '', email: '' },
        recommendations: [...(json.recommendations ?? [])],
      },
      lines: [],
    };
  }
  const isPi = json.document_type === 'pi';
  const callConfirmation = /call confirmation/i.test(json.po_number ?? '');
  return {
    document: {
      type: json.document_type,
      number: json.number ?? '',
      date: json.date ?? '',
      issuer: json.issuer ?? '',
      poNumber: callConfirmation ? '' : (json.po_number ?? ''),
      poType: callConfirmation ? 'call_confirmation' : json.po_number ? 'po' : '',
      poDate: json.po_date ?? '',
      quoteRef: json.quote_ref ?? '',
      referencePi: json.reference_pi ?? '',
      referencePiDate: json.reference_pi_date ?? '',
      billTo: isPi
        ? {
            name: json.customer?.name ?? '',
            address: json.customer?.address ?? '',
            gstin: json.customer?.gstin ?? '',
            contact: json.customer?.contact ?? '',
            email: json.customer?.email ?? '',
            phone: json.customer?.phone ?? '',
          }
        : { name: json.issuer ?? '', address: '', gstin: '', contact: '', email: '', phone: '' },
      recommendations: [],
    },
    lines: (json.lines ?? []).map((l) => ({
      no: l.no,
      title: l.title,
      qty: l.qty,
      scopeItems: [...(l.scope_items ?? [])],
      supportScope: l.support_scope === true,
      perEndpoint: l.per_endpoint === true,
      // set by the PI reader on a line it was unsure about
      ...(l.check && { readCheck: l.check }),
    })),
  };
}
