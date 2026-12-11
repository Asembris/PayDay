// Bundle-size regression gate: gzip sizes of the production build against committed budgets.
// Budgets sit roughly 10% above the measured build; raising one is a deliberate, reviewed change.
import { appendFileSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const dist = fileURLToPath(new URL("../dist/assets/", import.meta.url));
const budget = JSON.parse(readFileSync(new URL("../bundle-budget.json", import.meta.url), "utf8"));
const files = readdirSync(dist).map((name) => {
  const bytes = readFileSync(join(dist, name));
  return { name, raw: bytes.length, gzip: gzipSync(bytes, { level: 9 }).length };
});

const sum = (xs) => xs.reduce((n, f) => n + f.gzip, 0);
const js = files.filter((f) => f.name.endsWith(".js"));
const measured = {
  "entry JS": sum(js.filter((f) => /^index-/.test(f.name))),
  "three.js chunk": sum(js.filter((f) => /^three-/.test(f.name))),
  "largest lazy view": Math.max(0, ...js.filter((f) => !/^(index|three)-/.test(f.name)).map((f) => f.gzip)),
  "total JS": sum(js),
  "total CSS": sum(files.filter((f) => f.name.endsWith(".css"))),
  "total fonts": files.filter((f) => f.name.endsWith(".woff2")).reduce((n, f) => n + f.raw, 0),
};

const kb = (n) => `${(n / 1024).toFixed(1)} kB`;
const rows = Object.entries(measured).map(([key, size]) => {
  const limit = budget[key];
  if (limit === undefined) throw new Error(`No budget for ${key}`);
  return { key, size, limit, ok: size <= limit * 1024 };
});
const table = [
  "| Asset group | Size (gzip; fonts raw) | Budget | Headroom | Status |",
  "| --- | ---: | ---: | ---: | :---: |",
  ...rows.map((r) => `| ${r.key} | ${kb(r.size)} | ${r.limit} kB | ${(100 - (r.size / (r.limit * 1024)) * 100).toFixed(0)}% | ${r.ok ? "✅" : "❌"} |`),
].join("\n");
console.log(table);
if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### Bundle budget\n\n${table}\n\n`);
const over = rows.filter((r) => !r.ok);
for (const r of over) console.error(`::error title=Bundle budget::${r.key} is ${kb(r.size)}, over its ${r.limit} kB budget`);
process.exit(over.length ? 1 : 0);
