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
    expect(classifyTitle('XXXXXX 42U Server Rack').moduleType).toBe('none'); // a cabinet needs no checklist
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
    expect(classifyTitle('XXXXXX Monitor with 2 Years warranty').kind).toBe('unknown');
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
    expect(classifyLines(lines(WINDOWS_SETUP))[0]).toMatchObject({ moduleType: 'none', pairedToLineId: null });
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

describe('protection bought for a server', () => {
  it('pairs it to the server, and leaves the client line in endpoint protection', () => {
    const result = classifyLines(lines(TOWER, WINDOWS_SETUP, EPS_CLIENT, EPS_SERVER));
    expect(result[2]).toMatchObject({ moduleType: 'eps', pairedToLineId: null });
    expect(result[3]).toMatchObject({
      kind: 'subscription',
      moduleType: 'server',
      pairedToLineId: 'l1',
      pairingSource: 'rule',
      pairRule: 'for-server-pairing',
      pairCheck: false,
    });
  });

  it.each([
    'XXXXXX Endpoint Protection for Servers 1 Year',
    'XXXXXX Endpoint Protection Server Edition 1 Year',
    'XXXXXX Endpoint Protection server licence',
    'XXXXXX XDR server protection subscription',
    'Veeam Backup subscription for Server',
    'XXXXXX Cloud Backup for Server 1 Year',
  ])('pairs "%s" to the server', (title) => {
    expect(classifyLines(lines(TOWER, title))[1]).toMatchObject({ moduleType: 'server', pairedToLineId: 'l1' });
  });

  it.each([
    'XXXXXX Endpoint Protection for Client 1 Year',
    'XXXXXX Endpoint Protection for Endpoint 1 Year',
    'XXXXXX Endpoint Protection for Workstation 1 Year',
    'XXXXXX Endpoint Protection for Desktop 1 Year',
    'XXXXXX Endpoint Protection Server Edition for Desktop 1 Year',
  ])('does not pair "%s" to the server', (title) => {
    expect(classifyLines(lines(TOWER, title))[1]).toMatchObject({ moduleType: 'eps', pairedToLineId: null });
  });

  it('stays in endpoint protection when there is no server line', () => {
    expect(classifyLines(lines(EPS_SERVER))[0]).toMatchObject({ moduleType: 'eps', pairedToLineId: null });
  });

  it('takes the nearest server, and asks to check when unsure', () => {
    expect(classifyLines(lines(TOWER, TOWER, EPS_SERVER))[2]).toMatchObject({ pairedToLineId: 'l2', pairCheck: false });
    expect(classifyLines(lines(TOWER, EPS_CLIENT, EPS_SERVER, TOWER))[2]).toMatchObject({ pairedToLineId: 'l1', pairCheck: true });
    expect(classifyLines(lines(EPS_SERVER, TOWER))[0]).toMatchObject({ pairedToLineId: 'l2', pairCheck: true });
  });

  it('still joins two client lines into one', () => {
    expect(classifyLines(lines(TOWER, EPS_CLIENT, EPS_CLIENT))[2]).toMatchObject({ moduleType: 'eps', pairedToLineId: 'l2' });
  });

  it('keeps an endpoint protection setup service with the client line', () => {
    const result = classifyLines(lines(TOWER, EPS_CLIENT, EPS_SERVER, 'EPS implementation and configuration'));
    expect(result[3]).toMatchObject({ moduleType: 'eps', pairedToLineId: 'l2' });
  });
});
