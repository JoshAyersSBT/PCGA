const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

for (const directory of ['backend', 'shared', 'scripts']) {
  for (const name of fs.readdirSync(directory)) {
    if (/\.[cm]?js$/.test(name)) execFileSync(process.execPath, ['--check', path.join(directory, name)], { stdio: 'inherit' });
  }
}
