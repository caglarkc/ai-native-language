'use strict';
const acorn = require('acorn');
let chunks = [], size = 0;
process.stdin.on('data', chunk => { size += chunk.length; if (size > 1048576) process.exit(2); chunks.push(chunk); });
process.stdin.on('end', () => {
  try {
    const source = Buffer.concat(chunks).toString('utf8');
    const tree = acorn.parse(source, {ecmaVersion: 2022, sourceType: 'script'});
    const result = JSON.stringify(tree, (_, value) => typeof value === 'bigint' ? value.toString() : value);
    if (Buffer.byteLength(result) > 8388608) process.exit(2);
    process.stdout.write(result);
  } catch (_) { process.exit(2); }
});
