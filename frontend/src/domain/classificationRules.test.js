import { describe, expect, it } from 'vitest';
import { classifyTitle } from './classification';

/* Invented product names shaped like real order lines; no customer data */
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
