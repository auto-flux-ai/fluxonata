import type { Widget } from "./types";
import { newWidget } from "./types";

export interface Template {
  id: string;
  title: string;
  description: string;
  /** a ready widget, to be completed (a connection to choose, a title to adjust) */
  make: () => Widget;
  /** what the card of the gallery draws (invented figures, never read from anywhere) */
  sample: unknown;
}

const from = (kind: Widget["kind"], title: string, patch: Partial<Widget>): Widget => ({ ...newWidget(kind), title, ...patch });
const RUNS = {
  rows: [
    { workflow: "Sauvegarde", runs: 42, failed: 1 },
    { workflow: "Onboarding", runs: 31, failed: 4 },
    { workflow: "Rapport", runs: 18, failed: 0 },
  ],
};
const DAYS = {
  rows: [
    { day: "lun", succeeded: 8, failed: 1 },
    { day: "mar", succeeded: 11, failed: 0 },
    { day: "mer", succeeded: 6, failed: 3 },
    { day: "jeu", succeeded: 12, failed: 1 },
  ],
};
const SERVERS = {
  rows: [
    { nom: "web-01", etat: "OK" },
    { nom: "web-02", etat: "OK" },
    { nom: "db-01", etat: "WARN" },
    { nom: "db-02", etat: "OK" },
    { nom: "cache-01", etat: "BAD" },
    { nom: "queue-01", etat: "OK" },
  ],
};
const STATUSES = {
  rows: [
    { nom: "Commande 1042", detail: "Smartphone", statut: "Confirmée" },
    { nom: "Commande 1043", detail: "Souris", statut: "En attente" },
    { nom: "Commande 1044", detail: "Écran", statut: "Annulée" },
  ],
};

export const TEMPLATES: Template[] = [
  {
    id: "kpi-trend",
    title: "Indicateur avec évolution",
    description: "Un chiffre, sa variation depuis la dernière lecture et sa courbe.",
    make: () =>
      from("kpi", "Exécutions en échec", {
        display: {
          label: "sur 7 jours",
          decimals: 0,
          trend: true,
          sparkline: true,
          good: "down",
          thresholds: [
            { when: "gte", value: 5, tone: "bad" },
            { when: "gte", value: 1, tone: "warn" },
          ],
        },
      }),
    sample: { value: 4, tone: "warn", history: [1, 2, 2, 3, 4] },
  },
  {
    id: "ring",
    title: "Anneau d'avancement",
    description: "Un pourcentage dans un anneau, coloré selon des seuils.",
    make: () =>
      from("gauge", "Taux de réussite", {
        display: {
          style: "ring",
          max: 100,
          unit: "%",
          decimals: 0,
          thresholds: [
            { when: "lt", value: 90, tone: "bad" },
            { when: "lt", value: 98, tone: "warn" },
            { when: "gte", value: 98, tone: "ok" },
          ],
        },
      }),
    sample: { value: 94, tone: "warn" },
  },
  {
    id: "bar",
    title: "Barre de progression",
    description: "Une valeur face à son objectif.",
    make: () =>
      from("gauge", "Objectif du mois", { display: { style: "bar", max: 200, decimals: 0, label: "exécutions réussies" }, layout: { x: 0, y: 0, w: 4, h: 3 } }),
    sample: { value: 134, tone: null },
  },
  {
    id: "top",
    title: "Top 5 (liste)",
    description: "Les premières lignes d'une liste, avec une valeur.",
    make: () => from("list", "Workflows les plus lancés", { display: { title: "workflow", value: "runs", max_rows: 5 } }),
    sample: RUNS,
  },
  {
    id: "mosaic",
    title: "Mosaïque d'état",
    description: "Une case par serveur ou service, verte, orange ou rouge : l'état de tout un parc d'un coup d'œil (API ou base à choisir).",
    make: () =>
      from("status", "État des serveurs", {
        source: { type: "http", connection: "", path: "/" },
        display: { label: "nom", status: "etat", detail: "detail", max_rows: 40 },
        layout: { x: 0, y: 0, w: 6, h: 4 },
      }),
    sample: SERVERS,
  },
  {
    id: "statuses",
    title: "Liste de statuts",
    description: "Des lignes avec une pastille de statut colorée (API ou base à choisir).",
    make: () =>
      from("list", "Commandes", {
        source: { type: "http", connection: "", path: "/" },
        display: {
          title: "nom",
          subtitle: "detail",
          badge: "statut",
          badge_tones: { Confirmée: "ok", "En attente": "warn", Annulée: "bad" },
          max_rows: 6,
        },
        layout: { x: 0, y: 0, w: 5, h: 5 },
      }),
    sample: STATUSES,
  },
  {
    id: "per-day",
    title: "Graphique par jour",
    description: "Réussites et échecs de chaque jour, en barres empilées.",
    make: () => from("chart", "Exécutions par jour", { display: { kind: "bar", x: "day", y: ["succeeded", "failed"], stacked: true } }),
    sample: DAYS,
  },
  {
    id: "pie",
    title: "Répartition par workflow",
    description: "Un anneau qui répartit les exécutions entre workflows.",
    make: () =>
      from("chart", "Répartition par workflow", {
        source: { type: "metric", name: "runs_by_workflow", days: 7 },
        display: { kind: "pie", x: "workflow", y: ["runs"], donut: true },
        layout: { x: 0, y: 0, w: 4, h: 4 },
      }),
    sample: RUNS,
  },
  {
    id: "table",
    title: "Tableau",
    description: "Des lignes et des colonnes, comme la source les donne.",
    make: () => from("table", "Exécutions par workflow", { display: { columns: ["workflow", "runs", "failed"], max_rows: 10 } }),
    sample: { columns: ["workflow", "runs", "failed"], rows: RUNS.rows },
  },
  {
    id: "note",
    title: "Note / consigne",
    description: "Un texte écrit par vous : astreinte, consigne, lien utile.",
    make: () => from("text", "Consigne", { display: { text: "Astreinte de la semaine : voir le planning.", tone: "warn" } }),
    sample: {},
  },
  {
    id: "clock",
    title: "Horloge",
    description: "L'heure ou la date dans un fuseau horaire.",
    make: () => from("clock", "Heure à Paris", { display: { timezone: "Europe/Paris", format: "time", label: "Europe/Paris" } }),
    sample: {},
  },
  {
    id: "blank",
    title: "Indicateur simple",
    description: "Partir de zéro : un chiffre, à régler vous-même.",
    make: () => newWidget("kpi"),
    sample: { value: 12, tone: null },
  },
];
