import { describe, expect, it } from "vitest";
import { DEFAULT_SPEC, describeSchedule, fromCron, type Spec, toCron } from "./scheduleSpec";

const spec = (p: Partial<Spec>): Spec => ({ ...DEFAULT_SPEC, ...p });

describe("fréquence en clair ⇄ cron", () => {
  it("écrit l'expression de chaque fréquence", () => {
    expect(toCron(spec({ freq: "daily", time: "08:00" }))).toBe("0 8 * * *");
    expect(toCron(spec({ freq: "daily", time: "17:45" }))).toBe("45 17 * * *");
    expect(toCron(spec({ freq: "hourly", minute: 30 }))).toBe("30 * * * *");
    expect(toCron(spec({ freq: "minutes", every: 15 }))).toBe("*/15 * * * *");
    expect(toCron(spec({ freq: "weekly", time: "09:00", days: [1, 3, 5] }))).toBe("0 9 * * 1,3,5");
    expect(toCron(spec({ freq: "monthly", time: "06:30", monthDay: 1 }))).toBe("30 6 1 * *");
    expect(toCron(spec({ freq: "custom", custom: " 5 4 * * sun " }))).toBe("5 4 * * sun");
  });

  it("met le dimanche en dernier et accepte les 7 jours", () => {
    expect(toCron(spec({ freq: "weekly", time: "09:00", days: [0, 6, 1] }))).toBe("0 9 * * 1,6,0");
    expect(toCron(spec({ freq: "weekly", time: "09:00", days: [1, 2, 3, 4, 5, 6, 0] }))).toBe("0 9 * * *");
  });

  it("borne les valeurs absurdes", () => {
    expect(toCron(spec({ freq: "minutes", every: 0 }))).toBe("*/1 * * * *");
    expect(toCron(spec({ freq: "hourly", minute: 99 }))).toBe("59 * * * *");
    expect(toCron(spec({ freq: "monthly", monthDay: 40 }))).toBe("0 8 31 * *");
  });

  it("relit les expressions simples et laisse le reste en avancé", () => {
    expect(fromCron("0 8 * * *")).toMatchObject({ freq: "daily", time: "08:00" });
    expect(fromCron("0 9 * * 1-5")).toMatchObject({ freq: "weekly", time: "09:00", days: [1, 2, 3, 4, 5] });
    expect(fromCron("*/15 * * * *")).toMatchObject({ freq: "minutes", every: 15 });
    expect(fromCron("0 * * * *")).toMatchObject({ freq: "hourly", minute: 0 });
    expect(fromCron("30 6 1 * *")).toMatchObject({ freq: "monthly", monthDay: 1, time: "06:30" });
    expect(fromCron("0 8 1 6 *").freq).toBe("custom");
    expect(fromCron("0 8 * *").freq).toBe("custom");
    expect(fromCron("0 8 * * mon").freq).toBe("custom");
  });

  it("aller-retour : ce qu'on relit s'écrit pareil", () => {
    for (const c of ["0 8 * * *", "0 9 * * 1,3,5", "*/10 * * * *", "15 * * * *", "30 6 1 * *"]) expect(toCron(fromCron(c))).toBe(c);
  });
});

describe("phrase en français", () => {
  it("dit ce qui va se passer", () => {
    expect(describeSchedule(spec({ freq: "daily" }), "Europe/Paris")).toBe("Lancé tous les jours à 08:00 (heure : Europe/Paris).");
    expect(describeSchedule(spec({ freq: "weekly", days: [1, 2, 3, 4, 5], time: "09:00" }), "UTC")).toBe("Lancé du lundi au vendredi à 09:00 (heure : UTC).");
    expect(describeSchedule(spec({ freq: "weekly", days: [1, 3, 5], time: "09:00" }), "UTC")).toBe(
      "Lancé le lundi, mercredi et vendredi à 09:00 (heure : UTC).",
    );
    expect(describeSchedule(spec({ freq: "monthly", monthDay: 1, time: "06:30" }), "UTC")).toBe("Lancé le 1er de chaque mois à 06:30 (heure : UTC).");
    expect(describeSchedule(spec({ freq: "minutes", every: 5 }), "")).toBe("Lancé toutes les 5 minutes.");
  });

  it("prévient pour les jours qui n'existent pas tous les mois et pour l'absence de jour", () => {
    expect(describeSchedule(spec({ freq: "monthly", monthDay: 31, time: "06:30" }), "UTC")).toContain("Les mois plus courts sont sautés.");
    expect(describeSchedule(spec({ freq: "weekly", days: [] }), "UTC")).toBe("Choisissez au moins un jour de la semaine.");
  });
});
