/** Une fréquence choisie en clair (« tous les jours à 08:00 ») ⇄ l'expression cron que le serveur attend, et sa phrase en français. */

export type Freq = "minutes" | "hourly" | "daily" | "weekly" | "monthly" | "custom";

export interface Spec {
  freq: Freq;
  /** « toutes les N minutes » */
  every: number;
  /** minute de l'heure pour « toutes les heures » */
  minute: number;
  /** « HH:MM » pour les fréquences à heure fixe */
  time: string;
  /** jours de la semaine au format cron : 0 = dimanche, 1 = lundi … 6 = samedi */
  days: number[];
  /** jour du mois (1 à 31) */
  monthDay: number;
  /** expression cron libre (fréquence « avancée ») */
  custom: string;
}

export const DEFAULT_SPEC: Spec = { freq: "daily", every: 15, minute: 0, time: "08:00", days: [1, 2, 3, 4, 5], monthDay: 1, custom: "0 8 * * *" };

export const EVERY_MINUTES = [5, 10, 15, 20, 30];
/** Lundi d'abord, comme dans un agenda français. */
export const WEEK: { cron: number; short: string; long: string }[] = [
  { cron: 1, short: "Lun", long: "lundi" },
  { cron: 2, short: "Mar", long: "mardi" },
  { cron: 3, short: "Mer", long: "mercredi" },
  { cron: 4, short: "Jeu", long: "jeudi" },
  { cron: 5, short: "Ven", long: "vendredi" },
  { cron: 6, short: "Sam", long: "samedi" },
  { cron: 0, short: "Dim", long: "dimanche" },
];

const pad = (n: number) => String(n).padStart(2, "0");
const parseTime = (t: string): [number, number] => {
  const m = /^(\d{1,2}):(\d{2})$/.exec(t.trim());
  const h = m ? Number(m[1]) : 8;
  const mi = m ? Number(m[2]) : 0;
  return [Math.min(23, Math.max(0, h)), Math.min(59, Math.max(0, mi))];
};
const sortedDays = (days: number[]) => [...new Set(days)].sort((a, b) => (a || 7) - (b || 7));

/** Les jours en cron : « 1-5 » quand ils se suivent du lundi au vendredi, sinon la liste. */
function daysField(days: number[]): string {
  const d = sortedDays(days);
  if (d.length === 7) return "*";
  return d.join(",");
}

export function toCron(s: Spec): string {
  const [h, m] = parseTime(s.time);
  switch (s.freq) {
    case "minutes":
      return `*/${Math.min(59, Math.max(1, s.every))} * * * *`;
    case "hourly":
      return `${Math.min(59, Math.max(0, s.minute))} * * * *`;
    case "daily":
      return `${m} ${h} * * *`;
    case "weekly":
      return `${m} ${h} * * ${daysField(s.days)}`;
    case "monthly":
      return `${m} ${h} ${Math.min(31, Math.max(1, s.monthDay))} * *`;
    default:
      return s.custom.trim();
  }
}

const isInt = (v: string) => /^\d+$/.test(v);

/** Relit une expression cron simple comme une fréquence en clair ; ce qui sort de ces formes reste « avancé ». */
export function fromCron(cron: string): Spec {
  const base: Spec = { ...DEFAULT_SPEC, custom: cron.trim() };
  const f = cron.trim().split(/\s+/);
  if (f.length !== 5) return { ...base, freq: "custom" };
  const [mi = "", h = "", dom = "", mon = "", dow = ""] = f;
  const step = /^\*\/(\d+)$/.exec(mi);
  if (step && h === "*" && dom === "*" && mon === "*" && dow === "*") return { ...base, freq: "minutes", every: Number(step[1] ?? 15) };
  if (isInt(mi) && h === "*" && dom === "*" && mon === "*" && dow === "*") return { ...base, freq: "hourly", minute: Number(mi) };
  if (!isInt(mi) || !isInt(h) || mon !== "*") return { ...base, freq: "custom" };
  const time = `${pad(Number(h))}:${pad(Number(mi))}`;
  if (dom === "*" && dow === "*") return { ...base, freq: "daily", time };
  if (isInt(dom) && dow === "*") return { ...base, freq: "monthly", time, monthDay: Number(dom) };
  if (dom === "*") {
    const range = /^(\d)-(\d)$/.exec(dow);
    if (range) {
      const days: number[] = [];
      for (let d = Number(range[1] ?? 0); d <= Number(range[2] ?? 0); d++) days.push(d % 7);
      return { ...base, freq: "weekly", time, days };
    }
    if (/^\d(,\d)*$/.test(dow))
      return {
        ...base,
        freq: "weekly",
        time,
        days: dow
          .split(",")
          .map(Number)
          .map((d) => d % 7),
      };
  }
  return { ...base, freq: "custom" };
}

const listFr = (items: string[]) => (items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} et ${items[items.length - 1]}`);

/** La phrase affichée sous le formulaire : ce qui va réellement se passer. */
export function describeSchedule(s: Spec, timezone: string): string {
  const [h, m] = parseTime(s.time);
  const at = `${pad(h)}:${pad(m)}`;
  const tz = timezone ? ` (heure : ${timezone})` : "";
  switch (s.freq) {
    case "minutes":
      return `Lancé toutes les ${s.every} minutes${tz}.`;
    case "hourly":
      return `Lancé toutes les heures, à la minute ${pad(s.minute)}${tz}.`;
    case "daily":
      return `Lancé tous les jours à ${at}${tz}.`;
    case "weekly": {
      const d = sortedDays(s.days);
      if (d.length === 0) return "Choisissez au moins un jour de la semaine.";
      if (d.length === 7) return `Lancé tous les jours à ${at}${tz}.`;
      if (d.join(",") === "1,2,3,4,5") return `Lancé du lundi au vendredi à ${at}${tz}.`;
      return `Lancé le ${listFr(d.map((x) => WEEK.find((w) => w.cron === x)?.long ?? ""))} à ${at}${tz}.`;
    }
    case "monthly":
      return `Lancé le ${s.monthDay === 1 ? "1er" : s.monthDay} de chaque mois à ${at}${tz}${s.monthDay > 28 ? ". Les mois plus courts sont sautés." : ""}.`.replace(
        "..",
        ".",
      );
    default:
      return s.custom.trim() ? `Expression cron : ${s.custom.trim()}${tz}.` : "Saisissez une expression cron.";
  }
}

export const FREQUENCIES: [Freq, string][] = [
  ["daily", "Tous les jours"],
  ["weekly", "Certains jours de la semaine"],
  ["monthly", "Un jour du mois"],
  ["hourly", "Toutes les heures"],
  ["minutes", "Toutes les N minutes"],
  ["custom", "Expression cron (avancé)"],
];

/** Des fuseaux courants d'abord, puis la liste complète du navigateur quand elle existe. */
export function timezones(current: string): string[] {
  const common = ["Europe/Paris", "UTC", "Europe/London", "Europe/Brussels", "Europe/Berlin", "America/New_York", "America/Montreal", "Asia/Dubai"];
  let all: string[] = [];
  try {
    all = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  } catch {
    all = [];
  }
  return [...new Set([current, ...common, ...all].filter(Boolean))];
}
