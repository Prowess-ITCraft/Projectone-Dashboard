import { describe, expect, it } from 'vitest';
import { classifyLines, classifyTitle } from './classification';

/* Invented product names shaped like real order lines; no customer data */
const lines = (...titles) => titles.map((title, i) => ({ id: `l${i + 1}`, no: i + 1, title }));
const TOWER = 'Lenovo ST50 v2 Tower Server Genuine';
const WINDOWS_SETUP =
  'Microsoft Windows Setup Installation, Configuration along with Domain Setup, User creation, User Profile ' +
  'configuration, Group Policy defining and One year tech support maintenance charges';
const EPS_CLIENT = 'Sophos Intercept X Advanced with XDR for Client 1 Year';
const EPS_SERVER = 'Sophos Intercept X Advanced with XDR for Server for 1 Year';

describe('server hardware lines', () => {
  it.each([
    'Lenovo ST50 v2 Tower Server Genuine',
    'Lenovo SR250 V9 Genuine',
    'HPE ProLiant ML000 Gen00',
    'Fujitsu Primergy TX0000',
    'Cisco UCS C000 M0',
    'Supermicro SuperServer 0000X',
    'XXXXXX Tower Server with 32 GB RAM',
    'XXXXXX 1U Rack Server',
    'XXXXXX Blade Server',
    'XXXXXX Server, rack mountable, 3 Years warranty',
  ])('reads "%s" as a server product', (title) => {
    expect(classifyTitle(title)).toMatchObject({ kind: 'product', moduleType: 'server' });
  });

  it('does not read a server cabinet or protection for a server as server hardware', () => {
    expect(classifyTitle('XXXXXX 42U Server Rack').kind).toBe('unknown');
    expect(classifyTitle('Sophos Intercept X for Rack Server').kind).not.toBe('product');
  });
});

describe('subscription lines', () => {
  it.each([
    'Sophos Intercept X Advanced with XDR for Client 1 Year',
    'Sophos Intercept X Advanced with XDR for Server for 1 Year',
    'XXXXXX Mail Security 3 Years',
    'XXXXXX Antivirus subscription',
    'XXXXXX Antivirus renewal',
    'XXXXXX Antivirus licence per year',
  ])('reads "%s" as a subscription', (title) => {
    expect(classifyTitle(title).kind).toBe('subscription');
  });

  it('puts both endpoint protection lines in that module', () => {
    expect(classifyTitle('Sophos Intercept X Advanced with XDR for Client 1 Year').moduleType).toBe('eps');
    expect(classifyTitle('Sophos Intercept X Advanced with XDR for Server for 1 Year').moduleType).toBe('eps');
  });

  it('leaves services, hardware and warranty wording as they were', () => {
    expect(classifyTitle('XXXXXX setup and one year support charges').kind).toBe('service');
    expect(classifyTitle('Sophos XGS-88 With 3 years Xtreme Protection').kind).toBe('product');
    expect(classifyTitle('XXXXXX UPS with 2 Years warranty').kind).toBe('unknown');
  });
});

describe('Windows setup lines that do not say "Windows Server"', () => {
  it('pairs the setup to the server', () => {
    const [server, setup] = classifyLines(lines(TOWER, WINDOWS_SETUP));
    expect(server).toMatchObject({ kind: 'product', moduleType: 'server', pairedToLineId: null });
    expect(setup).toMatchObject({ kind: 'service', moduleType: 'server', pairedToLineId: 'l1', pairingSource: 'rule', pairCheck: false });
  });

  it('asks to check it when the server is below', () => {
    expect(classifyLines(lines(WINDOWS_SETUP, TOWER))[0]).toMatchObject({ pairedToLineId: 'l2', pairCheck: true });
  });

  it('pairs nothing without a server line', () => {
    expect(classifyLines(lines(WINDOWS_SETUP))[0]).toMatchObject({ moduleType: null, pairedToLineId: null });
  });

  it.each([
    'XXXXXX Laptop with Windows 11 Pro, setup and installation',
    'Windows 10 installation and configuration',
    'Microsoft Windows 11 Pro licence',
    'Windows installation charges',
    'Windows domain setup',
  ])('does not pair "%s"', (title) => {
    expect(classifyLines(lines(TOWER, title))[1].pairedToLineId).toBeNull();
  });

  it('leaves endpoint protection set up on Windows with its own module', () => {
    const result = classifyLines(lines(TOWER, 'Endpoint protection installation and configuration on Windows'));
    expect(result[1]).toMatchObject({ moduleType: 'eps', pairedToLineId: null });
  });
});

describe('lines of a per-project module type', () => {
  it('pairs the second endpoint protection line to the first', () => {
    const [client, server] = classifyLines(lines(EPS_CLIENT, EPS_SERVER));
    expect(client).toMatchObject({ kind: 'subscription', moduleType: 'eps', pairedToLineId: null });
    expect(server).toMatchObject({ kind: 'subscription', moduleType: 'eps', pairedToLineId: 'l1', pairingSource: 'rule' });
    expect(server.pairCheck).toBe(false);
  });

  it('keeps each physical machine on its own', () => {
    const result = classifyLines(lines(TOWER, TOWER, 'QNAP TS-000 NAS', 'QNAP TS-000 NAS'));
    expect(result.map((l) => l.pairedToLineId)).toEqual([null, null, null, null]);
  });

  it('does not pair again a line a person unpaired', () => {
    const stored = classifyLines(lines(EPS_CLIENT, EPS_SERVER));
    stored[1] = { ...stored[1], pairedToLineId: null, pairingSource: 'manual', classificationSource: 'manual' };
    expect(classifyLines(stored, undefined, { keepManual: true })[1]).toMatchObject({ pairedToLineId: null, pairingSource: 'manual' });
  });
});
