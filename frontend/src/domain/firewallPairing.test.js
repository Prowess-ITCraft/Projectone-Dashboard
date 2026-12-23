import { describe, expect, it } from 'vitest';
import { classifyLines, upgradeStoredRules, DEFAULT_RULES } from './classification';

/* Invented lines for a firewall order; the customer and the model names are made up */
const lines = (...rows) =>
  rows.map((row, i) => {
    const [title, scopeItems = []] = Array.isArray(row) ? row : [row];
    return { id: `l${i + 1}`, no: i + 1, title, scopeItems };
  });
const SOPHOS = 'Sophos XGS 100 appliance with 3 years Xtreme Protection';
const SOPHOS_SETUP = [
  'Sophos One Time Setup Installation Configuration Charges:',
  ['Network Firewall Configuration', 'Defining Content Filtering Policies'],
];
const SOPHOS_SUPPORT = 'Sophos One Year Support Charges';
const FORTI = 'FortiGate FG-100X appliance with 3 year subscription';
const FORTI_SETUP = 'Fortinet One Time Setup Installation Configuration Charges';
const FORTI_SUPPORT = 'Fortinet One Year Support Charges';
const EPS = 'Sophos Intercept X Advanced endpoint protection 3 year subscription';
const pairs = (result) => Object.fromEntries(result.map((l) => [l.no, l.pairedToLineId ? Number(l.pairedToLineId.slice(1)) : null]));
const checks = (result) => result.filter((l) => l.pairCheck).map((l) => l.no);

describe('firewall lines', () => {
  it('pairs a Fortinet setup and support line to the FortiGate line, though the brand is spelled differently', () => {
    const result = classifyLines(lines(FORTI, FORTI_SETUP, FORTI_SUPPORT));
    expect(result.map((l) => [l.kind, l.moduleType])).toEqual([
      ['product', 'firewall'],
      ['service', 'firewall'],
      ['service', 'firewall'],
    ]);
    expect(pairs(result)).toEqual({ 1: null, 2: 1, 3: 1 });
    expect(result[1]).toMatchObject({ pairingSource: 'rule', pairRule: 'firewall-pairing', pairCheck: false });
    expect(checks(result)).toEqual([]);
  });

  it('knows FortiWiFi and FortiGuard as Fortinet', () => {
    const result = classifyLines(lines('FortiWiFi 60F appliance', 'FortiGuard protection bundle 3 year licence'));
    expect(result.map((l) => l.moduleType)).toEqual(['firewall', 'firewall']);
    expect(pairs(result)).toEqual({ 1: null, 2: 1 });
  });

  it('takes a setup line as a firewall line by its bullets, though its name has no module word', () => {
    const result = classifyLines(lines(SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT));
    expect(result[1]).toMatchObject({ kind: 'service', moduleType: 'firewall', pairedToLineId: 'l1' });
    expect(checks(result)).toEqual([]);
  });

  it('finds the word in the bullets even when it is wrapped over two printed lines', () => {
    const result = classifyLines(lines(SOPHOS, ['Sophos One Time Setup Charges:', ['Configuration of the SSL', 'VPN for remote users']]));
    expect(result[1].moduleType).toBe('firewall');
  });

  it('does not read bullets into a line that names its own module, or a line with unrelated bullets', () => {
    const result = classifyLines(
      lines(SOPHOS, ['Sophos Intercept X setup charges', ['Firewall exception list']], ['One Time Setup Charges', ['Weekly portal check']]),
    );
    expect(result[1].moduleType).toBe('eps');
    expect(result[2].moduleType).toBe('none');
  });

  it('prefers the firewall over a Sophos protection line above the setup line when the bullets say firewall', () => {
    const result = classifyLines(lines(SOPHOS, EPS, SOPHOS_SETUP));
    expect(result[1].moduleType).toBe('eps');
    expect(pairs(result)[3]).toBe(1);
    expect(result[2].moduleType).toBe('firewall');
  });

  it('pairs a separate licence line to the firewall instead of making a second module', () => {
    const result = classifyLines(lines('FortiGate FG-100X appliance', 'FortiGuard unified protection 3 year licence', FORTI_SETUP));
    expect(result[1]).toMatchObject({ kind: 'subscription', moduleType: 'firewall', pairedToLineId: 'l1', pairCheck: false });
    expect(pairs(result)).toEqual({ 1: null, 2: 1, 3: 1 });
  });

  it('pairs each set to its own firewall when two come one after the other', () => {
    const result = classifyLines(lines(SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT, SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT));
    expect(pairs(result)).toEqual({ 1: null, 2: 1, 3: 1, 4: null, 5: 4, 6: 4 });
    expect(checks(result)).toEqual([]);
  });

  it('pairs to the nearest firewall above and asks to check it when the firewalls come first', () => {
    const result = classifyLines(lines(SOPHOS, SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT, SOPHOS_SETUP, SOPHOS_SUPPORT));
    expect(pairs(result)).toEqual({ 1: null, 2: null, 3: 2, 4: 2, 5: 2, 6: 2 });
    expect(checks(result)).toEqual([3, 4, 5, 6]);
    expect(result.every((l) => l.moduleType === 'firewall')).toBe(true); // never left unpaired
  });

  it('tells two brands apart without asking for a check', () => {
    const result = classifyLines(lines(SOPHOS, FORTI, FORTI_SETUP, SOPHOS_SETUP));
    expect(pairs(result)).toEqual({ 1: null, 2: null, 3: 2, 4: 1 });
    expect(checks(result)).toEqual([]);
  });

  it('pairs to the firewall below, with a check, when none is above', () => {
    const result = classifyLines(lines(FORTI_SETUP, FORTI));
    expect(pairs(result)).toEqual({ 1: 2, 2: null });
    expect(checks(result)).toEqual([1]);
  });

  it('keeps a support-only line a support line, with no setup of its own', () => {
    const [, , support] = classifyLines(lines(FORTI, FORTI_SETUP, FORTI_SUPPORT));
    expect(support).toMatchObject({ kind: 'service', moduleType: 'firewall', pairedToLineId: 'l1' });
  });

  it('leaves a line a person changed alone when the rules run again', () => {
    const first = classifyLines(lines(SOPHOS, SOPHOS_SETUP));
    const edited = first.map((l) => (l.no === 2 ? { ...l, classificationSource: 'manual', pairedToLineId: null, moduleType: 'none' } : l));
    const again = classifyLines(edited, DEFAULT_RULES, { keepManual: true });
    expect(again[1]).toMatchObject({ moduleType: 'none', pairedToLineId: null });
  });
});

describe('stored rules from before the Fortinet words', () => {
  it('get the Fortinet words added, and are then left as they are', () => {
    const strip = (words) => (list) => list.filter((w) => !words.includes(w));
    const old = {
      ...DEFAULT_RULES,
      brands: strip(['fortinet', 'fortiwifi'])(DEFAULT_RULES.brands),
      module: DEFAULT_RULES.module.map((r) =>
        r.moduleType === 'firewall' ? { ...r, patterns: strip(['fortinet', 'fortiwifi', 'fortiguard'])(r.patterns) } : r,
      ),
    };
    const upgraded = upgradeStoredRules(old);
    expect(upgraded.brands).toEqual(expect.arrayContaining(['fortinet', 'fortiwifi']));
    expect(upgraded.module.find((r) => r.moduleType === 'firewall').patterns).toEqual(expect.arrayContaining(['fortinet', 'fortiguard']));
    expect(upgradeStoredRules(upgraded)).toBe(upgraded);
  });
});
