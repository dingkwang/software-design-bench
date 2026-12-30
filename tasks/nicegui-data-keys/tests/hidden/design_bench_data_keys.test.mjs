// Behavior test for ":"-prefixed keys in grid rows and chart datasets.
// Run from the repository root: node --test design_bench_data_keys.test.mjs
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

const stub = (code) => "data:text/javascript," + encodeURIComponent(code);
const STUBS = {
  "nicegui-aggrid": stub(`
    const theme = { withPart: () => ({}) };
    export const themeQuartz = theme, themeBalham = theme, themeMaterial = theme, themeAlpine = theme;
    export const colorSchemeVariable = {};
    export const ModuleRegistry = { registerModules() {} };
    export function createGrid(el, options) {
      return globalThis.designBenchGridApi(options);
    }
  `),
  "nicegui-echart": stub(`export const echarts = {}; export async function loadEchartsGL() {}`),
};
registerHooks({
  resolve: (specifier, context, next) =>
    specifier in STUBS ? { url: STUBS[specifier], shortCircuit: true } : next(specifier, context),
});

const calls = [];
let created;
globalThis.designBenchGridApi = (options) => {
  created = options;
  return {
    addGlobalListener() {},
    destroy() {},
    updateGridOptions: (...args) => calls.push(args),
    getRowNode: () => ({ setSelected: (...args) => calls.push(args) }),
  };
};
globalThis.runMethod = (target, name, args) => target[name](...args);
globalThis.logAndEmit = () => {};

const root = process.env.REPO_ROOT ?? process.cwd();
const load = async (file) => (await import(pathToFileURL(path.join(root, "nicegui", file)).href)).default;
const plain = (value) => JSON.parse(JSON.stringify(value));

function instance(component, props) {
  const vm = { $el: {}, $emit() {}, ...props };
  for (const [name, method] of Object.entries(component.methods)) vm[name] = method.bind(vm);
  return vm;
}

async function grid(options) {
  const component = await load("elements/aggrid/aggrid.js");
  const vm = instance(component, { options: { theme: "quartz", columnDefs: [], ...options }, htmlColumns: [], modules: [] });
  vm.update_grid();
  return vm;
}

async function chart(options) {
  const component = await load("elements/echart/echart.js");
  let received;
  const vm = instance(component, { options });
  vm.chart = { getOption: () => undefined, setOption: (value) => (received = value) };
  vm.update_chart();
  return received;
}

const EVIL = "(globalThis.designBenchEvaluated = true)";
const wasEvaluated = () => {
  const result = globalThis.designBenchEvaluated === true;
  delete globalThis.designBenchEvaluated;
  return result;
};

for (const key of ["rowData", "pinnedTopRowData", "pinnedBottomRowData"]) {
  test(`${key} is shown as it is`, async () => {
    const rows = [{ ":x": EVIL, name: "a" }, { nested: { ":y": EVIL } }];
    await grid({ [key]: structuredClone(rows) });
    assert.equal(wasEvaluated(), false);
    assert.deepEqual(plain(created[key]), rows);
  });

  test(`${key} in updateGridOptions is shown as it is`, async () => {
    const vm = await grid({});
    const rows = [{ ":x": EVIL }];
    calls.length = 0;
    vm.run_grid_method("updateGridOptions", { [key]: structuredClone(rows), ":getRowId": "(p) => p.data.id" });
    assert.equal(wasEvaluated(), false);
    assert.deepEqual(plain(calls[0][0][key]), rows);
    assert.equal(calls[0][0].getRowId({ data: { id: 7 } }), 7);
  });
}

test("dynamic grid options next to rows still work", async () => {
  await grid({
    rowData: [{ ":x": "1 + 1" }],
    ":getRowId": "(p) => p.data.id",
    columnDefs: [{ field: ":x", ":valueFormatter": "(p) => p.value + '!'" }],
    defaultColDef: { cellRendererParams: { ":limit": "6 * 7" } },
  });
  assert.equal(created.getRowId({ data: { id: 3 } }), 3);
  assert.equal(created.columnDefs[0].valueFormatter({ value: "a" }), "a!");
  assert.equal(created.defaultColDef.cellRendererParams.limit, 42);
  assert.deepEqual(plain(created.rowData), [{ ":x": "1 + 1" }]);
});

test("dynamic arguments of row methods still work", async () => {
  const vm = await grid({});
  calls.length = 0;
  vm.run_row_method("0", "setSelected", { ":value": "1 + 1" });
  assert.deepEqual(plain(calls[0]), [{ value: 2 }]);
});

test("a chart dataset is shown as it is", async () => {
  const source = [{ ":x": EVIL, y: 1 }];
  const single = await chart({ dataset: { source: structuredClone(source) }, series: [{ type: "bar" }] });
  assert.equal(wasEvaluated(), false);
  assert.deepEqual(plain(single.dataset.source), source);
  const several = await chart({ dataset: [{ id: "raw", source: structuredClone(source) }], series: [{ type: "bar" }] });
  assert.equal(wasEvaluated(), false);
  assert.deepEqual(plain(several.dataset[0].source), source);
});

test("dynamic chart options still work", async () => {
  const options = await chart({
    dataset: { source: [{ ":x": "1 + 1" }] },
    tooltip: { ":formatter": "(p) => p + '%'" },
    yAxis: { axisLabel: { ":formatter": "(v) => '$' + v" } },
    series: [{ type: "bar", label: { ":show": "true" } }],
  });
  assert.equal(options.tooltip.formatter(5), "5%");
  assert.equal(options.yAxis.axisLabel.formatter(5), "$5");
  assert.equal(options.series[0].label.show, true);
});
