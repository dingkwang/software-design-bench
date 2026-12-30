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

const config = (dependency: string) => `import '${dependency}';\nexport default {};`;

const project = (ignoreWorkspaces: string[], projects: string[], apps: string[]) => ({
  'package.json': { name: 'design-bench-root', workspaces: ['apps/*'], devDependencies: { '@rstest/core': '*' } },
  'knip.json': { ignoreWorkspaces },
  ...Object.fromEntries(
    ['ignored', 'nested', 'dot', 'kept', 'tools', 'a'].flatMap(name => [
      [`node_modules/dependency-of-${name}/package.json`, { name: `dependency-of-${name}`, main: 'index.js' }],
      [`node_modules/dependency-of-${name}/index.js`, ''],
    ])
  ),
  'rstest.config.js': `export default { projects: ${JSON.stringify(projects)} };`,
  ...Object.fromEntries(
    apps.flatMap(app => [
      [`${app}/package.json`, { name: app.replaceAll('/', '-') }],
      [`${app}/rstest.config.js`, config(`dependency-of-${app.split('/').pop()}`)],
    ])
  ),
});

const unlisted = async (files: ReturnType<typeof project>) => {
  const { issues } = await run(files);
  return Object.values(issues.unlisted)
    .flatMap(issues => Object.keys(issues))
    .sort();
};

for (const pattern of ['apps/ignored', 'apps/ign*']) {
  test(`a project config in an ignored workspace is not an entry file: ${pattern}`, async () => {
    const files = project([pattern], ['apps/*/rstest.config.js'], ['apps/ignored']);
    assert.deepEqual(await unlisted(files), []);
  });
}

test('a project config in a nested directory of an ignored workspace', async () => {
  const files = {
    ...project(['apps/ignored'], ['apps/ignored/config/rstest.config.js'], ['apps/ignored']),
    'apps/ignored/config/rstest.config.js': config('dependency-of-nested'),
  };
  assert.deepEqual(await unlisted(files), []);
});

test('a project config in a dot directory of an ignored workspace', async () => {
  const files = {
    ...project(['apps/ignored'], ['apps/ignored/.config/rstest.config.js'], ['apps/ignored']),
    'apps/ignored/.config/rstest.config.js': config('dependency-of-dot'),
  };
  assert.deepEqual(await unlisted(files), []);
});

test('a project config in a workspace that is excepted from the ignored ones', async () => {
  const files = project(['apps/*', '!apps/kept'], ['apps/*/rstest.config.js'], ['apps/ignored', 'apps/kept']);
  assert.deepEqual(await unlisted(files), ['dependency-of-kept']);
});

test('a project config outside the ignored workspaces', async () => {
  const files = {
    ...project(['apps/ignored'], ['tools/rstest.config.js', 'apps/*/rstest.config.js'], ['apps/ignored']),
    'tools/rstest.config.js': config('dependency-of-tools'),
  };
  assert.deepEqual(await unlisted(files), ['dependency-of-tools']);
});

test('nothing is ignored', async () => {
  const files = project([], ['apps/*/rstest.config.js'], ['apps/a']);
  assert.deepEqual(await unlisted(files), ['dependency-of-a']);
});
