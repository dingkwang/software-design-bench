import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, realpathSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import { main } from '../src/index.ts';
import { createOptions } from './helpers/create-options.ts';

const run = async (files: Record<string, string | object>) => {
  const cwd = realpathSync(mkdtempSync(join(tmpdir(), 'knip-design-bench-')));
  for (const [name, content] of Object.entries(files)) {
    const filePath = join(cwd, name);
    mkdirSync(dirname(filePath), { recursive: true });
    writeFileSync(filePath, typeof content === 'string' ? content : JSON.stringify(content));
  }
  return main(await createOptions({ cwd }));
};

const project = (config: object) => ({
  'knip.json': config,
  'package.json': { name: 'design-bench-root', workspaces: ['packages/*'] },
  'packages/a/package.json': { name: 'a', scripts: { build: 'some-binary' }, dependencies: { '@org/a': '*', zod: '*' } },
  'packages/a/index.js': "import 'zod';\nimport './missing.js';",
  'packages/b/package.json': { name: 'b', dependencies: { '@org/b': '*' } },
  'packages/b/index.js': '',
});

const ignores = {
  ignoreDependencies: ['@org/.+', 'unused-dependency'],
  ignoreBinaries: ['some-binary', 'unused-binary'],
  ignoreUnresolved: ['./missing.js', './unused.js'],
};

const hints = [
  { type: 'ignoreDependencies', workspaceName: '.', identifier: 'unused-dependency' },
  { type: 'ignoreBinaries', workspaceName: '.', identifier: 'unused-binary' },
  { type: 'ignoreUnresolved', workspaceName: '.', identifier: './unused.js' },
];

for (const [name, config] of Object.entries({
  'ignored root': { ignoreWorkspaces: ['.'], ...ignores },
  'analyzed root': ignores,
})) {
  test(`top-level ignores apply to the workspaces: ${name}`, async () => {
    const { counters, configurationHints } = await run(project(config));
    assert.equal(counters.dependencies, 0);
    assert.equal(counters.binaries, 0);
    assert.equal(counters.unresolved, 0);
    assert.deepEqual(configurationHints, hints);
  });
}

test('issues that no ignore matches are still reported', async () => {
  const { issues, configurationHints } = await run(project({ ignoreWorkspaces: ['.'], ignoreDependencies: ['@org/a'] }));
  const symbols = (records: Record<string, object>) => Object.values(records).flatMap(record => Object.keys(record));
  assert.deepEqual(symbols(issues.dependencies), ['@org/b']);
  assert.deepEqual(symbols(issues.binaries), ['some-binary']);
  assert.deepEqual(symbols(issues.unresolved), ['./missing.js']);
  assert.deepEqual(configurationHints, []);
});

test('ignores of a workspace come first', async () => {
  const { counters, configurationHints } = await run(
    project({
      ignoreWorkspaces: ['.'],
      ...ignores,
      workspaces: { 'packages/a': { ignoreDependencies: ['@org/a'] } },
    })
  );
  assert.equal(counters.dependencies, 0);
  assert.deepEqual(configurationHints, hints);
});
