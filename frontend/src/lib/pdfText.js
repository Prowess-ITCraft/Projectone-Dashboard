/*
  The text of a PDF with where each piece sits on its page. Nothing is drawn and nothing leaves the browser.
  pdf.js is large, so it is only fetched when a PDF is actually being read.
*/
const MAX_PAGES = 30;

async function loadPdfJs() {
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs');
  // browsers parse in a worker, so a large file does not freeze the page; Node (the tests) has none and needs none
  if (typeof Worker !== 'undefined' && !pdfjs.GlobalWorkerOptions.workerSrc) {
    const worker = await import('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url');
    pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  }
  return pdfjs;
}

/* One list per page of { text, x, y, width, size, page }. y grows upwards, as in the PDF itself. */
export async function extractPdfText(bytes) {
  const { getDocument } = await loadPdfJs();
  // pdf.js takes over the buffer it is given, so it gets a copy
  const task = getDocument({ data: new Uint8Array(bytes.slice(0)), verbosity: 0, isEvalSupported: false, disableFontFace: true });
  try {
    const doc = await task.promise;
    const pages = [];
    for (let page = 1; page <= Math.min(doc.numPages, MAX_PAGES); page++) {
      const { items } = await (await doc.getPage(page)).getTextContent();
      pages.push(
        items
          .filter((i) => i.str?.trim())
          .map((i) => ({ text: i.str, x: i.transform[4], y: i.transform[5], width: i.width, size: i.height, page })),
      );
    }
    return pages;
  } finally {
    await task.destroy();
  }
}
