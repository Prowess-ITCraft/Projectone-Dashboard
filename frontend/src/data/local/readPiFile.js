import { readPi } from '@/domain/piReader';

const startsLikeAPdf = (bytes) => new TextDecoder().decode(new Uint8Array(bytes.slice(0, 5))) === '%PDF-';

/*
  Reads an uploaded PDF as a proforma invoice, in the browser. A file that cannot be read for any reason (damaged,
  locked, a scan, the reader failing to load) gives no extraction; it never stops the upload.
*/
export async function readPiFile(bytes) {
  try {
    if (!startsLikeAPdf(bytes)) return { extraction: null, problems: [] };
    const { extractPdfText } = await import('@/lib/pdfText');
    return readPi(await extractPdfText(bytes));
  } catch {
    return { extraction: null, problems: [] };
  }
}
