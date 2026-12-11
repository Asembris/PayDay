// GitHub Actions job summaries for frontend reports. Prints Markdown; missing reports print nothing.
import { existsSync, readFileSync } from "node:fs";

const read = (path) => (existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : null);
const kind = process.argv[2];

if (kind === "coverage") {
  const t = read("coverage/coverage-summary.json")?.total;
  if (t) {
    console.log("### Frontend unit coverage (reported, not gated)\n");
    console.log("| Statements | Branches | Functions | Lines |\n| ---: | ---: | ---: | ---: |");
    console.log(`| ${t.statements.pct}% | ${t.branches.pct}% | ${t.functions.pct}% | ${t.lines.pct}% |\n`);
  }
} else if (kind === "e2e") {
  const r = read("test-results/e2e.json")?.stats;
  if (r) {
    console.log("### Playwright E2E\n");
    console.log(
      `${r.expected} passed · ${r.unexpected} failed · ${r.flaky} flaky · ${r.skipped} skipped in ${(r.duration / 1000).toFixed(1)} s (limit 120 s)\n`,
    );
    console.log(
      "Real FastAPI backend serving the production bundle; third-party browser requests are blocked and fail the run; axe WCAG 2.1 AA on desktop and mobile.\n",
    );
  }
} else {
  console.error("usage: ci-summary.mjs coverage|e2e");
  process.exit(2);
}
