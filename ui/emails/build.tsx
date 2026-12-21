/**
 * Turns the React Email designs into the templates the app sends.
 *
 * Runs are often started by Windows Task Scheduler with no window and no Node, so the React components are
 * rendered here, at build time, into HTML with Jinja placeholders. When a run ends, the app fills those
 * placeholders with the day's jobs (core/email_templates.py) and sends the result through Gmail, with the
 * pictures from assets/emails/images attached.
 *
 *   npm --prefix ui run emails               writes assets/emails/ (shipped with the app)
 *   npm --prefix ui run emails -- --preview  also writes filled-in samples to ui/emails/preview/
 */
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import type { ReactNode } from "react";
import { render } from "react-email";
import { DailySummary, sample, type Job } from "./DailySummary";
import { PICTURES, png, usePreviewPictures } from "./images";
import { Welcome, welcomeSample } from "./Welcome";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const out = join(root, "assets", "emails");
rmSync(join(out, "images"), { recursive: true, force: true });
mkdirSync(join(out, "images"), { recursive: true });
for (const name of Object.keys(PICTURES)) writeFileSync(join(out, "images", `${name}.png`), png(name));

const placeholderJob: Job = { title: "{{ job.title }}", company: "{{ job.company }}", url: "{{ job.url }}", match: "{{ job.match }}", initial: "{{ job.initial }}", badge: "{{ job.badge }}" };
const counts = Object.fromEntries(["applied", "unconfirmed", "portal", "action", "skipped", "failed"].map((k) => [k, `{{ counts.${k} }}`])) as typeof sample.counts;

const summary = await render(
  <DailySummary
    date="{{ date }}"
    scanned="{{ scanned }}"
    counts={counts}
    applied={[]}
    unconfirmed={[]}
    portal={[]}
    update={{ version: "{{ update.version }}", url: "{{ update.url }}" }}
    when={(name: string, block: ReactNode) => <>{`{% if ${name} %}`}{block}{"{% endif %}"}</>}
    each={(name: string, _jobs: Job[], row: (job: Job) => ReactNode) => <>{`{% for job in ${name} %}`}{row(placeholderJob)}{"{% endfor %}"}</>}
  />,
);
writeFileSync(join(out, "daily_summary.html"), summary);
writeFileSync(join(out, "welcome.html"), await render(<Welcome name="{{ name }}" email="{{ email }}" />));
console.log("Wrote", out);

if (process.argv.includes("--preview")) {
  const previews = join(root, "ui", "emails", "preview");
  mkdirSync(previews, { recursive: true });
  usePreviewPictures(readFileSync(join(root, "assets", "app_icon.png")));
  writeFileSync(join(previews, "daily_summary.html"), await render(<DailySummary {...sample} />));
  writeFileSync(join(previews, "welcome.html"), await render(<Welcome {...welcomeSample} />));
  console.log("Wrote previews to", previews);
}
