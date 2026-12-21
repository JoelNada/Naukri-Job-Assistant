import { Column, Heading, Img, Row, Section, Text } from "react-email";
import { pic } from "./images";
import { Footer, GUIDE_URL, Header, PrimaryButton, Shell } from "./Shell";
import { color } from "./theme";

export interface WelcomeProps {
  name: string;
  email: string;
}

const STEPS: [string, string, string][] = [
  ["step-resume", "Add your resume & Gemini key", "Get better job matches and let the assistant answer recruiter questions for you."],
  ["step-search", "Choose what to search for", "Set job titles, keywords and locations that match your goals."],
  ["step-run", "Start a run", "Try Practice mode first, review the results, then switch to Live apply when you're ready."],
];
const PERKS: [string, string, string][] = [
  ["perk-time", "Save time", "Automate repetitive job applications"],
  ["perk-match", "Better matches", "Use your resume to find relevant roles"],
  ["perk-mail", "Stay updated", "Get a daily summary in your inbox"],
];

export function Welcome({ name, email }: WelcomeProps) {
  return (
    <Shell preview="You're signed in. Get started in 3 simple steps.">
      <Header right={<Text style={{ margin: 0, color: "#cfe3db", fontSize: 13 }}>AI-powered job search automation</Text>}>
        <Section className="pad" style={{ padding: "26px 32px 8px" }}>
          <Row>
            <Column className="stack" style={{ verticalAlign: "middle" }}>
              <Heading className="hero-title" style={{ margin: 0, color: "#ffffff", fontSize: 34, lineHeight: "40px", fontWeight: 800, letterSpacing: "-0.5px" }}>
                Welcome to Naukri Job Assistant, <span style={{ color: "#9fdc6a" }}>{name}!</span> 👋
              </Heading>
              <Text style={{ margin: "12px 0 0", color: "#e2eee9", fontSize: 16, lineHeight: "24px" }}>
                Automate your job search, apply smarter and stay updated with a daily application summary.
              </Text>
            </Column>
            <Column className="hide-sm" style={{ width: 200, verticalAlign: "bottom" }} align="right">
              <Img src={pic("rocket")} width="200" height="167" alt="" />
            </Column>
          </Row>
        </Section>
      </Header>

      <Section className="pad" style={{ padding: "6px 32px 0" }}>
        <Heading as="h2" style={{ fontSize: 20, margin: "0 0 14px", fontWeight: 700 }}>Get started in 3 simple steps</Heading>
        {STEPS.map(([image, title, note], i) => (
          <Row key={title} style={{ marginBottom: 10 }}>
            <Column style={{ width: 44, verticalAlign: "middle" }}>
              <div style={{ width: 30, height: 30, lineHeight: "30px", borderRadius: 15, border: `1.5px solid ${color.brand}`, backgroundColor: color.brandTint, color: color.brandDeep, fontWeight: 700, fontSize: 14, textAlign: "center" }}>{i + 1}</div>
            </Column>
            <Column style={{ border: `1px solid ${color.line}`, borderRadius: 14, padding: "12px 14px" }}>
              <Row>
                <Column style={{ width: 70, verticalAlign: "middle" }}><Img src={pic(image)} width="56" height="56" alt="" /></Column>
                <Column style={{ verticalAlign: "middle" }}>
                  <Text style={{ margin: 0, fontSize: 17, lineHeight: "22px", fontWeight: 700 }}>{title}</Text>
                  <Text style={{ margin: "3px 0 0", fontSize: 14, lineHeight: "20px", color: color.soft }}>{note}</Text>
                </Column>
              </Row>
            </Column>
          </Row>
        ))}
      </Section>

      <Section className="pad" style={{ padding: "16px 32px 0" }}>
        <Row>
          <Column className="stack" style={{ width: "50%", paddingRight: 8 }}>
            <PrimaryButton href={GUIDE_URL}>Read the quick guide</PrimaryButton>
          </Column>
          <Column className="stack stack-gap" style={{ width: "50%" }}>
            <Text style={{ margin: 0, fontSize: 14, lineHeight: "20px", color: color.soft }}>
              Signed in as <strong style={{ color: color.ink }}>{email}</strong>. Your first summary arrives after your next live run.
            </Text>
          </Column>
        </Row>
      </Section>

      <Section className="pad" style={{ padding: "20px 32px 0" }}>
        <Section style={{ backgroundColor: "#eef6f1", borderRadius: 14, padding: "16px 18px" }}>
          <Row>
            <Column style={{ width: 52, verticalAlign: "top" }}><Img src={pic("lock")} width="40" height="40" alt="" /></Column>
            <Column>
              <Text style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>Your data stays private</Text>
              <Text style={{ margin: "3px 0 0", fontSize: 14, lineHeight: "20px", color: color.soft }}>
                The app only asks for permission to send email through your Gmail. It cannot read, delete or change your emails.
              </Text>
            </Column>
          </Row>
        </Section>
      </Section>

      <Section className="pad" style={{ padding: "18px 32px 18px" }}>
        <Row>
          {PERKS.map(([image, title, note], i) => (
            <Column key={title} className="stack stack-gap" style={{ width: "33%", verticalAlign: "top", padding: "4px 10px", borderLeft: i ? `1px solid ${color.line}` : "none" }}>
              <Row>
                <Column style={{ width: 30, verticalAlign: "top" }}><Img src={pic(image)} width="22" height="22" alt="" /></Column>
                <Column>
                  <Text style={{ margin: 0, fontSize: 15, fontWeight: 700 }}>{title}</Text>
                  <Text style={{ margin: "2px 0 0", fontSize: 13, lineHeight: "18px", color: color.soft }}>{note}</Text>
                </Column>
              </Row>
            </Column>
          ))}
        </Row>
      </Section>
      <Footer />
    </Shell>
  );
}

export const welcomeSample: WelcomeProps = { name: "Adithya", email: "you@gmail.com" };
