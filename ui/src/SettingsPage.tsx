import { Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api, ApiError, type Settings } from "./api";
import { LinkButton } from "@/components/base/buttons/link-button";
import { Tab, TabList, TabPanel, Tabs } from "@/components/base/tabs/tabs";
import { Card, Field, Switch } from "./components";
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
  const tabs = [["profile", "Profile & Gemini AI"], ["email", "Email notifications"]] as const;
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
  name: "gemini_api_key" | "ai_fallback_api_key" | "smtp_password";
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
          Remove saved {name === "smtp_password" ? "password" : "key"}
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
  const { act } = useStore();
  const [sending, setSending] = useState(false);
  const { bind, errors, save, dirty } = useSettingsForm(
    (s) => ({ smtp_host: s.smtp_host, smtp_port: String(s.smtp_port), smtp_user: s.smtp_user, notify_email_to: s.notify_email_to, smtp_password: "" }),
    ({ smtp_password, ...rest }) => ({ ...rest, ...(smtp_password && { smtp_password }) }),
  );
  const test = async () => {
    if (dirty && !(await save())) return;
    setSending(true);
    await act(api.testEmail, (text) => text);
    setSending(false);
  };
  return (
    <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      <Card
        title="Run summaries by email"
        note="Sent after every run. With Gmail, use an app password instead of your normal one."
        action={<Button variant="secondary" type="button" disabled={sending} onClick={() => void test()}>{sending ? "Sending" : "Send test email"}</Button>}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Send from">{(p) => <TextInput {...p} {...bind("smtp_user")} type="email" />}</Field>
          <Field label="Send to">{(p) => <TextInput {...p} {...bind("notify_email_to")} />}</Field>
          <div className="sm:col-span-2"><SecretField name="smtp_password" label="App password" bind={bind("smtp_password")} /></div>
          <Field label="Mail server">{(p) => <TextInput {...p} {...bind("smtp_host")} />}</Field>
          <Field label="Port" error={errors.smtp_port}>{(p) => <TextInput {...p} {...bind("smtp_port")} inputMode="numeric" />}</Field>
        </div>
      </Card>
      <SaveBar dirty={dirty} />
    </form>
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
