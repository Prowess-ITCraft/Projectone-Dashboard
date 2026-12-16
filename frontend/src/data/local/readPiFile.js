import { readCustomer, readPi } from '@/domain/piReader';

const startsLikeAPdf = (bytes) => new TextDecoder().decode(new Uint8Array(bytes.slice(0, 5))) === '%PDF-';

/* A file that takes longer than this is given up on, so a stuck reader can never hold up creating a project */
export const READ_TIMEOUT_MS = 30000;

function within(ms, work) {
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('Reading the PDF took too long.')), ms);
  });
  return Promise.race([work, limit]).finally(() => clearTimeout(timer));
}

/*
  Reads an uploaded PDF as a proforma invoice, in the browser. A file that cannot be read for any reason (damaged,
  locked, a scan, the reader failing to load or never finishing) gives no extraction; it never stops the upload.
*/
export async function readPiFile(bytes, { timeout = READ_TIMEOUT_MS } = {}) {
  try {
    if (!startsLikeAPdf(bytes)) return { extraction: null, problems: [] };
    const read = async () => {
      const { extractPdfText } = await import('@/lib/pdfText');
      return readPi(await extractPdfText(bytes));
    };
    return await within(timeout, read());
  } catch {
    return { extraction: null, problems: [] };
  }
}

/*
  The customer details in the "Bill To" block of a PDF, read in the browser the moment it is chosen. Nothing is saved or
  sent anywhere. Null when there is nothing to read (not a PDF, a scan, no block, a reader that fails or never finishes).
*/
export async function readPiCustomerFile(bytes, { timeout = READ_TIMEOUT_MS } = {}) {
  try {
    if (!startsLikeAPdf(bytes)) return null;
    const read = async () => {
      const { extractPdfText } = await import('@/lib/pdfText');
      return readCustomer(await extractPdfText(bytes));
    };
    return await within(timeout, read());
  } catch {
    return null;
  }
}
