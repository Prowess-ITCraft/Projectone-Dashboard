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
