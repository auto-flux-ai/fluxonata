import { chromium, type FullConfig } from "@playwright/test";
import { login } from "./helpers";

type Environments = { results?: { kind: string; active: boolean }[] };

/** Un appel à l'API dans la session du navigateur (même jeton CSRF que l'interface). */
async function api(page: import("@playwright/test").Page, method: string, path: string, body?: unknown): Promise<{ status: number; json: Environments }> {
  return page.evaluate(
    async ({ method, path, body }) => {
      const csrf =
        document.cookie
          .split("; ")
          .find((c) => c.startsWith("csrftoken="))
          ?.split("=")[1] ?? "";
      const r = await fetch(`/api/v1${path}`, {
        method,
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      return { status: r.status, json: await r.json().catch(() => ({})) };
    },
    { method, path, body },
  );
}

/**
 * Les scénarios supposent les trois environnements ouverts (développement, recette, production : bandeau, sélecteur, promotion).
 * Le réglage « Plate-forme → Environnements » d'une pile de développement peut en fermer : on les ouvre le temps de la suite,
 * puis on remet le réglage d'origine (la fonction retournée s'exécute à la fin).
 */
export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0]?.use.baseURL;
  const browser = await chromium.launch();
  const page = await browser.newPage({ baseURL });
  await login(page, "admin");
  const before = await api(page, "GET", "/platform/environments/");
  const wanted = ["dev", "test", "prod"];
  const was = (before.json.results ?? []).filter((e) => e.active).map((e) => e.kind);
  if (was.length !== wanted.length) {
    const set = await api(page, "PUT", "/platform/environments/", { active: wanted });
    if (set.status !== 200) throw new Error(`Impossible d'ouvrir les trois environnements pour la suite E2E (HTTP ${set.status}).`);
  }
  await browser.close();
  return async () => {
    if (was.length === wanted.length || was.length === 0) return;
    const b = await chromium.launch();
    const p = await b.newPage({ baseURL });
    await login(p, "admin");
    await api(p, "PUT", "/platform/environments/", { active: was });
    await b.close();
  };
}
