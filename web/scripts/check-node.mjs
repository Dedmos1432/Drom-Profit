const supported = new Set(['24.11.1', '24.23.0']);

if (!supported.has(process.versions.node)) {
  console.error('Use Node 24.11.1 locally or Node 24.23.0 in the pinned release image.');
  process.exitCode = 1;
}
