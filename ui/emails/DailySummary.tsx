import { Fragment, type ReactNode } from "react";
import { Column, Heading, Img, Link, Row, Section, Text } from "react-email";
import { pic } from "./images";
import { Footer, GUIDE_URL, Header, PrimaryButton, Shell } from "./Shell";
import { color } from "./theme";

export interface Job {
  title: string;
  company: string;
  url: string;
  /** Such as " • 84% match", or empty. */
  match: string;
  initial: string;
  /** Background of the company's letter tile. */
  badge: string;
}

/** What the email shows. In the exported template every value is a Jinja expression the app fills in. */
export interface SummaryProps {
  date: string;
  scanned: string;
  counts: { applied: string; unconfirmed: string; portal: string; action: string; skipped: string; failed: string };
  applied: Job[];
  unconfirmed: Job[];
  portal: Job[];
  /** A newer version on GitHub, or empty. */
  update: { version: string; url: string };
  /** Wraps a block so the exported template can leave it out when it has nothing to show. */
  when?: (name: string, block: ReactNode) => ReactNode;
  /** Repeats a row once per job; the exported template turns it into a Jinja loop. */
  each?: (name: string, jobs: Job[], row: (job: Job) => ReactNode) => ReactNode;
}

const sampleEach = (_: string, jobs: Job[], row: (job: Job) => ReactNode) => jobs.map((job, i) => <Fragment key={i}>{row(job)}</Fragment>);
const sampleWhen = (name: string, block: ReactNode) => (name === "no_applied" ? null : block);

function Stat({ image, value, label, tone, first }: { image: string; value: string; label: string; tone: string; first?: boolean }) {
  return (
    <Column className="half" style={{ width: "25%", padding: "14px 10px", borderLeft: first ? "none" : `1px solid ${color.line}` }}>
      <Row>
        <Column style={{ width: 46, verticalAlign: "middle" }}><Img src={pic(image)} width="38" height="38" alt="" /></Column>
        <Column style={{ verticalAlign: "middle" }}>
          <div style={{ fontSize: 28, lineHeight: "30px", fontWeight: 800, color: tone }}>{value}</div>
          <div style={{ fontSize: 14, color: tone }}>{label}</div>
        </Column>
      </Row>
    </Column>
  );
}

function SmallButton({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} style={{ display: "inline-block", whiteSpace: "nowrap", border: `1px solid ${color.line}`, borderRadius: 8, padding: "6px 10px", fontSize: 13, fontWeight: 600, color: color.ink, backgroundColor: "#ffffff", textDecoration: "none" }}>
      {children} <Img src={pic("arrow-out")} width="12" height="12" alt="" style={{ display: "inline-block", verticalAlign: "-1px" }} />
    </Link>
  );
}

function JobRow({ job, action }: { job: Job; action: string }) {
  return (
    <Row style={{ borderBottom: `1px solid ${color.line}` }}>
      <Column style={{ width: 44, padding: "10px 0", verticalAlign: "middle" }}>
        <div style={{ width: 32, height: 32, lineHeight: "32px", borderRadius: 8, backgroundColor: job.badge, color: "#ffffff", textAlign: "center", fontWeight: 700, fontSize: 15 }}>{job.initial}</div>
      </Column>
      <Column style={{ padding: "10px 6px 10px 0", verticalAlign: "middle" }}>
        <div style={{ fontSize: 15, lineHeight: "20px", fontWeight: 700 }}>{job.title}</div>
        <div style={{ fontSize: 13, lineHeight: "18px", color: color.soft }}>{job.company}<span style={{ color: color.brand }}>{job.match}</span></div>
      </Column>
      <Column align="right" style={{ width: 96, verticalAlign: "middle" }}><SmallButton href={job.url}>{action}</SmallButton></Column>
    </Row>
  );
}

function SideCard({ image, title, note, bg, tone, children }: { image: string; title: ReactNode; note: string; bg: string; tone: string; children: ReactNode }) {
  return (
    <Section style={{ backgroundColor: bg, borderRadius: 14, padding: "14px 16px", marginBottom: 12 }}>
      <Row>
        <Column style={{ width: 34, verticalAlign: "top" }}><Img src={pic(image)} width="24" height="24" alt="" /></Column>
        <Column>
          <Text style={{ margin: 0, fontSize: 16, lineHeight: "22px", fontWeight: 700, color: tone }}>{title}</Text>
          <Text style={{ margin: "2px 0 8px", fontSize: 13, lineHeight: "18px", color: color.soft }}>{note}</Text>
        </Column>
      </Row>
      {children}
    </Section>
  );
}

function SideJob({ job, action }: { job: Job; action: string }) {
  return (
    <Row style={{ marginTop: 6 }}>
      <Column style={{ verticalAlign: "middle" }}>
        <div style={{ fontSize: 15, lineHeight: "20px", fontWeight: 700 }}>{job.title}</div>
        <div style={{ fontSize: 13, lineHeight: "18px", color: color.soft }}>{job.company}<span style={{ color: color.brand }}>{job.match}</span></div>
      </Column>
      <Column align="right" style={{ width: 86, verticalAlign: "middle" }}><SmallButton href={job.url}>{action}</SmallButton></Column>
    </Row>
  );
}

export function DailySummary(p: SummaryProps) {
  const each = p.each ?? sampleEach;
  const when = p.when ?? sampleWhen;
  return (
    <Shell preview={`${p.counts.applied} applied today, ${p.counts.action} need you`}>
      <Header wave={false} right={<span style={{ color: "#e2eee9", fontSize: 14 }}><Img src={pic("calendar")} width="16" height="16" alt="" style={{ display: "inline-block", verticalAlign: "-3px", marginRight: 6 }} />Daily report · {p.date}</span>}>
        <Section className="pad" style={{ padding: "22px 32px 26px" }}>
          <Row>
            <Column className="stack" style={{ verticalAlign: "middle" }}>
              <Heading className="hero-title" style={{ margin: 0, color: "#ffffff", fontSize: 38, lineHeight: "44px", fontWeight: 800, letterSpacing: "-0.6px" }}>
                Your job search,<br /><span style={{ color: "#9fdc6a" }}>at a glance.</span>
              </Heading>
              <Text style={{ margin: "12px 0 0", color: "#e2eee9", fontSize: 16, lineHeight: "24px" }}>The assistant looked at {p.scanned} jobs today. Here's what it did with them.</Text>
            </Column>
            <Column className="hide-sm" align="right" style={{ width: 150, verticalAlign: "middle" }}><Img src={pic("watermark")} width="130" height="130" alt="" /></Column>
          </Row>
        </Section>

        <Section className="pad" style={{ padding: "0 24px 24px" }}>
          <Section style={{ backgroundColor: "#ffffff", borderRadius: 16, border: `1px solid ${color.line}`, boxShadow: "0 8px 24px rgba(10,70,57,0.10)" }}>
            <Row>
              <Stat first image="stat-applied" value={p.counts.applied} label="Applied" tone={color.brand} />
              <Stat image="stat-action" value={p.counts.action} label="Need you" tone={color.marigoldInk} />
              <Stat image="stat-skipped" value={p.counts.skipped} label="Skipped" tone={color.soft} />
              <Stat image="stat-failed" value={p.counts.failed} label="Failed" tone={color.brick} />
            </Row>
          </Section>
        </Section>
      </Header>

      <Section className="pad" style={{ padding: "22px 24px 0" }}>
        <Row>
          <Column className="stack" style={{ width: "56%", verticalAlign: "top", paddingRight: 14 }}>
            <Row>
              <Column style={{ width: 34, verticalAlign: "top" }}><Img src={pic("sec-applied")} width="24" height="24" alt="" /></Column>
              <Column>
                <Text style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>Applied applications ({p.counts.applied})</Text>
                <Text style={{ margin: "2px 0 4px", fontSize: 13, color: color.soft }}>The job sites confirmed these applications.</Text>
              </Column>
            </Row>
            {when("applied", <>{each("applied", p.applied, (job) => <JobRow job={job} action="View job" />)}</>)}
            {when("no_applied", <Text style={{ fontSize: 14, color: color.soft }}>Nothing was applied today.</Text>)}
          </Column>
          <Column className="stack stack-gap" style={{ width: "44%", verticalAlign: "top" }}>
            {when("unconfirmed", (
              <SideCard image="sec-attention" title={<>Need your attention ({p.counts.unconfirmed})</>} note="Sent, but the job site did not confirm." bg="#fdf3dc" tone={color.marigoldInk}>
                {each("unconfirmed", p.unconfirmed, (job) => <SideJob job={job} action="Check" />)}
              </SideCard>
            ))}
            {when("portal", (
              <SideCard image="sec-portal" title={<>Apply on company site ({p.counts.portal})</>} note="These jobs use the company's own site." bg="#ecf1fa" tone={color.sky}>
                {each("portal", p.portal, (job) => <SideJob job={job} action="Apply" />)}
              </SideCard>
            ))}
          </Column>
        </Row>
      </Section>

      {when("update", (
        <Section className="pad" style={{ padding: "8px 24px 0" }}>
          <Section style={{ border: `1px solid ${color.marigold}`, borderRadius: 14, padding: "12px 16px" }}>
            <Row>
              <Column style={{ width: 34, verticalAlign: "middle" }}><Img src={pic("update")} width="24" height="24" alt="" /></Column>
              <Column style={{ verticalAlign: "middle" }}><Text style={{ margin: 0, fontSize: 14, lineHeight: "20px" }}><strong>Version {p.update.version} is out.</strong> Update to get the latest fixes.</Text></Column>
              <Column align="right" style={{ width: 110, verticalAlign: "middle" }}><SmallButton href={p.update.url}>Download</SmallButton></Column>
            </Row>
          </Section>
        </Section>
      ))}

      <Section className="pad" style={{ padding: "22px 32px 26px", textAlign: "center" }}>
        <Text style={{ margin: 0, fontSize: 20, fontWeight: 700 }}>
          <Img src={pic("trend")} width="26" height="26" alt="" style={{ display: "inline-block", verticalAlign: "-6px", marginRight: 8 }} />Keep your search going!
        </Text>
        {when("action_needed", <Text style={{ margin: "6px 0 0", fontSize: 15, color: color.soft }}>{p.counts.action} jobs need your answer. Open the app and go to Action required.</Text>)}
        <Section style={{ marginTop: 16 }}><PrimaryButton href={GUIDE_URL}>Read the quick guide</PrimaryButton></Section>
      </Section>
      <Footer />
    </Shell>
  );
}

const job = (title: string, company: string, match: string, badge: string): Job => ({ title, company, url: "https://www.naukri.com/", match: ` • Naukri${match && ` • ${match} match`}`, initial: company[0], badge });
export const sample: SummaryProps = {
  date: "17 Dec 2026",
  scanned: "86",
  counts: { applied: "4", unconfirmed: "1", portal: "1", action: "3", skipped: "64", failed: "1" },
  applied: [
    job("Senior Data Analyst", "Razorpay", "84%", "#265a8f"),
    job("Data Analyst, Growth", "Swiggy", "78%", "#d9822b"),
    job("Business Intelligence Analyst", "Freshworks", "74%", "#0d5c4a"),
    job("Product Analyst", "Zepto", "71%", "#7b3fa0"),
  ],
  unconfirmed: [job("Analytics Engineer", "PhonePe", "69%", "#5b3fa0")],
  portal: [job("Data Analyst II", "Microsoft", "", "#265a8f")],
  update: { version: "2.1.0", url: "https://github.com/JoelNada/Naukri-Job-Assistant/releases/" },
};
