import * as prettier from "../../index.js";

const format = (source, parser) => prettier.format(source, { parser });

const selectorLists = [
  ["empty double-quoted value", 'a[href=""]'],
  ["empty single-quoted value", "a[href='']"],
  ["escaped double quote", String.raw`a[title="x\"y"]`],
  ["escaped single quote", String.raw`a[title='x\'y']`],
  ["escaped backslash before the closing quote", String.raw`a[title="x\\"]`],
  ["other quote inside", `a[title="it's"]`],
];

describe.each(["scss", "less"])("comment in a selector list (%s)", (parser) => {
  test.each(selectorLists)("%s", async (_name, selector) => {
    const expected = `${selector}, // comment\nfoo ${selector} {\n  color: red;\n}\n`;
    const source = expected.replace("  color", "      color");

    await expect(format(source, parser)).resolves.toBe(expected);
  });

  test("a line break in a string", async () => {
    const source = 'a[title="x\\\ny"], // comment\nfoo a[href=""] {\n  color: red;\n}\n';

    await expect(format(source, parser)).resolves.toBe(source);
  });

  test("comment markers in strings are not comments", async () => {
    await expect(
      format(
        String.raw`a[href="//x"],a[href='/*'],a[title="\"//"]{color:red}`,
        parser,
      ),
    ).resolves.toBe(
      `a[href="//x"],\na[href="/*"],\na[title='"//'] {\n  color: red;\n}\n`,
    );
  });
});
