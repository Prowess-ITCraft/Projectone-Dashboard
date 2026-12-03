export const LOOKUP_VIEWS = [
  ['departments', 'Departments'],
  ['users', 'Users'],
  ['groups', 'Groups'],
  ['folders', 'Folders'],
  ['rights', 'Rights'],
  ['policies', 'Policies'],
  ['full', 'Full sheet'],
];
export const NOT_UPLOADED = 'The lookup table is not uploaded yet. Ask the Admin.';
export const MAX_LOOKUP_BYTES = 5 * 1024 * 1024;

/* Why a file cannot be sent, or undefined. Quick feedback only: the server decides. */
export function lookupFileProblem(file) {
  if (!/\.xlsx$/i.test(file.name)) return 'Only an .xlsx file is accepted. Save the sheet as .xlsx first.';
  if (file.size > MAX_LOOKUP_BYTES) return 'This file is larger than 5 MB.';
  return undefined;
}
