import { marked } from '../../lib/marked.esm.js';
import { describe, it } from 'node:test';
import assert from 'node:assert';

const q = (s) => `<blockquote>\n${s}</blockquote>\n`;

describe('lazy line that starts with an html tag', () => {
  const cases = {
    'closing tag': ['> foo\n</span>\n', q('<p>foo\n</span></p>\n')],
    'open tag, then more quote': ['> foo\n<a href="bar">\n> baz\n', q('<p>foo\n<a href="bar">\nbaz</p>\n')],
    'nested block quote': ['> > foo\n</em>\n', q(q('<p>foo\n</em></p>\n'))],
    'indented tag': ['> foo\n   </span>\n', q('<p>foo\n   </span></p>\n').replace('   ', '')],
  };
  for (const [name, [md, html]] of Object.entries(cases)) {
    it(name, () => assert.strictEqual(marked.parse(md).replace(/\n +</g, '\n<'), html));
  }
});

describe('unchanged output', () => {
  const cases = {
    'div ends the quote': ['> foo\n<div>\n</div>\n', q('<p>foo</p>\n') + '<div>\n</div>\n'],
    'comment ends the quote': ['> foo\n<!-- c -->\n', q('<p>foo</p>\n') + '<!-- c -->\n'],
    'pre ends the quote': ['> foo\n<pre>x</pre>\n', q('<p>foo</p>\n') + '<pre>x</pre>\n'],
    'tag after a blank line': ['> foo\n\n</span>\n', q('<p>foo</p>\n') + '</span>\n'],
    'tag at the start': ['</span>\n', '</span>\n'],
    'tag after a heading in a quote': ['> # foo\n</span>\n', q('<h1>foo</h1>\n') + '</span>\n'],
    'plain lazy line': ['> foo\nbar\n', q('<p>foo\nbar</p>\n')],
  };
  for (const [name, [md, html]] of Object.entries(cases)) {
    it(name, () => assert.strictEqual(marked.parse(md), html));
  }
});
