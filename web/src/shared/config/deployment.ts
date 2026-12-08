import { z } from 'zod';

// Run before the app creates schemas under the deployed CSP.
if (import.meta.env.MODE === 'deployment') {
  z.config({ jitless: true });
}
