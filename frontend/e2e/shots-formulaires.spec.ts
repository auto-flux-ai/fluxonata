// Captures du guide pour les formulaires (bibliothèque, concepteur, contrôles) et pour les nouveautés de l'automne : déclencheurs de flux
// RSS / Atom et continus, coffres externes. Jeu de données fictif ; s'exécute avec scripts/screenshots.sh (SHOTS=1).
import { expect, test, type Page } from "@playwright/test";
import { goNav, login } from "./helpers";

test.skip(!process.env.SHOTS, "set SHOTS=1 (scripts/screenshots.sh) to regenerate documentation screenshots");
const OUT = "../docs/img";
const shot = async (page: Page, name: string, full = false) => {
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: full });
};

test.use({ viewport: { width: 1280, height: 800 } });
test.setTimeout(300_000);

async function api(page: Page, method: string, path: string, body?: unknown) {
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
      const text = await r.text();
      return { status: r.status, json: text ? JSON.parse(text) : null };
    },
    { method, path, body },
  );
}

test("captures des formulaires", async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page, "alice");

  // Deux formulaires créés depuis les modèles fournis
  const templates = await api(page, "GET", "/workspaces/demo/form-library/builtin-templates/");
  expect(templates.status).toBe(200);
  const made: string[] = [];
  for (const [i, t] of (templates.json.results as { name: string; description?: string; definition: unknown }[]).slice(0, 3).entries()) {
    const slug = `modele-${i + 1}`;
    const r = await api(page, "POST", "/workspaces/demo/form-library/", { slug, name: t.name, description: t.description ?? "", definition: t.definition });
    if (r.status === 201) made.push(slug);
  }
  expect(made.length).toBeGreaterThan(0);

  await page.goto("/library/forms");
  await expect(page.getByRole("heading", { name: /Formulaires/ }).first()).toBeVisible();
  await shot(page, "44-formulaires-bibliotheque");

  await page.goto(`/library/forms/${made[0]}`);
  await expect(page.getByRole("heading").first()).toBeVisible();
  await shot(page, "45-formulaire-concepteur");

  await page.goto("/library/controls");
  await expect(page.getByRole("heading", { name: /Contrôles/ }).first()).toBeVisible();
  await shot(page, "46-controles-personnalises");
});

test("captures des flux et des coffres", async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page, "alice");
  await goNav(page, "Déclencheurs");
  await page.getByRole("tab", { name: "Flux RSS / Atom" }).click();
  await expect(page.getByText("Nouveau flux RSS / Atom")).toBeVisible();
  await shot(page, "47-declencheur-flux-rss");
  await page.getByRole("button", { name: /Nouveau flux RSS \/ Atom/ }).click();
  await expect(page.getByLabel("Adresse du flux")).toBeVisible();
  await page.getByLabel("Nom", { exact: true }).fill("Incidents du fournisseur");
  await page.getByLabel("Adresse du flux").fill("https://status.exemple.fr/feed.atom");
  await page.getByRole("button", { name: "+ Ajouter une règle" }).click();
  await page.getByLabel("Valeur").first().fill("panne");
  await shot(page, "48-filtre-flux-editeur");
  await page.keyboard.press("Escape");

  const admin = await (await browser.newContext()).newPage();
  await login(admin, "admin");
  await goNav(admin, "Plate-forme");
  await admin.getByRole("tab", { name: "Coffre externe" }).click();
  await expect(admin.getByLabel("Coffre", { exact: true })).toBeVisible();
  await shot(admin, "49-coffres-externes", true);
});

test("captures du parcours guidé", async ({ browser }) => {
  const page = await (await browser.newContext()).newPage();
  await login(page, "alice");
  await page.goto("/catalog/aide-resolution-reseau");
  await expect(page.getByRole("button", { name: "Lancer l'automatisation" })).toBeVisible();
  await shot(page, "50-parcours-catalogue");
  await page.getByRole("button", { name: "Lancer l'automatisation" }).click();
  await expect(page.getByRole("heading", { name: "Décrivez votre problème" })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("Le réseau est lent").check();
  await page.getByLabel(/Nom ou adresse de la machine/).fill("srv-app-01");
  await page.getByLabel(/^Site/).selectOption("Lyon");
  await shot(page, "51-parcours-question");

  // « Traitement en cours » : l'intervalle entre deux questions dure une fraction de seconde ; on le fige pour la capture
  await page.route(/\/workflow-runs\/[^/]+\/ask\/$/, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    return route.fulfill({ json: { pending: null, can_back: false, history: [] } });
  });
  await page.route(/\/catalog-runs\/[^/]+\/$/, async (route) => {
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...(await response.json()), status: "running", current_step: "Mesurer la liaison" } });
  });
  await page.getByRole("button", { name: "Continuer" }).click();
  await expect(page.getByText("Traitement en cours…")).toBeVisible({ timeout: 15_000 });
  await shot(page, "52-parcours-traitement");
  await page.unroute(/\/workflow-runs\/[^/]+\/ask\/$/);
  await page.unroute(/\/catalog-runs\/[^/]+\/$/);

  await expect(page.getByRole("heading", { name: "Précisons la lenteur" })).toBeVisible({ timeout: 30_000 });
  await shot(page, "53-parcours-question-suivante");
  await page.getByLabel("Aux heures de pointe").check();
  await page.getByRole("button", { name: "Continuer" }).click();
  await expect(page.getByRole("heading", { name: "Terminé" })).toBeVisible({ timeout: 30_000 });
  await shot(page, "54-parcours-resultat");
});
