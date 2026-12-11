import { describe, expect, it } from 'vitest';
import { classifyLines, classifyTitle } from './classification';

/* Invented lines built from generic patterns; no customer data */
const lines = (...titles) => titles.map((title, i) => ({ id: `l${i + 1}`, no: i + 1, title, qty: 1 }));
const SERVER = 'XXXXXX Tower Server';

describe('server licences and CALs written without the word "licence"', () => {
  it.each([
    'Microsoft Windows 2022 Server Standard Edition (16 Core)',
    'Microsoft Windows 2025 16-Cores Standard OEM',
    'Windows Server 2022 User CAL',
    'Windows Server 2022 Device CAL',
    'Windows Server 2025 Datacenter',
    'Windows Server 2022 RDS CAL',
    'Windows Server 2022 Remote Desktop Services CAL',
  ])('reads "%s" as a subscription of the server', (title) => {
    expect(classifyLines(lines(SERVER, title))[1]).toMatchObject({
      kind: 'subscription',
      moduleType: 'server',
      pairedToLineId: 'l1',
      pairingSource: 'rule',
      pairCheck: false,
    });
  });

  it('pairs a CAL line of quantity 8, and asks to check it when the server is below', () => {
    const [cal] = classifyLines([
      { ...lines('Windows Server 2022 Device CAL')[0], qty: 8 },
      { id: 'l2', no: 2, title: SERVER },
    ]);
    expect(cal).toMatchObject({ qty: 8, kind: 'subscription', pairedToLineId: 'l2', pairCheck: true });
  });

  it.each([
    'Microsoft Windows 11 Pro licence',
    'Microsoft Windows 10 Standard Edition',
    'XXXXXX Laptop with Microsoft Windows Standard',
    'XXXXXX Notebook, Microsoft Windows 2022 edition',
    'XXXXXX Desktop with Microsoft Windows OEM',
  ])('does not take "%s" for a server licence', (title) => {
    const line = classifyLines(lines(SERVER, title))[1];
    expect(line.matchedRule).not.toBe('server-os-licence');
    expect(line.pairedToLineId).toBeNull();
  });

  it('needs Windows: edition words alone mean nothing', () => {
    expect(classifyTitle('XXXXXX Standard Edition').kind).toBe('unknown');
  });

  it('leaves a server sold with its operating system a product', () => {
    expect(classifyTitle('Dell PowerEdge server with Windows Server 2022 Standard')).toMatchObject({
      kind: 'product',
      moduleType: 'server',
    });
  });
});

describe('protection and backup lines with no other clue are subscriptions', () => {
  it.each([
    ['Acronis XDR - per endpoint', 'eps'],
    ['Cloud back up for 1 year', 'cloud_backup'],
    ['Backup software licence', 'backup_software'],
    ['XXXXXX PhoenyxODR', 'hosted_dr'],
    ['XXXXXX Privileged Access', 'pam'],
  ])('reads "%s" as a subscription', (title, moduleType) => {
    expect(classifyTitle(title)).toMatchObject({ kind: 'subscription', moduleType });
  });

  it.each([
    'Acronis setup',
    'Cloud backup installation',
    'XDR implementation',
    'Veeam configuration',
    'Cloud backup migration',
    'XDR charges',
  ])('keeps "%s" a service', (title) => {
    expect(classifyTitle(title).kind).toBe('service');
  });
});

describe('rack cabinets, rack accessories, UPS and batteries', () => {
  it.each([
    ['XXXXXX 42U (800x1000) Server Rack', 'product'],
    ['XXXXXX 42U rack cabinet', 'product'],
    ['XXXXXX 22U Rack', 'product'],
    ['XXXXXX 12U wall mount rack enclosure', 'product'],
    ['XXXXXX rack mount kit', 'product'],
    ['XXXXXX 10 socket PDU', 'product'],
    ['Complete rack dressing', 'service'],
    ['Rack dressing charges', 'service'],
    ['XXXXXX UPS 6KVA', 'product'],
    ['XXXXXX online UPS', 'product'],
    ['XXXXXX online UPS for server with 2 Years warranty', 'product'],
    ['Exide 12V 42AH battery', 'product'],
    ['Battery rack with interlinks and cabling', 'product'],
    ['UPS Installation Charges', 'service'],
    ['Battery replacement charges', 'service'],
  ])('reads "%s" as a %s that needs no checklist, paired to nothing', (title, kind) => {
    const line = classifyLines(lines(SERVER, title))[1];
    expect(line).toMatchObject({ kind, moduleType: 'none', pairedToLineId: null, classificationSource: 'rule', suggestion: null });
    expect(line.matchedRule).toBe('power-and-rack-items');
  });

  it.each(['Dell PowerEdge R660 Rack Server', 'XXXXXX 1U Rack Server', 'XXXXXX Tower Server with redundant PDU'])(
    'keeps "%s" a server product',
    (title) => {
      expect(classifyTitle(title)).toMatchObject({ kind: 'product', moduleType: 'server' });
    },
  );

  it('does not pair a service to a UPS or a rack', () => {
    const result = classifyLines(lines('XXXXXX UPS 6KVA', 'XXXXXX one time setup'));
    expect(result[1]).toMatchObject({ pairedToLineId: null, moduleType: 'none', suggestion: null });
  });

  it('leaves other lines Unknown rather than guess', () => {
    expect(classifyTitle('XXXXXX Widget')).toMatchObject({ kind: 'unknown', moduleType: null });
  });
});

describe('running the rules again', () => {
  it('keeps the kind, module and pairing a person set', () => {
    const stored = classifyLines(lines(SERVER, SERVER, 'Windows Server 2022 Device CAL', 'XXXXXX UPS 6KVA'));
    stored[2] = { ...stored[2], kind: 'product', pairedToLineId: 'l1', pairingSource: 'manual', classificationSource: 'manual' };
    stored[3] = { ...stored[3], moduleType: 'server', classificationSource: 'manual' };
    const again = classifyLines(stored, undefined, { keepManual: true });
    expect(again[2]).toMatchObject({ kind: 'product', pairedToLineId: 'l1', pairingSource: 'manual' });
    expect(again[3]).toMatchObject({ moduleType: 'server', classificationSource: 'manual' });
  });
});

describe('the server, Windows setup and endpoint protection order', () => {
  it('still gives the client line its own module and the rest to the server', () => {
    const result = classifyLines(
      lines(
        'Lenovo ST50 v2 Tower Server Genuine',
        'Microsoft Windows Setup Installation, Configuration along with Domain Setup, User creation, Group Policy',
        'Sophos Intercept X Advanced with XDR for Client 1 Year',
        'Sophos Intercept X Advanced with XDR for Server for 1 Year',
      ),
    );
    expect(result.map((l) => [l.moduleType, l.pairedToLineId])).toEqual([
      ['server', null],
      ['server', 'l1'],
      ['eps', null],
      ['server', 'l1'],
    ]);
  });
});
