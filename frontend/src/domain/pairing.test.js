import { describe, expect, it } from 'vitest';
import { classifyLines, isWindowsServerLine } from './classification';

/* Invented lines shaped like a real order; no customer data */
const lines = (...titles) => titles.map((title, i) => ({ id: `l${i + 1}`, no: i + 1, title }));
const SWITCH = 'Cisco Catalyst 24 port switch';
const SERVER = 'Dell PowerEdge server with 2x Xeon CPU, 64 GB RAM, 4x 1.2 TB SAS disks';
const LICENCE = 'Windows Server 2022 Standard 16 Core License OEM Pack';
const SETUP =
  'Windows Server setup, Installation, Configuration along with Active Directory Domain Setup, User creation, ' +
  'User Profile configuration, Group Policy defining and one-year tech support';
const pairs = (result) => Object.fromEntries(result.map((l) => [l.no, l.pairedToLineId ? Number(l.pairedToLineId.slice(1)) : null]));
const checks = (result) => result.filter((l) => l.pairCheck).map((l) => l.no);

describe('Windows Server licence and setup lines', () => {
  it('knows the licence and setup wording, and needs "Windows Server" with it', () => {
    expect(isWindowsServerLine(LICENCE)).toBe(true);
    expect(isWindowsServerLine(SETUP)).toBe(true);
    expect(isWindowsServerLine('Windows Server 2022 Datacenter 5 User CAL')).toBe(true);
    expect(isWindowsServerLine('Windows Server domain setup')).toBe(true);
    expect(isWindowsServerLine('Windows Server 2022 Standard')).toBe(true); // an edition name is licence wording
    expect(isWindowsServerLine('Windows Server 2022')).toBe(false); // no licence or setup wording
    expect(isWindowsServerLine('Microsoft 365 licence')).toBe(false); // not Windows Server
    expect(isWindowsServerLine(SERVER)).toBe(false);
  });

  it('pairs the licence and the setup of the example order to the server above them', () => {
    const result = classifyLines(lines(SWITCH, SERVER, LICENCE, SETUP));
    expect(pairs(result)).toEqual({ 1: null, 2: null, 3: 2, 4: 2 });
    expect(result.map((l) => l.moduleType)).toEqual(['network_switch', 'server', 'server', 'server']);
    expect(result.map((l) => l.kind)).toEqual(['product', 'product', 'subscription', 'service']); // kinds unchanged
    expect(result[2]).toMatchObject({ pairingSource: 'rule', pairRule: 'windows-server-pairing', pairCheck: false });
    expect(checks(result)).toEqual([]);
  });

  it('pairs each licence to its own server when there are two', () => {
    const result = classifyLines(lines(SERVER, LICENCE, SETUP, SERVER, LICENCE));
    expect(pairs(result)).toEqual({ 1: null, 2: 1, 3: 1, 4: null, 5: 4 });
    expect(checks(result)).toEqual([]);
  });

  it('leaves a licence as it is today when the order has no server line', () => {
    const without = classifyLines(lines(SWITCH, LICENCE));
    expect(without[1]).toMatchObject({ kind: 'subscription', moduleType: 'server', pairedToLineId: null, pairingSource: null });
    expect(checks(without)).toEqual([]);
  });

  it('pairs to the nearest server below when none is above, and asks to check it', () => {
    const result = classifyLines(lines(LICENCE, SWITCH, SERVER));
    expect(pairs(result)).toEqual({ 1: 3, 2: null, 3: null });
    expect(checks(result)).toEqual([1]);
  });

  it('asks to check a line between two servers with other lines between it and the server above', () => {
    const result = classifyLines(lines(SERVER, SWITCH, LICENCE, SERVER));
    expect(pairs(result)[3]).toBe(1); // still paired by the rule, to the server above
    expect(checks(result)).toEqual([3]);
  });

  it('asks to check a line far from its only server', () => {
    const near = classifyLines(lines(SERVER, SWITCH, LICENCE));
    expect(checks(near)).toEqual([]);
    const far = classifyLines(lines(SERVER, SWITCH, 'Sophos XGS 2100 firewall', 'QNAP TS-464 NAS', LICENCE));
    expect(pairs(far)[5]).toBe(1);
    expect(checks(far)).toEqual([5]);
  });

  it('keeps the other rules as they were', () => {
    const result = classifyLines(lines('QNAP TS-464 NAS', 'QNAP Setup and installation', 'Server setup and configuration'));
    expect(pairs(result)).toEqual({ 1: null, 2: 1, 3: null });
    expect(result[1].pairingSource).toBe('rule');
    expect(checks(result)).toEqual([]);
  });

  it('running the rules again keeps a line a person changed, and reads it as it is', () => {
    const stored = classifyLines(lines(SERVER, SERVER, LICENCE));
    // a person paired the licence to the first server
    stored[2] = { ...stored[2], pairedToLineId: 'l1', pairingSource: 'manual', pairCheck: false, classificationSource: 'manual' };
    const again = classifyLines(stored, undefined, { keepManual: true });
    expect(again[2]).toMatchObject({ pairedToLineId: 'l1', pairingSource: 'manual' });
    // a person made the second server a service: the rule then pairs to the first server
    const changed = classifyLines(lines(SERVER, SERVER, LICENCE)).map((l) =>
      l.no === 2 ? { ...l, kind: 'service', classificationSource: 'manual' } : l,
    );
    expect(pairs(classifyLines(changed, undefined, { keepManual: true }))[3]).toBe(1);
  });
});
