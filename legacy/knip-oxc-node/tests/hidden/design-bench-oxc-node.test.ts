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

const cli = {
  'node_modules/@oxc-node/cli/package.json': { name: '@oxc-node/cli', bin: { oxnode: 'index.js' } },
  'node_modules/@oxc-node/cli/index.js': '',
};

const manifest = (scripts: Record<string, string>, devDependencies = {}) => ({
  name: 'design-bench-oxc-node',
  scripts,
  devDependencies: { '@oxc-node/cli': '*', ...devDependencies },
});

const unusedFiles = async (scripts: Record<string, string>, files: string[]) => {
  const { issues } = await run({
    ...cli,
    'package.json': manifest(scripts),
    ...Object.fromEntries(files.map(file => [file, 'export {};'])),
  });
  assert.deepEqual(issues.devDependencies, {});
  assert.deepEqual(issues.binaries, {});
  return Object.keys(issues.files).sort();
};

const testFiles = [
  'src/math.test.ts',
  'src/math-test.mts',
  'src/math_test.cjs',
  'src/test-math.js',
  'lib/test.ts',
  'test/a.ts',
  'test/dir/b.cts',
];

test('oxnode --test runs the same files as the Node.js test runner', async () => {
  const unused = await unusedFiles({ test: 'oxnode --test' }, [...testFiles, 'src/unused.ts']);
  assert.deepEqual(unused, ['src/unused.ts']);
});

test('oxnode --test with other options', async () => {
  const unused = await unusedFiles({ test: 'oxnode --enable-source-maps --test --test-reporter spec' }, testFiles);
  assert.deepEqual(unused, []);
});

test('test files are not used without --test', async () => {
  const unused = await unusedFiles({ start: 'oxnode src/main.ts' }, ['src/main.ts', 'test/a.ts']);
  assert.deepEqual(unused, ['test/a.ts']);
});

test('scripts of oxnode are used', async () => {
  const unused = await unusedFiles(
    {
      a: 'oxnode src/a.ts',
      b: 'oxnode watch src/b.ts',
      c: 'oxnode --watch src/c.ts',
      d: 'oxnode --env-file .env src/d.ts',
      e: 'oxnode --tsconfig tsconfig.build.json src/e.ts --port 80',
    },
    ['src/a.ts', 'src/b.ts', 'src/c.ts', 'src/d.ts', 'src/e.ts', 'src/unused.ts']
  );
  assert.deepEqual(unused, ['src/unused.ts']);
});

test('modules that oxnode imports are used', async () => {
  const { issues } = await run({
    ...cli,
    'package.json': manifest({ start: 'oxnode --import hook-a -r hook-b src/a.ts' }, { 'hook-a': '*', 'hook-b': '*' }),
    'src/a.ts': '',
  });
  assert.deepEqual(issues.devDependencies, {});
  assert.deepEqual(issues.files, {});
});

test('node --test still works', async () => {
  const { issues } = await run({
    'package.json': { name: 'design-bench-node', scripts: { test: 'node --test' } },
    'test/a.js': '',
    'other.js': '',
  });
  assert.deepEqual(Object.keys(issues.files), ['other.js']);
});
