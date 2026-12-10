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
