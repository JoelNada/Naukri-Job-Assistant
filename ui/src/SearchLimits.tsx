import { SlidersHorizontal } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, type Settings } from "./api";
import { ClassicCard as Card, Field, Switch } from "./components";
import { useStore } from "./store";

const toForm = (s: Settings) => ({
  enabled_portals: s.enabled_portals?.length ? s.enabled_portals : ["naukri"],
  search_queries: s.search_queries.join("\n"),
  target_locations: s.target_locations.join(", "),
  daily_cap: String(s.daily_cap),
  experience_years: String(s.experience_years),
  freshness_value: String(s.freshness_value),
  freshness_unit: s.freshness_unit,
  max_pages_per_query: String(s.max_pages_per_query),
  resume_match_filter_enabled: s.resume_match_filter_enabled,
  resume_match_threshold: String(s.resume_match_threshold),
});

export function SearchLimits() {
  const { settings, setSettings, act, saveSearch } = useStore();
  const saved = useMemo(() => toForm(settings), [settings]);
  const savedKey = JSON.stringify(saved);
  const [form, setForm] = useState(saved);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const dirty = JSON.stringify(form) !== savedKey;

  // Follow changes made elsewhere (such as filling in from a resume), not every unrelated setting.
  useEffect(() => setForm(JSON.parse(savedKey)), [savedKey]);

  const save = useCallback(
    () =>
      act(async () => {
        try {
          const changes = { ...form, search_queries: form.search_queries.split("\n"), target_locations: form.target_locations.split(",") };
          setSettings(await api.saveSettings(changes));
          setErrors({});
        } catch (error) {
          if (error instanceof ApiError) setErrors(error.fields);
          throw error;
        }
      }, "Search and limits saved"),
    [act, form, setSettings],
  );
  useEffect(() => {
    saveSearch.current = dirty ? save : null;
    return () => void (saveSearch.current = null);
  }, [dirty, save, saveSearch]);

  const text = (key: keyof typeof form) => ({
    value: form[key] as string,
    onChange: (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value }),
  });
  const number = { inputMode: "numeric", className: "field" } as const;
  const catalog = settings.portal_catalog ?? [];
  const togglePortal = (id: string) => {
    const active = form.enabled_portals.includes(id);
    if (active && form.enabled_portals.length <= 1) return;
    setForm({
      ...form,
      enabled_portals: active ? form.enabled_portals.filter((p) => p !== id) : [...form.enabled_portals, id],
    });
  };

  return (
    <Card icon={SlidersHorizontal} title="Search & limits" note="Which jobs the automation looks for, and how many it applies to" tour="search">
      <form className="grid gap-x-5 gap-y-4 lg:grid-cols-[1fr_1.6fr]" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        {catalog.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-line pb-3 lg:col-span-2">
            <span className="mr-1 font-medium">Job portals</span>
            {catalog.map((portal) => {
              const checked = form.enabled_portals.includes(portal.id);
              return (
                <button
                  key={portal.id}
                  type="button"
                  aria-pressed={checked}
                  disabled={!portal.implemented}
                  title={portal.implemented ? `${portal.name} (${portal.discoveryMode})` : `${portal.name} support coming next`}
                  onClick={() => togglePortal(portal.id)}
                  className={`inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-sm font-medium transition-colors ${
                    !portal.implemented
                      ? "border-line bg-paper text-soft opacity-65"
                      : checked
                        ? "border-brand bg-brand-tint text-brand-deep"
                        : "border-line bg-surface text-soft hover:border-soft hover:text-ink"
                  }`}
                >
                  <span>{portal.name}</span>
                  {!portal.implemented && <span className="text-xs text-soft">Soon</span>}
                </button>
              );
            })}
            {errors.enabled_portals && <p className="w-full text-sm text-brick">{errors.enabled_portals}</p>}
          </div>
        )}
        <Field label="Job keywords" hint="One per line, such as Python Developer">
          {(p) => <textarea {...p} rows={7} className="field resize-y" {...text("search_queries")} />}
        </Field>
        <div className="grid content-start gap-x-5 gap-y-4 sm:grid-cols-2">
          <Field label="Cities" hint="Separate with commas. Leave empty to search everywhere." className="sm:col-span-2">
            {(p) => <input {...p} className="field" {...text("target_locations")} />}
          </Field>
          <Field label="Posted within the last" error={errors.freshness_value}>
            {(p) => (
              <div className="flex gap-2">
                <input {...p} {...number} {...text("freshness_value")} />
                <select aria-label="Unit for job freshness" className="field w-28" {...text("freshness_unit")}>
                  <option value="hours">hours</option>
                  <option value="days">days</option>
                </select>
              </div>
            )}
          </Field>
          <Field label="Experience in years" error={errors.experience_years}>{(p) => <input {...p} {...number} {...text("experience_years")} />}</Field>
          <Field label="Applications per day" error={errors.daily_cap}>{(p) => <input {...p} {...number} {...text("daily_cap")} />}</Field>
          <Field label="Result pages per keyword" error={errors.max_pages_per_query}>{(p) => <input {...p} {...number} {...text("max_pages_per_query")} />}</Field>
          <div className="sm:pt-1">
            <Switch label="Only apply to matching jobs" hint="Compares each job with your resume" checked={form.resume_match_filter_enabled} onChange={(on) => setForm({ ...form, resume_match_filter_enabled: on })} />
          </div>
          <Field label="Minimum match, in percent" error={errors.resume_match_threshold}>
            {(p) => <input {...p} {...number} disabled={!form.resume_match_filter_enabled} className="field disabled:bg-paper disabled:text-soft" {...text("resume_match_threshold")} />}
          </Field>
        </div>
        <div className="flex items-center justify-end gap-4 lg:col-span-2">
          {dirty && <span className="text-soft">You have unsaved changes</span>}
          <button className="btn btn-primary" disabled={!dirty}>Save search and limits</button>
        </div>
      </form>
    </Card>
  );
}
