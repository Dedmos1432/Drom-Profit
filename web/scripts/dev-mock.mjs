const [scenario] = process.argv.splice(2, 1);
if (!['seeded', 'showcase', 'empty', 'negative'].includes(scenario)) {
  throw new Error('Expected seeded, showcase, empty or negative');
}

process.env.VITE_API_MODE = 'mock';
process.env.VITE_MOCK_SCENARIO = scenario;
process.env.VITE_API_BASE_URL = '';

await import('./generate-tokens.mjs');
await import('../node_modules/vite/bin/vite.js');
