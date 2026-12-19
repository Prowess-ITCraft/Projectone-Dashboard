export const LOOKUP_VIEWS = [
  ['departments', 'Departments'],
  ['users', 'Users'],
  ['groups', 'Groups'],
  ['folders', 'Folders'],
  ['rights', 'Rights'],
  ['policies', 'Policies'],
  ['full', 'Full sheet'],
];
export const FIREWALL_POLICY = 'firewall_policy';
export const FIREWALL_POLICY_VIEWS = [
  ['summary', 'Summary'],
  ['policy_groups', 'Policy groups'],
  ['vpn', 'VPN / WFH'],
  ['full', 'Full sheet'],
];
export const NOT_UPLOADED = 'The lookup table is not uploaded yet. Ask the Admin.';
export const POLICY_NOT_UPLOADED = 'The firewall policy sheet is not uploaded yet. Ask the Admin.';
export const MAX_LOOKUP_BYTES = 5 * 1024 * 1024;

/* Why a file cannot be sent, or undefined. Quick feedback only: the server decides. */
export function lookupFileProblem(file) {
  if (!/\.(xlsx|csv)$/i.test(file.name)) return 'Only .xlsx and .csv files are accepted. Save the sheet as one of them first.';
  if (file.size > MAX_LOOKUP_BYTES) return 'This file is larger than 5 MB.';
  return undefined;
}
