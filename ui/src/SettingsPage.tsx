import { Mail, Send, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, type Settings } from "./api";
import { LinkButton } from "@/components/base/buttons/link-button";
import { Tab, TabList, TabPanel, Tabs } from "@/components/base/tabs/tabs";
import { Card, Field, Switch, Tag } from "./components";
import { Button, Choice, TextArea, TextInput } from "./kit";
import { PageHead } from "./pages";
import { useStore } from "./store";

const PROFILE: [string, string, string?][] = [
  ["full_name", "Full name"],
  ["current_company", "Current company"],
  ["current_title", "Current job title"],
  ["total_experience", "Total experience", "3 years"],
  ["current_ctc", "Current CTC", "8 LPA"],
  ["expected_ctc", "Expected CTC", "12 LPA"],
  ["notice_period", "Notice period", "30 days"],
  ["current_location", "Current city"],
  ["preferred_locations", "Preferred cities"],
  ["willing_to_relocate", "Willing to relocate", "Yes"],
  ["work_authorization", "Work authorization", "Authorized to work in India"],
  ["linkedin_url", "LinkedIn URL", "https://linkedin.com/in/..."],
  ["github_url", "GitHub or portfolio URL", "https://github.com/..."],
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
  const tabs = [["profile", "Profile & Gemini AI"], ["email", "Email"]] as const;
  return (
    <div className="mx-auto max-w-4xl">
      <PageHead title="Settings" note={`Saved on this computer. Keys and passwords are kept in ${info.secretStore}.`}>
        <span className="text-soft">Version {info.version}</span>
        <Button variant="secondary" type="button" onClick={startTour}>What's new</Button>
        <Button variant="secondary" type="button" disabled={checking} onClick={() => void check()}>{checking ? "Checking" : "Check for updates"}</Button>
      </PageHead>
      <Tabs selectedKey={tab} onSelectionChange={(key) => setTab(key as typeof tab)} className="gap-0">
        <div data-rise data-tour="settings" className="mb-4">
          <TabList aria-label="Settings sections">
            {tabs.map(([id, label]) => <Tab key={id} id={id} className="text-base">{label}</Tab>)}
          </TabList>
        </div>
        {/* Both stay mounted, so switching tabs does not lose what was typed. */}
        <TabPanel id="profile" shouldForceMount className="data-[inert]:hidden"><ProfileSettings /></TabPanel>
        <TabPanel id="email" shouldForceMount className="data-[inert]:hidden"><EmailSettings /></TabPanel>
      </Tabs>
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
  return { form, setForm, bind, errors, save, dirty: JSON.stringify(form) !== savedKey };
}

interface SecretProps {
  name: "gemini_api_key" | "ai_fallback_api_key";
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
        {(p) => <TextInput {...p} {...bind} type="password" autoComplete="off" placeholder={saved ? "••••••••••••" : ""} />}
      </Field>
      {saved && (
        <LinkButton size="small" className="mt-1 self-start" onClick={() => void act(async () => setSettings(await api.saveSettings({ [name]: "" })), "Removed")}>
          Remove saved key
        </LinkButton>
      )}
    </div>
  );
}

function ProfileSettings() {
  const { settings, setSettings, status, act } = useStore();
  const [filling, setFilling] = useState(false);
  const { form, setForm, bind, errors, save, dirty } = useSettingsForm(
    (s) => ({
      ...s.candidate_profile,
      gemini_model: s.gemini_model,
      gemini_api_key: "",
      resume_match_local_only: s.resume_match_local_only ? "true" : "false",
      ai_fallback_provider: s.ai_fallback_provider || "none",
      ai_fallback_model: s.ai_fallback_model || "",
      ai_fallback_base_url: s.ai_fallback_base_url || "",
      ai_fallback_api_key: "",
      cross_portal_dedupe_days: String(s.cross_portal_dedupe_days ?? 30),
    }),
    ({
      gemini_model,
      gemini_api_key,
      resume_match_local_only,
      ai_fallback_provider,
      ai_fallback_model,
      ai_fallback_base_url,
      ai_fallback_api_key,
      cross_portal_dedupe_days,
      ...candidate_profile
    }) => ({
      candidate_profile,
      gemini_model,
      resume_match_local_only: resume_match_local_only === "true",
      ai_fallback_provider,
      ai_fallback_model,
      ai_fallback_base_url,
      cross_portal_dedupe_days,
      ...(gemini_api_key && { gemini_api_key }),
      ...(ai_fallback_api_key && { ai_fallback_api_key }),
    }),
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
  const providers = settings.ai_fallback_providers ?? [];
  const selectedProvider = providers.find((item) => item.id === form.ai_fallback_provider);
  const onProviderChange = (nextId: string) => {
    const preset = providers.find((item) => item.id === nextId);
    setForm({
      ...form,
      ai_fallback_provider: nextId,
      ai_fallback_model: preset?.default_model ?? "",
      ai_fallback_base_url: preset?.base_url ?? "",
    });
  };
  return (
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      <Card title="Gemini AI" note="Answers screening questions and scores how well a job matches">
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-[1.6fr_1fr]">
            <SecretField name="gemini_api_key" label="API key" hint="Create a key in Google AI Studio and paste it here." bind={bind("gemini_api_key")} />
            <Field label="Model">{(p) => <Choice {...p} value={bind("gemini_model").value} onChange={(value) => bind("gemini_model").onChange({ target: { value } })} options={models.map((m) => ({ value: m, label: m }))} />}</Field>
          </div>
          <div className="border-t border-line pt-4">
            <Switch
              label="Score job matches locally (save API calls)"
              hint="Uses resume keywords with zero AI calls, reserving Gemini for screening questions and interview prep."
              checked={form.resume_match_local_only === "true"}
              onChange={(on) => setForm({ ...form, resume_match_local_only: on ? "true" : "false" })}
            />
          </div>
          <div className="space-y-3 border-t border-line pt-4">
            <div>
              <p className="font-medium">Backup AI provider (optional)</p>
              <p className="text-sm text-soft">Automatically used if Gemini hits its daily limit, or when no Gemini key is set.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Provider" error={errors.ai_fallback_provider}>
                {(p) => (
                  <Choice
                    {...p}
                    value={form.ai_fallback_provider || "none"}
                    onChange={onProviderChange}
                    options={providers.map((item) => ({ value: item.id, label: item.label }))}
                  />
                )}
              </Field>
              {form.ai_fallback_provider && form.ai_fallback_provider !== "none" && (
                <Field label="Backup model" hint={selectedProvider?.default_model ? `Default: ${selectedProvider.default_model}` : undefined}>
                  {(p) => <TextInput {...p} {...bind("ai_fallback_model")} placeholder={selectedProvider?.default_model || "Model name"} />}
                </Field>
              )}
              {form.ai_fallback_provider && form.ai_fallback_provider !== "none" && selectedProvider?.needs_key !== false && (
                <SecretField
                  name="ai_fallback_api_key"
                  label="Backup API key"
                  hint={`Key for ${selectedProvider?.label ?? "your backup provider"}.`}
                  bind={bind("ai_fallback_api_key")}
                />
              )}
              {(form.ai_fallback_provider === "custom" || form.ai_fallback_provider === "ollama") && (
                <Field label="API base URL" hint="OpenAI-compatible /v1 endpoint">
                  {(p) => <TextInput {...p} {...bind("ai_fallback_base_url")} placeholder={selectedProvider?.base_url || "https://.../v1"} />}
                </Field>
              )}
            </div>
          </div>
        </div>
      </Card>
      <Card title="Resume" note="PDF, Word or text file">
        <div className="flex flex-wrap items-center gap-2.5">
          <p className="min-w-0 flex-1 truncate" title={settings.resume_path}>{status.setup.resume ?? <span className="text-soft">No file chosen</span>}</p>
          <Button variant="secondary" type="button" onClick={() => void chooseResume()}>Choose file</Button>
          <Button variant="secondary" leadingIcon={Sparkles} type="button" disabled={filling} onClick={() => void autofill()}>{filling ? "Reading your resume" : "Fill in from resume"}
          </Button>
        </div>
      </Card>
      <Card title="Your details" note="Used to answer recruiters' questions. Jobs asking for something left blank here may be skipped.">
        <div className="grid gap-4 sm:grid-cols-2">
          {PROFILE.map(([key, label, example]) => (
            <Field key={key} label={label}>{(p) => <TextInput {...p} {...bind(key)} placeholder={example && `For example, ${example}`} />}</Field>
          ))}
          <Field label="Skip duplicates across portals (days)" hint="0 turns off cross-portal duplicate skipping" error={errors.cross_portal_dedupe_days}>
            {(p) => <TextInput {...p} inputMode="numeric" {...bind("cross_portal_dedupe_days")} />}
          </Field>
          <Field label="Key skills" hint="Separate with commas" className="sm:col-span-2">{(p) => <TextArea {...p} {...bind("skills")} rows={2} />}</Field>
          <Field label="Anything else the AI should know" className="sm:col-span-2">{(p) => <TextArea {...p} {...bind("additional_notes")} rows={2} />}</Field>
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
  const run = async (kind: "connecting" | "sending", action: () => Promise<unknown>) => {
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
          <Button variant="primary" type="button" leadingIcon={GoogleMark} disabled={!gmail.available || !!busy} onClick={() => void connect()}>
            {busy === "connecting" ? "Waiting for Google" : "Connect Gmail"}
          </Button>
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
        action={<Button variant="secondary" type="button" leadingIcon={Send} disabled={!!busy} onClick={() => void test()}>{busy === "sending" ? "Sending" : "Send today's summary now"}</Button>}
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-lg border border-line p-3.5">
          <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-brand-tint text-lg font-semibold text-brand-deep">{(gmail.name || gmail.address)[0].toUpperCase()}</span>
          <div className="min-w-0 flex-1">
            <p className="flex flex-wrap items-center gap-2 font-medium">
              {gmail.name || gmail.address}
              <Tag tone="bg-brand-tint text-brand-deep">Connected</Tag>
            </p>
            <p className="truncate text-sm text-soft">{gmail.address}</p>
          </div>
          <LinkButton size="small" onClick={() => void disconnect()}>Disconnect</LinkButton>
        </div>
        <div className="mt-4 space-y-4">
          <Switch label="Email me after each run" hint="A summary of everything applied to today, with links to each job" checked={settings.email_summary_enabled} onChange={(on) => void toggle(on)} />
          <Field label="Send to" hint={`Leave empty to send to ${gmail.address}`} error={errors.notify_email_to} className="max-w-md">
            {(p) => <TextInput {...p} {...bind("notify_email_to")} type="email" placeholder="Same as the account above" />}
          </Field>
        </div>
      </Card>
      <SaveBar dirty={dirty} />
    </form>
  );
}

/** Google's "G", in the button's own colour. */
function GoogleMark({ className }: { className?: string }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={className} fill="currentColor">
      <path d="M21.35 11.1H12v2.98h5.35c-.23 1.4-1.66 4.1-5.35 4.1-3.22 0-5.85-2.67-5.85-5.96S8.78 6.26 12 6.26c1.83 0 3.06.78 3.76 1.45l2.56-2.47C16.7 3.72 14.56 2.8 12 2.8 6.92 2.8 2.8 6.92 2.8 12s4.12 9.2 9.2 9.2c5.31 0 8.83-3.73 8.83-8.99 0-.6-.07-1.06-.15-1.51Z" />
    </svg>
  );
}

function SaveBar({ dirty }: { dirty: boolean }) {
  return (
    <div className="flex items-center justify-end gap-4">
      {dirty && <span className="text-soft">You have unsaved changes</span>}
      <Button variant="primary" type="submit" disabled={!dirty}>Save settings</Button>
    </div>
  );
}
