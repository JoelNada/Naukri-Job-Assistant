import type { ReactNode } from "react";
import { Body, Column, Container, Head, Html, Img, Link, Preview, Row, Section, Text } from "react-email";
import { pic } from "./images";
import { color, font } from "./theme";

export const GUIDE_URL = "https://github.com/JoelNada/Naukri-Job-Assistant#readme";
export const HELP_URL = "https://github.com/JoelNada/Naukri-Job-Assistant/issues";

/* Phones: columns stack, padding shrinks, big type steps down. Gmail, Apple Mail and Outlook apps read these. */
const responsive = `
  @media only screen and (max-width: 620px) {
    .stack { display: block !important; width: 100% !important; max-width: 100% !important; padding-left: 0 !important; padding-right: 0 !important; }
    .stack-gap { padding-top: 12px !important; }
    .pad { padding-left: 18px !important; padding-right: 18px !important; }
    .hero-title { font-size: 28px !important; line-height: 34px !important; }
    .hide-sm { display: none !important; }
    .half { display: inline-block !important; width: 50% !important; }
    .btn-full { display: block !important; width: 100% !important; box-sizing: border-box; text-align: center !important; }
  }
`;

export function Shell({ preview, children }: { preview: string; children: ReactNode }) {
  return (
    <Html lang="en">
      <Head>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <meta name="color-scheme" content="light" />
        <style>{responsive}</style>
      </Head>
      <Preview>{preview}</Preview>
      <Body style={{ margin: 0, padding: 0, backgroundColor: "#f3f6f4", fontFamily: font, color: color.ink }}>
        <Container style={{ width: "100%", maxWidth: 640, margin: "0 auto", padding: "24px 8px" }}>
          <Section style={{ backgroundColor: "#ffffff", borderRadius: 18, border: `1px solid ${color.line}`, overflow: "hidden" }}>{children}</Section>
        </Container>
      </Body>
    </Html>
  );
}

/** The green band at the top: logo and name on the left, a note on the right, then whatever goes under it. */
export function Header({ right, children, wave = true }: { right: ReactNode; children: ReactNode; wave?: boolean }) {
  return (
    <>
      <Section style={{ backgroundColor: color.brandDeep, backgroundImage: `linear-gradient(160deg, ${color.brand} 0%, ${color.brandDeep} 60%)` }}>
        <Section className="pad" style={{ padding: "22px 32px 0" }}>
          <Row>
            <Column style={{ width: 40, verticalAlign: "middle" }}><Img src={pic("logo")} width="30" height="30" alt="" style={{ borderRadius: 7 }} /></Column>
            <Column style={{ verticalAlign: "middle" }}><Text style={{ margin: 0, color: "#ffffff", fontSize: 18, fontWeight: 700 }}>Naukri Job Assistant</Text></Column>
            <Column className="hide-sm" align="right" style={{ verticalAlign: "middle" }}>{right}</Column>
          </Row>
        </Section>
        {children}
      </Section>
      {wave && <Img src={pic("wave")} width="640" height="30" alt="" style={{ width: "100%", height: "auto", display: "block" }} />}
    </>
  );
}

export function Footer() {
  const link = { color: color.soft, fontSize: 13, textDecoration: "none" };
  return (
    <Section className="pad" style={{ padding: "18px 32px 22px", borderTop: `1px solid ${color.line}` }}>
      <Row>
        <Column className="stack" style={{ verticalAlign: "middle" }}>
          <Img src={pic("logo")} width="22" height="22" alt="" style={{ display: "inline-block", verticalAlign: "middle", borderRadius: 5, marginRight: 8 }} />
          <span style={{ fontSize: 14, fontWeight: 700, verticalAlign: "middle" }}>Naukri Job Assistant</span>
        </Column>
        <Column className="stack stack-gap" align="right" style={{ verticalAlign: "middle" }}>
          <Link href={GUIDE_URL} style={link}>Quick guide</Link>
          <span style={{ color: color.line, margin: "0 10px" }}>|</span>
          <Link href={HELP_URL} style={link}>Help &amp; support</Link>
        </Column>
      </Row>
    </Section>
  );
}

/** A filled button with an arrow, as a table so Outlook draws it too. */
export function PrimaryButton({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="btn-full" style={{ display: "inline-block", backgroundColor: color.brandDeep, color: "#ffffff", fontSize: 16, fontWeight: 700, borderRadius: 10, padding: "13px 26px", textDecoration: "none" }}>
      {children}&nbsp;&nbsp;<Img src={pic("arrow-white")} width="16" height="16" alt="" style={{ display: "inline-block", verticalAlign: "-2px" }} />
    </Link>
  );
}
