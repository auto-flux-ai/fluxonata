// Captures du guide pour les fonctions récentes : approbation (groupes, tableaux, attente), réglages d'exploitation, notifications e-mail,
// assistant externe. Jeu de données fictif ; s'exécute avec scripts/screenshots.sh (SHOTS=1), après screenshots.spec.ts (l'ordre alphabétique des fichiers le garantit : ce scénario crée un workflow d'exemple qui ne doit pas apparaître dans les premières captures).
import { expect, test, type Page } from "@playwright/test";
import { goNav, login } from "./helpers";

test.skip(!process.env.SHOTS, "set SHOTS=1 (scripts/screenshots.sh) to regenerate documentation screenshots");
const OUT = "../docs/img";
const shot = async (page: Page, name: string, full = false) => {
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: full });
};

test.use({ viewport: { width: 1280, height: 800 } });
test.setTimeout(300_000);

const SLUG = "validation-deploiement";
const BODY = [
  "Le déploiement de la version **{{ inputs.version }}** est prêt pour la production.",
  "",
  "## Contrôles avant mise en service",
  "",
  "| Contrôle | Résultat | Responsable |",
  "|---|---|---|",
  "| Tests automatisés | ✔ réussis | Équipe qualité |",
  "| Sauvegarde de la base | ✔ réalisée | Exploitation |",
  "| Fenêtre de maintenance | ce soir, 22 h | Exploitation |",
  "",
  "> Vérifiez la fenêtre de maintenance avant d'approuver.",
].join("\n");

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

test("captures des nouveautés", async ({ browser }) => {
  const alice = await (await browser.newContext()).newPage();
  await login(alice, "alice");

  // Un workflow d'exemple : une demande d'approbation avec un tableau, adressée au groupe « approbateurs » (créé par la démonstration).
  const graph = {
    inputs: { type: "object", required: ["version"], properties: { version: { type: "string", title: "Version à déployer" } } },
    nodes: [
      {
        id: "valider",
        type: "approval",
        name: "Validation de la mise en production",
        title: "Mettre en production la version {{ inputs.version }}",
        subject: "Mise en production du portail clients",
        body: BODY,
        group: "approbateurs",
      },
    ],
    edges: [],
    outputs: {},
  };
  await api(alice, "POST", "/workspaces/demo/workflows/", { slug: SLUG, name: "Validation d'un déploiement" });
  const draft = await api(alice, "GET", `/workspaces/demo/workflows/${SLUG}/`);
  await api(alice, "PUT", `/workspaces/demo/workflows/${SLUG}/draft/`, { graph, revision: draft.json?.draft_revision ?? 1 });
  expect((await api(alice, "POST", `/workspaces/demo/workflows/${SLUG}/publish/`, {})).status).toBe(201);
  const started = await api(alice, "POST", `/workspaces/demo/workflows/${SLUG}/runs/`, { environment: "test", inputs: { version: "2.4.1" } });
  const runId = started.json?.id;

  // L'éditeur : l'étape d'approbation désigne son groupe
  await alice.goto(`/workflows/${SLUG}/schema`);
  await alice.evaluate(() => localStorage.setItem("orch.schema.view", "canvas"));
  await alice.reload();
  await alice.locator(".flow-node", { hasText: "Validation de la mise en production" }).first().click();
  await alice.getByRole("tab", { name: "Interaction" }).click();
  await expect(alice.getByLabel("Groupe d'approbation")).toBeVisible();
  await shot(alice, "32-editeur-approbation-groupe");

  // Le suivi de l'exécution : combien de temps l'approbation attend
  await alice.goto(`/runs/${runId}`);
  await alice.getByRole("tab", { name: /^Étapes/ }).click();
  await expect(alice.getByText(/En attente d'une décision depuis/)).toBeVisible({ timeout: 30_000 });
  await shot(alice, "33-execution-attente-approbation", true);

  // La fenêtre d'approbation d'un membre du groupe
  const claire = await (await browser.newContext()).newPage();
  await login(claire, "claire");
  await goNav(claire, "Approbations");
  await claire.getByRole("button", { name: /Examiner : Mettre en production/ }).click();
  await expect(claire.getByRole("dialog")).toBeVisible();
  await expect(claire.getByRole("table")).toBeVisible();
  await shot(claire, "34-approbation-fenetre");

  // Une personne qui n'est pas dans le groupe ne peut pas décider
  const bob = await (await browser.newContext()).newPage();
  await login(bob, "bob");
  await bob.goto("/approvals");

  // Administration de l'espace : groupes, puis réglages d'exploitation
  const admin = await (await browser.newContext()).newPage();
  await login(admin, "admin");
  await goNav(admin, "Administration");
  await admin.getByRole("tab", { name: "Groupes" }).click();
  await expect(admin.getByText("approbateurs").first()).toBeVisible();
  await shot(admin, "35-administration-groupes");
  await admin.getByRole("button", { name: "Nouveau groupe" }).click();
  await expect(admin.getByRole("dialog")).toBeVisible();
  await shot(admin, "36-groupe-nouveau");
  await admin.keyboard.press("Escape");

  await goNav(admin, "Exploitation");
  await admin.getByRole("tab", { name: "Réglages" }).click();
  await expect(admin.getByLabel("Niveaux maximum")).toBeVisible();
  await shot(admin, "37-exploitation-reglages");

  // Mon compte : jeton pour un assistant (MCP)
  await alice.goto("/account");
  await expect(alice.getByText(/Assistant IA \(MCP\)/).first()).toBeVisible();
  await shot(alice, "41-mon-compte-assistant", true);

  // Approbations (administrateur) : niveau d'autonomie de l'assistant externe
  await goNav(admin, "Approbations");
  await shot(admin, "42-approbations-assistant", true);
  await admin.getByLabel("Valider automatiquement les lancements demandés par un assistant").click(); // la case ne change qu'après confirmation
  await expect(admin.getByRole("dialog")).toBeVisible();
  await shot(admin, "43-autonomie-assistant");
  await admin.keyboard.press("Escape");

  // Plate-forme : notifications par e-mail (serveur fictif, notifications désactivées)
  await goNav(admin, "Plate-forme");
  await api(admin, "PUT", "/platform/mail/", {
    host: "smtp.exemple.org",
    port: 587,
    tls: "starttls",
    username: "fluxonata",
    secret: "mot-de-passe-fictif",
    from_address: "fluxonata@exemple.org",
    from_name: "Fluxonata",
    enabled: false,
  });
  await admin.getByRole("tab", { name: "Notifications e-mail" }).click();
  await expect(admin.getByText("smtp.exemple.org:587")).toBeVisible();
  await admin.setViewportSize({ width: 1280, height: 1000 });
  await shot(admin, "38-notifications-email", true);
  await admin.setViewportSize({ width: 1280, height: 800 });
  await admin.getByRole("button", { name: "Modifier" }).click();
  await expect(admin.getByRole("dialog", { name: /Serveur d'envoi/ })).toBeVisible();
  await shot(admin, "39-smtp-serveur");
  await admin.keyboard.press("Escape");
  await admin.getByRole("button", { name: "Envoyer un e-mail d'essai" }).click();
  await expect(admin.getByRole("dialog", { name: "Essai d'envoi" })).toBeVisible();
  await admin.getByLabel("Adresse de destination").fill("vous@exemple.org");
  await shot(admin, "40-smtp-essai");
  await admin.keyboard.press("Escape");

  // Ménage : la démonstration ne garde ni serveur fictif ni workflow d'exemple
  await api(admin, "PUT", "/platform/mail/", { host: "", username: "", from_address: "", from_name: "", enabled: false });
  await api(alice, "POST", `/workspaces/demo/workflows/${SLUG}/delete/`);
});
