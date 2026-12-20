import { useEffect, useRef, type CSSProperties } from "react";
import "./signin.css";

interface SignInProps {
  /** Opens Google sign-in in the browser; resolves when the user finishes or gives up. */
  onGoogle: () => void;
  onSkip: () => void;
  waiting: boolean;
  error: string;
}

const TITLE = "Let's get you hired.";

/** The first screen: sign in with Google, which also connects Gmail for the daily summary. */
export function SignIn({ onGoogle, onSkip, waiting, error }: SignInProps) {
  const root = useRef<HTMLDivElement>(null);
  const dust = useRef<HTMLCanvasElement>(null);

  // The light and the tile lean towards the pointer.
  useEffect(() => {
    const el = root.current!;
    const move = (event: PointerEvent) => {
      el.style.setProperty("--lx", ((event.clientX / innerWidth) * 2 - 1).toFixed(3));
      el.style.setProperty("--ly", ((event.clientY / innerHeight) * 2 - 1).toFixed(3));
    };
    addEventListener("pointermove", move);
    return () => removeEventListener("pointermove", move);
  }, []);

  // Specks of dust drifting through the beam.
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const canvas = dust.current!;
    const ctx = canvas.getContext("2d")!;
    let frame = 0;
    const specks = Array.from({ length: 70 }, () => ({ x: Math.random(), y: Math.random() * 0.55, r: Math.random() * 1.3 + 0.3, v: Math.random() * 0.00025 + 0.00008, a: Math.random() * 0.5 + 0.15 }));
    const draw = () => {
      const { clientWidth: w, clientHeight: h } = canvas;
      if (canvas.width !== w * devicePixelRatio) {
        canvas.width = w * devicePixelRatio;
        canvas.height = h * devicePixelRatio;
      }
      ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
      ctx.clearRect(0, 0, w, h);
      for (const s of specks) {
        s.y += s.v;
        s.x += Math.sin(s.y * 40) * 0.0002;
        if (s.y > 0.55) Object.assign(s, { y: 0, x: 0.38 + Math.random() * 0.24 });
        // Only specks inside the cone of light show.
        const inBeam = Math.max(0, 1 - Math.abs(s.x - 0.5) / (0.06 + s.y * 0.35));
        ctx.globalAlpha = s.a * inBeam;
        ctx.fillStyle = "#ffe9bf";
        ctx.beginPath();
        ctx.arc(s.x * w, s.y * h, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);

  const delay = (seconds: number): CSSProperties => ({ animationDelay: `${seconds}s` });
  return (
    <div ref={root} className="signin">
      <div className="floor" />
      <div className="scene">
        <div className="beam"><i /></div>
        <div className="rings"><i /><i /><i /></div>
        <canvas ref={dust} aria-hidden />
        <div className="shadow"><i /></div>
        <div className="drop">
          <div className="key">
            {/* The app's mark: the marigold briefcase with the tick, a light running round its outline. */}
            <svg viewBox="0 0 48 48" fill="none" aria-label="Naukri Job Assistant">
              <path d="M17 16v-2.5a3.5 3.5 0 0 1 3.5-3.5h5a3.5 3.5 0 0 1 3.5 3.5V16" stroke="#f2b134" strokeWidth="3.5" />
              <rect x="7" y="15.5" width="32" height="23" rx="5" fill="#f2b134" />
              <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#0c2c23" strokeWidth="10" strokeLinejoin="round" strokeLinecap="round" />
              <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#fff" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
              <rect x="7" y="15.5" width="32" height="23" rx="5" pathLength={100} className="trace" />
            </svg>
            <span className="live" aria-hidden />
            <span className="sheen" />
          </div>
        </div>
        <main className="stage">
          <h1 aria-label={TITLE}>
            {[...TITLE].map((c, i) => <span key={i} aria-hidden className="c" style={delay(0.45 + i * 0.03)}>{c}</span>)}
          </h1>
          <p className="lede rise" style={delay(0.95)}>Naukri Job Assistant finds, matches and applies for you. Sign in to get each day's results by email.</p>
          <button type="button" className="google rise" style={delay(1.05)} disabled={waiting} onClick={onGoogle}>
            {waiting ? <span className="spin" aria-hidden /> : <GoogleG />}
            {waiting ? "Waiting for Google" : "Continue with Google"}
          </button>
          <div aria-live="polite">{error && <p className="error">{error}</p>}</div>
          <p className="note rise" style={delay(1.2)}>Uses your Gmail only to send you your own summaries. The app cannot read, change or delete your mail.</p>
          <button type="button" className="skip rise" style={delay(1.3)} onClick={onSkip}>Continue without signing in</button>
        </main>
      </div>
      <div className="vig" />
      <svg className="grain" aria-hidden>
        <filter id="signin-grain"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves={2} stitchTiles="stitch" /></filter>
        <rect width="100%" height="100%" filter="url(#signin-grain)" />
      </svg>
    </div>
  );
}

function GoogleG() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path fill="#4285f4" d="M22.56 12.25q0-1.17-.2-2.25H12v4.26h5.92a5 5 0 0 1-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09" />
      <path fill="#34a853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77A6.6 6.6 0 0 1 12 18.63a6.6 6.6 0 0 1-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23" />
      <path fill="#fbbc05" d="M5.84 14.09a6.6 6.6 0 0 1 0-4.18V7.07H2.18A11 11 0 0 0 1 12c0 1.78.43 3.45 1.18 4.93l2.85-2.22z" />
      <path fill="#ea4335" d="M12 5.38a6 6 0 0 1 4.21 1.64l3.15-3.15A10.6 10.6 0 0 0 12 1C7.7 1 3.99 3.47 2.18 7.07l3.66 2.84A6.6 6.6 0 0 1 12 5.38" />
    </svg>
  );
}
