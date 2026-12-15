const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" });
const fullDay = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const today = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const time = new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit" });

// A date without a time must be read as local, or it can shift by a day.
const parse = (iso: string) => new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);

export const shortDate = (iso: string) => day.format(parse(iso));
export const longDate = (iso: string) => fullDay.format(parse(iso));
export const todayLabel = () => today.format(new Date());
export const clock = (iso: string) => time.format(parse(iso));
export const isToday = (iso: string) => parse(iso).toDateString() === new Date().toDateString();
export const dayAndTime = (iso: string) => `${isToday(iso) ? "Today" : shortDate(iso)}, ${clock(iso)}`;
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function duration(from: string, to: string): string {
  const minutes = Math.round((parse(to).getTime() - parse(from).getTime()) / 60_000);
  return minutes < 1 ? "under a minute" : minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

export function greeting(): string {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}
