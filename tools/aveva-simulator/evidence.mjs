import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

export function observedDigest() {
  try {
    const receipt = readFileSync(new URL('./fixtures/ribbon-31-shadow.json', import.meta.url));
    const {ribbon31Shadow: pin} = JSON.parse(readFileSync(new URL('./fixtures/approved.sha256.json', import.meta.url),'utf8'));
    const digest = createHash('sha256').update(receipt).digest('hex').toUpperCase();
    const r = JSON.parse(receipt.toString('utf8'));
    if(digest === pin.sha256 && pin.classification === 'observed-static-shadow' && pin.release === '3.1' &&
      typeof pin.source === 'string' && pin.source.length && r.originalXmlFormatAccepted === true &&
      r.staticPreviewDidNotWrite === true && r.staticWriteReadback === true && r.dynamicLoaded === false) return digest;
  } catch { /* unavailable evidence does not establish baseline behavior */ }
  return null;
}
