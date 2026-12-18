import {
  DEFAULT_BRANDS,
  DEFAULT_MODULE_RULES,
  FIREWALL_SCOPE_PATTERNS,
  MODULE_TYPES,
  NO_CHECKLIST,
  SERVER_HARDWARE_PATTERNS,
  SERVER_NAMED_PATTERNS,
} from './modules';

/*
  Product, service or subscription? Rules run in order and the first hit wins (context pack 06, section 3):
  service words first, then hardware models, then subscription words. A rule with a `moduleType` applies only to a line
  of that module, so "protection for Server" (endpoint protection) or "hosted VM Server" is never read as server hardware. No hit means "unknown", which blocks the
  classify stage until a person decides. Hardware comes before subscription so "XGS-88 with 3 years protection" stays a product.
*/
/* A line sold for a length of time. "Year" on a line that speaks of a warranty is about the warranty, so it does not count. */
const TERM_WORDS = ['^(?!.*\\bwarranty\\b).*\\byears?\\b', '\\bsubscription\\b', '\\brenewal\\b'];

export const DEFAULT_KIND_RULES = [
  {
    id: 'service-words',
    kind: 'service',
    patterns: [
      'setup',
      'installation',
      'configuration',
      'implementation',
      'sanitization',
      'sanitisation',
      'support charges',
      'migration',
      'porting',
      'management',
      'one time',
    ],
  },
  {
    id: 'hardware-models',
    kind: 'product',
    patterns: [
      'qnap',
      'synology',
      'sophos xgs',
      'fortigate',
      'sonicwall',
      'fortiwifi',
      'thinksystem',
      'poweredge',
      'asus rt-',
      '\\brouter\\b',
      '\\bswitch\\b',
      '\\bnas\\b',
    ],
  },
  { id: 'server-hardware', kind: 'product', moduleType: 'server', patterns: SERVER_HARDWARE_PATTERNS },
  {
    id: 'subscription-words',
    kind: 'subscription',
    patterns: [
      'licen[cs]e',
      'per instance',
      'per year',
      '\\bplan\\b',
      'yearly charges',
      'hosted',
      '\\d+\\s*years?\\s*(xtreme\\s*)?protection',
      '\\d+\\s*users?\\b.*\\d+\\s*years?',
      ...TERM_WORDS,
    ],
  },
];

export const DEFAULT_RULES = { kind: DEFAULT_KIND_RULES, module: DEFAULT_MODULE_RULES, brands: DEFAULT_BRANDS };

/*
  Rules are seeded into storage once, so a copy stored before a default rule was added never sees it. This adds the
  XDR rule to such a copy, just above the first rule that would otherwise win on 'acronis', and changes nothing else,
  so rules an Admin edited are kept. Returns the same object when there is nothing to add.
*/
const XDR_RULE = DEFAULT_MODULE_RULES.find((r) => r.moduleType === 'eps' && r.patterns.includes('\\bxdr\\b'));
const FORTINET_WORDS = ['fortinet', 'fortiwifi', 'fortiguard'];
const lacks = (list, words) => words.some((w) => !list.includes(w));
const added = (list, words) => [...list, ...words.filter((w) => !list.includes(w))];

/*
  The same for the Fortinet words. A stored list that still has the default 'fortigate' and lacks the new words gets
  them added; a list an Admin rewrote without 'fortigate' is left alone. Returns the same object when nothing is added.
*/
function withFortinet(stored) {
  const edit = (rules, match, words, pick) => {
    let changed = false;
    const out = rules.map((r) => {
      if (!match(r) || !pick(r).includes('fortigate') || !lacks(pick(r), words)) return r;
      changed = true;
      return { ...r, patterns: added(r.patterns, words) };
    });
    return changed ? out : rules;
  };
  const module = edit(
    stored.module,
    (r) => r.moduleType === 'firewall',
    FORTINET_WORDS,
    (r) => r.patterns ?? [],
  );
  const kind = Array.isArray(stored.kind)
    ? edit(
        stored.kind,
        (r) => r.id === 'hardware-models',
        ['fortiwifi'],
        (r) => r.patterns ?? [],
      )
    : stored.kind;
  const brands =
    Array.isArray(stored.brands) && stored.brands.includes('fortigate') && lacks(stored.brands, ['fortinet', 'fortiwifi'])
      ? added(stored.brands, ['fortinet', 'fortiwifi'])
      : stored.brands;
  return module === stored.module && kind === stored.kind && brands === stored.brands ? stored : { ...stored, module, kind, brands };
}

export function upgradeStoredRules(stored) {
  const module = stored?.module;
  if (!Array.isArray(module)) return stored;
  let next = stored;
  if (!module.some((r) => r.patterns?.includes('\\bxdr\\b'))) {
    const at = module.findIndex((r) => r.moduleType === 'backup_software');
    const copy = [...module];
    copy.splice(at === -1 ? 0 : at, 0, XDR_RULE);
    next = { ...stored, module: copy };
  }
  return withFortinet(next);
}

const hits = (patterns, text) => patterns.some((p) => new RegExp(p, 'i').test(text));

/*
  A server operating system licence or CAL, whether or not it says "licence": it names Windows Server, or Microsoft
  Windows with a server release year or edition wording, AND carries licence wording. A client Windows (7 to 11,
  laptop, notebook, desktop; "Remote Desktop" is a server product) and a line that names server hardware never match.
*/
const SERVER_OS = /windows\s*server/i;
const MICROSOFT_WINDOWS = /\bmicrosoft\s+windows\b/i;
const SERVER_OS_HINT = /\b20(12|16|19|22|25)\b|\b(standard|datacenter|essentials|cals?|rds)\b|\bper[\s-]core\b/i;
const OS_LICENCE_SIGNAL = /licen[cs]e|\boem\b|\bcals?\b|cores?\b|\bedition\b|\bstandard\b|\bdatacenter\b|\bessentials\b/i;
const CLIENT_WINDOWS = /\bwindows\s*(7|8(\.1)?|10|11)\b|\blaptops?\b|\bnotebooks?\b/i;
const DESKTOP = /(?<!remote[\s-])\bdesktops?\b/i;
export const isServerOsLicence = (title) => {
  const text = String(title ?? '');
  if (CLIENT_WINDOWS.test(text) || DESKTOP.test(text) || hits(SERVER_NAMED_PATTERNS, text)) return false;
  const serverOs = SERVER_OS.test(text) || (MICROSOFT_WINDOWS.test(text) && SERVER_OS_HINT.test(text));
  return serverOs && OS_LICENCE_SIGNAL.test(text);
};

/*
  Power equipment (UPS, batteries) and rack cabinets or accessories need no checklist and belong to no server. A line
  that names a server outright, or Windows, or that another module claims, is not one of these.
*/
const POWER_ITEM = /\bups\b|\bbatter(y|ies)\b/i;
const RACK_ACCESSORY = /\brack[\s-]*(dressing|mount(ing)?[\s-]*kit)\b|\bpdus?\b/i;
const RACK = /rack\b/i;
const CABINET_WORDS = /\b(12|22|42)\s*u\b|\bcabinet\b|\benclosure\b/i;
const ITEM_SERVICE = /\bdressing\b|\bcharges\b/i;
const isPowerOrRackItem = (text, moduleType) =>
  [null, 'server'].includes(moduleType) &&
  !/\bwindows\b/i.test(text) &&
  !hits(SERVER_NAMED_PATTERNS, text) &&
  (POWER_ITEM.test(text) || RACK_ACCESSORY.test(text) || (RACK.test(text) && CABINET_WORDS.test(text)));

/* Kind and module type for one line title. `rule` names the rule that decided, for the audit trail. */
export function classifyTitle(title, rules = DEFAULT_RULES) {
  const text = String(title ?? '');
  const moduleRule = rules.module.find((r) => hits(r.patterns, text));
  const kindRule = rules.kind.find((r) => (!r.moduleType || r.moduleType === moduleRule?.moduleType) && hits(r.patterns, text));
  const moduleType = moduleRule ? moduleRule.moduleType : null;
  if (isPowerOrRackItem(text, moduleType)) {
    const service = kindRule?.kind === 'service' || ITEM_SERVICE.test(text);
    return { kind: service ? 'service' : 'product', moduleType: NO_CHECKLIST, rule: 'power-and-rack-items' };
  }
  if (kindRule?.kind !== 'service' && [null, 'server', 'domain_controller'].includes(moduleType) && isServerOsLicence(text))
    return { kind: 'subscription', moduleType: 'server', rule: 'server-os-licence' };
  // protection and backup bought for the whole project are subscriptions unless the line says otherwise
  if (!kindRule && MODULE_TYPES[moduleType]?.perProject) {
    return { kind: /\bcharges\b/i.test(text) ? 'service' : 'subscription', moduleType, rule: 'per-project-default' };
  }
  return { kind: kindRule ? kindRule.kind : 'unknown', moduleType, rule: kindRule ? kindRule.id : null };
}

/* One drive is one word, and the Fortinet product names (FortiGate, FortiWiFi, FortiGuard) are all the brand Fortinet */
const norm = (text) =>
  String(text)
    .toLowerCase()
    .replace(/one drive/g, 'onedrive')
    .replace(/forti(gate|wifi|guard)/g, 'fortinet');

export const brandsIn = (title, brands = DEFAULT_BRANDS) => {
  const text = norm(title);
  return brands.map(norm).filter((b) => text.includes(b));
};

/* The bullets of a line as one text, so a phrase wrapped over two printed lines is still found */
const scopeText = (line) => (Array.isArray(line.scopeItems) ? line.scopeItems : []).join(' ').replace(/\s+/g, ' ');
const saysFirewallInScope = (line) => hits(FIREWALL_SCOPE_PATTERNS, scopeText(line));

const isProduct = (line) => line.kind === 'product' || line.kind === 'subscription';

/*
  Windows Server licences and Windows Server setup belong to the physical server they run on, not to a server of their
  own. A line is such a line when it says "Windows Server" together with licence wording or setup wording, or says
  "Windows" with at least two different setup words. Lines about a client Windows (7 to 11, laptops) are never taken
  by the second form. A server operating system licence or CAL (isServerOsLicence) is one too.
*/
const LICENCE_WORDS = /licen[cs]e|\boem\b|\bcals?\b|\bcores?\b/i;
const SETUP_WORDS = /setup|installation|configuration|active directory|domain setup|user creation|group policy/i;
const WINDOWS = /\bwindows\b/i;
// "domain setup" comes before "setup", so the phrase counts as one word
const EACH_SETUP_WORD = /domain setup|setup|installation|configuration|active directory|user creation|user profile|group policy/gi;
const setupWordCount = (text) => new Set((text.match(EACH_SETUP_WORD) ?? []).map((w) => w.toLowerCase())).size;
export const WINDOWS_SERVER_RULE = 'windows-server-pairing';
export const isWindowsServerLine = (title) => {
  const text = String(title ?? '');
  if (isServerOsLicence(text)) return true;
  if (SERVER_OS.test(text)) return LICENCE_WORDS.test(text) || SETUP_WORDS.test(text);
  return WINDOWS.test(text) && !CLIENT_WINDOWS.test(text) && setupWordCount(text) >= 2;
};

/* A product, or a line another module claims (endpoint protection set up on Windows), is not moved to a server */
const belongsToServer = (line) =>
  isWindowsServerLine(line.title) &&
  (SERVER_OS.test(line.title) || (line.kind !== 'product' && [null, 'server', 'domain_controller'].includes(line.moduleType)));

/*
  Protection or backup bought FOR A SERVER belongs with that server, not with the project's module of its type. A line
  that also names clients, endpoints, workstations or desktops is not one of these.
*/
const PROTECTION_TYPES = ['eps', 'backup_software', 'cloud_backup'];
const FOR_SERVER = /\bfor\s+servers?\b|\bserver\s+(edition|licen[cs]e|protection)\b/i;
const FOR_CLIENT = /\bfor\s+(clients?|endpoints?|workstations?|desktops?)\b/i;
export const FOR_SERVER_RULE = 'for-server-pairing';
const saysForServer = (title) => FOR_SERVER.test(title) && !FOR_CLIENT.test(title);
const isForServerLine = (line) => isProduct(line) && PROTECTION_TYPES.includes(line.moduleType) && saysForServer(line.title);

/* A physical server: a product of the server module that is not itself a licence, setup or protection line for one */
const isServer = (line) =>
  line.kind === 'product' && line.moduleType === 'server' && !isWindowsServerLine(line.title) && !saysForServer(line.title);

/* Lines between a line and its server, beyond which the pairing is called far and shown with "Please check" */
export const FAR_LINES = 3;

/*
  Pairs each Windows Server licence or setup line, and each protection line for a server, to the nearest server line
  ABOVE it, or the nearest one below when none is above. With no server line at all the line is left as the other rules made it. A pairing is marked
  `pairCheck` ("Please check") when it is unclear: the server is below the line, or the line sits between two servers
  with other lines between it and the server above, or it is FAR_LINES or more lines from its server (other lines
  that belong to a server do not count). Changes `result` in place.
*/
function pairServerLines(result, kept = () => false) {
  const servers = result.map((line, index) => (isServer(line) ? index : -1)).filter((index) => index >= 0);
  if (!servers.length) return;
  // read before any line is moved to the server module
  const rule = result.map((line) => (isForServerLine(line) ? FOR_SERVER_RULE : belongsToServer(line) ? WINDOWS_SERVER_RULE : null));
  result.forEach((line, index) => {
    if (!rule[index] || isServer(line) || kept(line)) return;
    const above = servers.filter((i) => i < index).pop();
    const below = servers.find((i) => i > index);
    const target = above ?? below;
    const [from, to] = target < index ? [target, index] : [index, target];
    const gap = result.slice(from + 1, to).filter((l, i) => !rule[from + 1 + i] && !isWindowsServerLine(l.title)).length;
    const unclear = above === undefined || (below !== undefined && gap > 0) || gap >= FAR_LINES;
    Object.assign(line, {
      moduleType: 'server',
      pairedToLineId: result[target].id,
      pairingSource: 'rule',
      pairRule: rule[index],
      pairCheck: unclear,
      suggestion: null,
    });
  });
}

export const FIREWALL_RULE = 'firewall-pairing';

/* A firewall (hardware) line is the main line of its module, with its licences, setup and support paired to it */
const isFirewallMain = (line) => line.kind === 'product' && line.moduleType === 'firewall';

/*
  Pairs every setup, support, licence and subscription line of a firewall to the firewall line of the SAME brand (any
  firewall when it names no brand, or none has its brand): the nearest one above, else the nearest below. A pairing is
  marked `pairCheck` ("Please check") when it cannot be certain: the firewall is below the line, or the line could as
  well belong to the firewall before it, because that one has no line of its own in between ("hardware, hardware,
  setup, setup"). A line is never left unpaired for that. Changes `result` in place.
*/
function pairFirewallLines(result, kept, brands) {
  const mains = result.map((line, index) => (isFirewallMain(line) && !line.pairedToLineId ? index : -1)).filter((i) => i >= 0);
  if (!mains.length) return;
  result.forEach((line, index) => {
    if (line.moduleType !== 'firewall' || isFirewallMain(line) || !['service', 'subscription'].includes(line.kind) || kept(line)) return;
    const own = brandsIn(line.title, brands);
    const sameBrand = mains.filter((i) => own.some((b) => brandsIn(result[i].title, brands).includes(b)));
    const pool = sameBrand.length ? sameBrand : mains;
    const above = pool.filter((i) => i < index).pop();
    const target = above ?? pool.find((i) => i > index);
    const before = pool.filter((i) => i < target).pop();
    const ownLines =
      before === undefined ? [] : result.slice(before + 1, target).filter((l) => l.moduleType === 'firewall' && !isFirewallMain(l));
    const unclear = above === undefined || (before !== undefined && !ownLines.length);
    Object.assign(line, {
      pairedToLineId: result[target].id,
      pairingSource: 'rule',
      pairRule: FIREWALL_RULE,
      pairCheck: unclear,
      suggestion: null,
    });
  });
}

export const SAME_MODULE_RULE = 'same-module-pairing';

/*
  For a module type that is per project, every further product or subscription line is paired to the first one that
  is not itself paired, so they make one module. Changes `result` in place.
*/
function pairPerProjectLines(result, kept) {
  const first = new Map();
  result.forEach((line) => {
    if (isProduct(line) && !line.pairedToLineId && MODULE_TYPES[line.moduleType]?.perProject && !first.has(line.moduleType))
      first.set(line.moduleType, line);
  });
  result.forEach((line) => {
    const target = first.get(line.moduleType);
    if (!target || target === line || !isProduct(line) || line.pairedToLineId || kept(line)) return;
    Object.assign(line, { pairedToLineId: target.id, pairingSource: 'rule', pairRule: SAME_MODULE_RULE, pairCheck: false });
  });
}

/*
  Classify every line of a document, then pair each service to the product or subscription it belongs to, and each
  Windows Server licence or setup line and protection line for a server to its physical server (pairServerLines).
  Last, further lines of a per-project module type are paired to the first (pairPerProjectLines).
  A service pairs to the nearest earlier line of the same module type; a service that names no module type pairs
  by brand to the nearest earlier product. A service that still cannot be placed is left alone with a suggestion
  (the adjacent product), because a person decides whatever the rules cannot (context pack 06, section 4), and is
  marked "No checklist needed" until then.
  Lines are plain objects { id, title, ... }. Returns new objects with kind, moduleType, pairedToLineId, suggestion,
  matchedRule, and for a paired line pairingSource ('rule'), pairRule and pairCheck.
*/
export function classifyLines(lines, rules = DEFAULT_RULES, { keepManual = false } = {}) {
  // with keepManual (running the rules again), a line a person changed stays exactly as it is, and the rules read it so
  const kept = (line) => keepManual && line.classificationSource === 'manual';
  const result = lines.map((line) => {
    if (kept(line)) return { ...line };
    const c = classifyTitle(line.title, rules);
    if (c.moduleType === null && ['service', 'subscription'].includes(c.kind) && saysFirewallInScope(line)) c.moduleType = 'firewall';
    return {
      ...line,
      kind: c.kind,
      moduleType: c.moduleType,
      matchedRule: c.rule,
      pairedToLineId: null,
      pairingSource: null,
      pairRule: null,
      pairCheck: false,
      suggestion: null,
      classificationSource: 'rule',
    };
  });

  // a line that is about to move to a server takes no services of its old module type with it
  const hasServer = result.some(isServer);
  const movesToServer = (line) => hasServer && !kept(line) && isForServerLine(line);

  result.forEach((line, index) => {
    // a line that needs no checklist is not paired, and no service is paired to it
    if (line.kind !== 'service' || line.moduleType === NO_CHECKLIST || kept(line)) return;
    const earlier = result
      .slice(0, index)
      .filter((p) => isProduct(p) && p.moduleType !== NO_CHECKLIST && !movesToServer(p))
      .reverse();
    let match = null;
    if (line.moduleType) {
      match = earlier.find((p) => p.moduleType === line.moduleType) ?? null;
    } else {
      const own = brandsIn(line.title, rules.brands);
      match = earlier.find((p) => own.some((b) => brandsIn(p.title, rules.brands).includes(b))) ?? null;
      if (match) line.moduleType = match.moduleType;
    }
    if (match) Object.assign(line, { pairedToLineId: match.id, pairingSource: 'rule' });
    else if (!line.moduleType && earlier.length) line.suggestion = { moduleType: earlier[0].moduleType, pairedToLineId: earlier[0].id };
  });
  pairServerLines(result, kept);
  pairFirewallLines(result, kept, rules.brands);
  pairPerProjectLines(result, kept);
  // a service that names no module and belongs to no line has nothing to make a checklist from (a suggestion stays)
  result.forEach((line) => {
    if (line.kind === 'service' && !line.moduleType && !line.pairedToLineId && !kept(line)) line.moduleType = NO_CHECKLIST;
  });
  return result;
}
