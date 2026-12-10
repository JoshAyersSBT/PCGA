const fs = require('node:fs');
const path = require('node:path');
const esbuild = require('esbuild');

async function main() {
  const nodeDist = process.env.PCGA_NODE_DIST || path.resolve('.build', 'node-v24.21.0-win-x64');
  for (const name of ['node.exe', 'LICENSE']) {
    if (!fs.existsSync(path.join(nodeDist, name))) {
      throw new Error('Set PCGA_NODE_DIST to an extracted official Windows x64 Node.js distribution containing node.exe and LICENSE.');
    }
  }
  fs.mkdirSync('stage', { recursive: true });
  fs.copyFileSync(path.join(nodeDist, 'node.exe'), 'stage/node.exe');
  fs.copyFileSync(path.join(nodeDist, 'LICENSE'), 'stage/LICENSE.node');
  const build = await esbuild.build({
    entryPoints: ['backend/main.cjs'],
    outfile: 'stage/service.cjs',
    platform: 'node',
    target: 'node22',
    bundle: true,
    metafile: true
  });
  const dependencyNames = new Set();
  for (const file of Object.keys(build.metafile.inputs)) {
    const match = file.replaceAll('\\', '/').match(/(?:^|\/)node_modules\/((?:@[^/]+\/)?[^/]+)/);
    if (match) dependencyNames.add(match[1]);
  }
  const licenses = [];
  for (const name of [...dependencyNames].sort()) {
    const directory = path.join('node_modules', name);
    const files = fs.readdirSync(directory).filter(file => /^(?:licen[cs]e|copying|notice)(?:[._-]|$)/i.test(file));
    if (!files.length) {
      const pkg = JSON.parse(fs.readFileSync(path.join(directory, 'package.json'), 'utf8'));
      throw new Error(`No license text found for ${name} (${pkg.license})`);
    }
    for (const file of files) licenses.push(`${name} / ${file}\n${fs.readFileSync(path.join(directory, file), 'utf8')}`);
  }
  fs.writeFileSync('stage/DEPENDENCY_LICENSES.txt', licenses.join('\n\n'));
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
