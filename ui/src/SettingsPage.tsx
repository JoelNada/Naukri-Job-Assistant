import { Mail, Send, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, type Settings } from "./api";
import { Card, Field, StatusBadge, Switch } from "./components";
import { useHighlight } from "./motion";
import { PageHead } from "./pages";
import { useStore } from "./store";

const PROFILE: [string, string, string?][] = [
  ["full_name", "Full name"],
  ["total_experience", "Total experience", "3 years"],
  ["current_ctc", "Current CTC", "8 LPA"],
  ["expected_ctc", "Expected CTC", "12 LPA"],
  ["notice_period", "Notice period", "30 days"],
  ["current_location", "Current city"],
  ["preferred_locations", "Preferred cities"],
  ["willing_to_relocate", "Willing to relocate", "Yes"],
];

export function SettingsPage() {
  const [tab, setTab] = useState<"profile" | "email">("profile");
  const { info, startTour, act } = useStore();
  const [checking, setChecking] = useState(false);
  const check = async () => {
    setChecking(true);
    await act(api.checkForUpdates, (text) => text);
    setChecking(false);
  };
  const { menu, highlight } = useHighlight<HTMLDivElement>(tab);
  const tabs = [["profile", "Profile & Gemini AI"], ["email", "Email"]] as const;
  return (
    <div className="mx-auto max-w-4xl">
      <PageHead title="Settings" note="Saved on this computer. Keys and passwords are kept in Windows Credential Manager.">
        <span className="text-soft">Version {info.version}</span>
        <button type="button" className="btn" onClick={startTour}>What's new</button>
        <button type="button" className="btn" disabled={checking} onClick={() => void check()}>{checking ? "Checking" : "Check for updates"}</button>
      </PageHead>
      <div ref={menu} role="tablist" aria-label="Settings sections" data-rise data-tour="settings" className="relative mb-4 flex gap-6 border-b border-line">
        <span ref={highlight} aria-hidden className="highlight border-b-2 border-brand" />
        {tabs.map(([id, label]) => (
          <button
            key={id}
            id={`tab-${id}`}
            role="tab"
            aria-selected={tab === id}
            aria-controls={`panel-${id}`}
            tabIndex={tab === id ? 0 : -1}
            onClick={() => setTab(id)}
            onKeyDown={(event) => {
              if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
              const other = id === "profile" ? "email" : "profile";
              setTab(other);
              document.getElementById(`tab-${other}`)!.focus();
            }}
            className={`relative -mb-px pb-2.5 text-base font-medium ${tab === id ? "text-ink" : "text-soft hover:text-ink"}`}
          >
            {label}
          </button>
        ))}
      </div>
      {/* Both stay mounted, so switching tabs does not lose what was typed. */}
      <div id="panel-profile" role="tabpanel" aria-labelledby="tab-profile" hidden={tab !== "profile"} className={tab === "profile" ? "rise-in" : undefined}><ProfileSettings /></div>
      <div id="panel-email" role="tabpanel" aria-labelledby="tab-email" hidden={tab !== "email"} className={tab === "email" ? "rise-in" : undefined}><EmailSettings /></div>
    </div>
  );
}

/** Edits some settings as one form. Secrets start empty and are only sent when the user types one. */
function useSettingsForm(pick: (s: Settings) => Record<string, string>, toChanges: (form: Record<string, string>) => object) {
  const { settings, setSettings, act } = useStore();
  const savedKey = JSON.stringify(pick(settings));
  const [form, setForm] = useState<Record<string, string>>(() => JSON.parse(savedKey));
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => setForm(JSON.parse(savedKey)), [savedKey]);
  const save = () =>
    act(async () => {
      try {
        const next = await api.saveSettings(toChanges(form));
        setErrors({});
        setSettings(next);
        setForm(pick(next));
      } catch (error) {
        if (error instanceof ApiError) setErrors(error.fields);
        throw error;
      }
    }, "Settings saved");
  const bind = (key: string) => ({
    value: form[key] ?? "",
    onChange: (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value }),
  });
  return { bind, errors, save, dirty: JSON.stringify(form) !== savedKey };
}

interface SecretProps {
  name: "gemini_api_key";
  label: string;
  hint?: string;
  bind: object;
}
function SecretField({ name, label, hint, bind }: SecretProps) {
  const { act, settings, setSettings } = useStore();
  const saved = settings.secrets_saved[name];
  return (
    <div>
      <Field label={label} hint={saved ? "Saved. Type a new one to replace it." : hint}>
        {(p) => <input {...p} {...bind} type="password" autoComplete="off" placeholder={saved ? "••••••••••••" : ""} className="field" />}
      </Field>
      {saved && (
        <button type="button" className="link mt-1 text-sm" onClick={() => void act(async () => setSettings(await api.saveSettings({ [name]: "" })), "Removed")}>
          Remove saved key
        </button>
      )}
    </div>
  );
}

function ProfileSettings() {
  const { settings, setSettings, status, act } = useStore();
  const [filling, setFilling] = useState(false);
  const { bind, save, dirty } = useSettingsForm(
    (s) => ({ ...s.candidate_profile, gemini_model: s.gemini_model, gemini_api_key: "" }),
    ({ gemini_model, gemini_api_key, ...candidate_profile }) => ({ candidate_profile, gemini_model, ...(gemini_api_key && { gemini_api_key }) }),
  );
  const autofill = async () => {
    if (dirty && !(await save())) return;
    setFilling(true);
    await act(async () => setSettings(await api.autofill()), "Filled in from your resume. Check your details here and your keywords on the dashboard.");
    setFilling(false);
  };
  const chooseResume = () =>
    act(async () => {
      const next = await api.chooseResume();
      if (next) setSettings(next);
    });
  const models = [...new Set([settings.gemini_model, ...settings.model_options])];
  return (
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      <Card title="Gemini AI" note="Answers screening questions and scores how well a job matches">
        <div className="grid gap-4 sm:grid-cols-[1.6fr_1fr]">
          <SecretField name="gemini_api_key" label="API key" hint="Create a key in Google AI Studio and paste it here." bind={bind("gemini_api_key")} />
          <Field label="Model">{(p) => <select {...p} {...bind("gemini_model")} className="field">{models.map((m) => <option key={m}>{m}</option>)}</select>}</Field>
        </div>
      </Card>
      <Card title="Resume" note="PDF, Word or text file">
        <div className="flex flex-wrap items-center gap-2.5">
          <p className="min-w-0 flex-1 truncate" title={settings.resume_path}>{status.setup.resume ?? <span className="text-soft">No file chosen</span>}</p>
          <button type="button" className="btn" onClick={() => void chooseResume()}>Choose file</button>
          <button type="button" className="btn" disabled={filling} onClick={() => void autofill()}>
            <Sparkles aria-hidden className="size-4" />{filling ? "Reading your resume" : "Fill in from resume"}
          </button>
        </div>
      </Card>
      <Card title="Your details" note="Used to answer recruiters' questions. Jobs asking for something left blank here may be skipped.">
        <div className="grid gap-4 sm:grid-cols-2">
          {PROFILE.map(([key, label, example]) => (
            <Field key={key} label={label}>{(p) => <input {...p} {...bind(key)} placeholder={example && `For example, ${example}`} className="field" />}</Field>
          ))}
          <Field label="Key skills" hint="Separate with commas" className="sm:col-span-2">{(p) => <textarea {...p} {...bind("skills")} rows={2} className="field" />}</Field>
          <Field label="Anything else the AI should know" className="sm:col-span-2">{(p) => <textarea {...p} {...bind("additional_notes")} rows={2} className="field" />}</Field>
        </div>
      </Card>
      <SaveBar dirty={dirty} />
    </form>
  );
}

function EmailSettings() {
  const { settings, setSettings, act } = useStore();
  const { gmail } = settings;
  const [busy, setBusy] = useState<"" | "connecting" | "sending">("");
  const { bind, errors, save, dirty } = useSettingsForm((s) => ({ notify_email_to: s.notify_email_to }), (form) => form);
  const run = async (kind: "connecting" | "sending", action: () => Promise<boolean>) => {
    setBusy(kind);
    await action();
    setBusy("");
  };
  const connect = () => run("connecting", () => act(async () => setSettings(await api.connectGmail()), "Gmail connected. A welcome email is on its way."));
  const disconnect = () => act(async () => setSettings(await api.disconnectGmail()), "Gmail disconnected");
  const test = () => run("sending", async () => (dirty && !(await save()) ? false : act(api.testEmail, (text) => text)));
  const toggle = (on: boolean) => act(async () => setSettings(await api.saveSettings({ email_summary_enabled: on })));

  if (!gmail.address) {
    return (
      <Card title="Gmail" note="Get a summary of the day's applications in your inbox after every run">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-4 rounded-lg bg-paper p-4">
          <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-full bg-surface text-brand"><Mail className="size-5" /></span>
          <div className="min-w-0 flex-1 basis-64">
            <p className="font-medium">{busy === "connecting" ? "Finish signing in to Google in your browser" : "Connect the Gmail account you check most"}</p>
            <p className="text-sm text-soft">
              {busy === "connecting"
                ? "A Google sign-in page opened in your browser. Come back here when it says Gmail is connected."
                : "Emails are sent from your own Gmail to yourself. The app can only send; it cannot read, change or delete your mail."}
            </p>
          </div>
          <button type="button" className="btn btn-primary" disabled={!gmail.available || !!busy} onClick={() => void connect()}>
            <GoogleMark />{busy === "connecting" ? "Waiting for Google" : "Connect Gmail"}
          </button>
        </div>
        {!gmail.available && <p className="mt-3 text-sm text-brick">Gmail sign-in is not set up in this copy of the app yet.</p>}
      </Card>
    );
  }
  return (
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      <Card
        title="Gmail"
        note="Summaries are sent from this account to you after every live run"
        action={<button type="button" className="btn" disabled={!!busy} onClick={() => void test()}><Send aria-hidden className="size-4" />{busy === "sending" ? "Sending" : "Send today's summary now"}</button>}
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border border-line p-3.5">
          <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-brand-tint text-lg font-semibold text-brand-deep">{(gmail.name || gmail.address)[0].toUpperCase()}</span>
          <div className="min-w-0 flex-1">
            <p className="flex flex-wrap items-center gap-2 font-medium">
              {gmail.name || gmail.address}
              <StatusBadge variant="success" live>Connected</StatusBadge>
            </p>
            <p className="truncate text-sm text-soft">{gmail.address}</p>
          </div>
          <button type="button" className="link text-sm" onClick={() => void disconnect()}>Disconnect</button>
        </div>
        <div className="mt-4 space-y-4">
          <Switch label="Email me after each run" hint="A summary of everything applied to today, with links to each job" checked={settings.email_summary_enabled} onChange={(on) => void toggle(on)} />
          <Field label="Send to" hint={`Leave empty to send to ${gmail.address}`} error={errors.notify_email_to}>
            {(p) => <input {...p} {...bind("notify_email_to")} type="email" placeholder="Same as the account above" className="field max-w-md" />}
          </Field>
        </div>
      </Card>
      <SaveBar dirty={dirty} />
    </form>
  );
}

/** Google's "G", drawn in white so it sits on the green button. */
function GoogleMark() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-4" fill="currentColor">
      <path d="M21.35 11.1H12v2.98h5.35c-.23 1.4-1.66 4.1-5.35 4.1-3.22 0-5.85-2.67-5.85-5.96S8.78 6.26 12 6.26c1.83 0 3.06.78 3.76 1.45l2.56-2.47C16.7 3.72 14.56 2.8 12 2.8 6.92 2.8 2.8 6.92 2.8 12s4.12 9.2 9.2 9.2c5.31 0 8.83-3.73 8.83-8.99 0-.6-.07-1.06-.15-1.51Z" />
    </svg>
  );
}

function SaveBar({ dirty }: { dirty: boolean }) {
  return (
    <div className="flex items-center justify-end gap-4">
      {dirty && <span className="text-soft">You have unsaved changes</span>}
      <button className="btn btn-primary" disabled={!dirty}>Save settings</button>
    </div>
  );
}
