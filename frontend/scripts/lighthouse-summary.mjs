// Renders the Lighthouse CI manifest as a GitHub Actions job summary table.
import { appendFileSync, readFileSync } from "node:fs";

const runs = JSON.parse(readFileSync(".lighthouseci/manifest.json", "utf8"));
const pct = (n) => (n == null ? "–" : String(Math.round(n * 100)));
const table = [
  "| Page | Performance | Accessibility | Best practices | SEO |",
  "| --- | ---: | ---: | ---: | ---: |",
  ...runs.map(({ url, summary: s }) =>
    `| \`${new URL(url).hash || "/"}\` | ${pct(s.performance)} | ${pct(s.accessibility)} | ${pct(s["best-practices"])} | ${pct(s.seo)} |`,
  ),
].join("\n");
console.log(table);
if (process.env.GITHUB_STEP_SUMMARY) {
  appendFileSync(
    process.env.GITHUB_STEP_SUMMARY,
    `### Lighthouse (desktop preset)\n\n${table}\n\nAccessibility ≥ 95, best practices ≥ 90 and SEO ≥ 90 fail the job; performance < 70 warns (shared runners are noisy).\n\n`,
  );
}
