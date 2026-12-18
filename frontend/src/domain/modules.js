/*
  Module types and the keyword rules that map an order line to one. Both are data, seeded into storage so an
  Admin screen can edit them later (context pack 06, section 6). `procedure` says whether a documented procedure exists.
  `perProject` marks software and services: a project has one module of that type however many lines sell it. The
  other types are physical or virtual machines, with one module for each.
*/
export const MODULE_TYPES = {
  server: { label: 'Server', procedure: true },
  domain_controller: { label: 'Domain controller', procedure: true },
  firewall: { label: 'Firewall', procedure: true },
  nas: { label: 'NAS', procedure: true },
  eps: { label: 'Endpoint protection', procedure: true, perProject: true },
  backup_software: { label: 'Backup software', procedure: false, perProject: true },
  cloud_backup: { label: 'Cloud backup', procedure: false, perProject: true },
  hosted_dr: { label: 'Hosted disaster recovery', procedure: false, perProject: true },
  network_router: { label: 'Router', procedure: false },
  network_switch: { label: 'Managed switch', procedure: false },
  access_switch: { label: 'Access switch', procedure: false },
  pam: { label: 'Privileged access (PAM)', procedure: false, perProject: true },
};

/*
  A line's module is one of the types above, NO_CHECKLIST (decided: this item needs no checklist and makes no module),
  or empty (not decided yet).
*/
export const NO_CHECKLIST = 'none';
export const NO_CHECKLIST_LABEL = 'No checklist needed';

export const moduleLabel = (type) => (type === NO_CHECKLIST ? NO_CHECKLIST_LABEL : (MODULE_TYPES[type]?.label ?? 'Not set'));

/*
  Wording that says a line is a physical server: a known server brand or model, or the word "server" with a tower,
  rack or blade model. "Server rack" (the cabinet) does not count.
*/
export const SERVER_HARDWARE_PATTERNS = [
  'thinksystem',
  'poweredge',
  'proliant',
  'primergy',
  'cisco\\s*ucs\\b',
  'supermicro',
  '\\blenovo\\b.*\\b(st|sr)\\s?\\d{2,3}\\b',
  '\\b(tower|blade|rack([\\s-]*mount(ed|able)?)?)[\\s-]+server\\b',
  '\\bserver\\b.*\\b(tower|blade|rack[\\s-]*mount(ed|able)?)\\b',
];

/* The part of the wording above that names a server outright, whatever else the line mentions (a rack, a battery) */
export const SERVER_NAMED_PATTERNS = [...SERVER_HARDWARE_PATTERNS.slice(0, -1), '\\bserver\\b.*\\b(tower|blade)\\b'];

/* First match wins, so the more specific types come first (a "hosted VM Server" is hosted DR, not a server) */
export const DEFAULT_MODULE_RULES = [
  { moduleType: 'hosted_dr', patterns: ['phoenyx', 'hosted vm', 'live backup storage'] },
  { moduleType: 'cloud_backup', patterns: ['one drive', 'onedrive', 'cloud back up', 'cloud backup'] },
  /* Acronis sells XDR too, so this must sit above the backup rule, which would otherwise win on 'acronis' */
  { moduleType: 'eps', patterns: ['\\bxdr\\b', 'extended detection'] },
  { moduleType: 'backup_software', patterns: ['acronis', 'veeam', 'backup software'] },
  { moduleType: 'eps', patterns: ['intercept x', 'xdr', 'endpoint protection', '\\beps\\b', 'sanitization', 'sanitisation'] },
  { moduleType: 'firewall', patterns: ['sophos xgs', 'fortigate', 'fortinet', 'fortiwifi', 'fortiguard', 'sonicwall', 'firewall'] },
  { moduleType: 'nas', patterns: ['qnap', 'synology', '\\bnas\\b'] },
  { moduleType: 'access_switch', patterns: ['access switch'] },
  { moduleType: 'network_switch', patterns: ['managed switch', '\\bswitch\\b'] },
  { moduleType: 'network_router', patterns: ['router', 'asus rt-', 'wi-?fi'] },
  { moduleType: 'pam', patterns: ['\\bpam\\b', 'privileged access'] },
  { moduleType: 'domain_controller', patterns: ['ad ds', 'domain controller'] },
  { moduleType: 'server', patterns: [...SERVER_HARDWARE_PATTERNS, '\\bserver\\b'] },
];

/*
  Wording in the specification of a service or subscription line (its bullets) that says the line is about a firewall,
  for a line whose own title names no module ("Sophos One Time Setup ... Charges" with "Network Firewall Configuration"
  under it). Only the bullets of a line with no module of its own are read for these.
*/
export const FIREWALL_SCOPE_PATTERNS = ['\\bfirewall\\b', '\\bssl[\\s-]*vpn\\b', 'content[\\s-]*filtering', 'unwanted\\s+sites?'];

/* Brands used to pair a service line with the product it follows when the service names no product type */
export const DEFAULT_BRANDS = [
  'sophos',
  'qnap',
  'synology',
  'acronis',
  'veeam',
  'one drive',
  'onedrive',
  'asus',
  'cisco',
  'fortigate',
  'fortinet',
  'fortiwifi',
  'sonicwall',
  'phoenyx',
  'dell',
  'lenovo',
  'hp',
];
