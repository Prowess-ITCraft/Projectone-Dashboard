export const megabytes = (bytes) => `${Math.round(bytes / (1024 * 1024))} MB`;
const extensionOf = (name) => (/\.([a-z0-9]+)$/i.exec(name ?? '')?.[1] ?? '').toLowerCase();

/* The files the picker offers: JPG, PNG, HEIC and PDF. The server checks the real content as well. */
export const ACCEPT = '.jpg,.jpeg,.png,.heic,.heif,.pdf,image/jpeg,image/png,image/heic,image/heif,application/pdf';

/* Why a file cannot be added, or undefined. Quick feedback only: the server decides. */
export function evidenceProblem(file, limits, haveCount, extra = 0, place = 'A step') {
  if (!limits.accepted.includes(extensionOf(file.name))) return `${file.name}: only ${limits.acceptedText} files can be added.`;
  if (file.size > limits.maxBytes) return `${file.name} is larger than ${megabytes(limits.maxBytes)}.`;
  if (haveCount + extra >= limits.maxFiles) return `${place} can have at most ${limits.maxFiles} files.`;
  return undefined;
}
