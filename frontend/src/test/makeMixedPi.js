/*
  An invented proforma invoice with a mix of components, one of them a reconfiguration of an existing server. The six
  line descriptions copy the wording such lines use; the customer is XXXXXX and there is no real order behind it.
*/
import { makePi } from './makePi';

export const MIXED_LINES = [
  'System sanitization to quarantine / mitigate risks arising out of malicious application, malware, or any unwanted dorment programs',
  'Acronis EDR - Extended Detection and Response per annum, Workloads: Servers, VMs, Workstations, Hosting Servers',
  'One time EPS implementation & security configuration set up + One Year administration & Managing charges that includes: weekly EPS portal verification, monthly report generation, assessment & submission, all mail communication with Sophos & query handling, regular relevant firmware updates, verification & patching, all security breach calls handling & management, all EPS support calls',
  'Yearly charges for PhoenixODR through hosted VM Server with 3TB hosted live backup storage',
  'Server AD Re-configuration: Windows Setup Installation, Configuration along with Domain Setup, User creation, User Profile configuration, Group Policy defining And one year tech support maintenance charges',
  'Sophos One Time Setup Installation Configuration Charges: Network Firewall Configuration, SSL VPN Configuration for remote users, Multiple ISP Configuration & load balancing, Defining Content Filtering Policies, Unwanted sites blocking, Defining & punching policies for network security, Public Email domain blocking, Internet Bandwidth allocation for all users',
];

/* Wraps a description the way the template does: each printed line runs close to the edge of the column */
function wrap(text, width = 58) {
  const out = [''];
  for (const word of text.split(' ')) {
    const last = out[out.length - 1];
    if (last && `${last} ${word}`.length > width) out.push(word);
    else out[out.length - 1] = last ? `${last} ${word}` : word;
  }
  return out;
}

export const makeMixedPi = (titles = MIXED_LINES) => makePi({ pages: [titles.map((title) => ({ qty: 1, text: wrap(title) }))] });
