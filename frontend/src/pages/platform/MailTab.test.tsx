import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MailTab } from "./MailTab";

const api = vi.fn();
vi.mock("../../api", async (orig) => ({ ...(await orig<typeof import("../../api")>()), api: (...a: unknown[]) => api(...a) }));

const CFG = {
  enabled: true,
  host: "smtp.exemple.org",
  port: 587,
  tls: "starttls",
  username: "robot",
  has_secret: true,
  from_address: "noreply@exemple.org",
  from_name: "",
  subject_template: "Approbation demandée : {titre}",
  body_template: "Bonjour {demandeur}",
  tokens: ["titre", "demandeur", "message"],
  configured: true,
  queue: { pending: 1, sent: 4, failed: 0 },
  last_test: { status: "sent", error: "", at: "2026-11-30T10:00:00Z" },
  last_failure: null,
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MailTab />
    </QueryClientProvider>,
  );
}
const puts = () => api.mock.calls.filter((c) => c[1]?.method === "PUT");

describe("Notifications e-mail (plate-forme)", () => {
  beforeEach(() => {
    api.mockReset();
    api.mockImplementation(async () => CFG);
  });

  it("résume le serveur sans jamais montrer le mot de passe", async () => {
    show();
    expect(await screen.findByText(/smtp\.exemple\.org:587/)).toBeInTheDocument();
    expect(screen.getByText("robot")).toBeInTheDocument();
    expect(screen.getByText(/enregistré\)/)).toBeInTheDocument();
    expect(screen.getByText("Activées")).toBeInTheDocument();
    expect(screen.getByText(/Dernier essai/)).toHaveTextContent("envoyé");
  });

  it("règle le serveur dans une fenêtre : le mot de passe n'est envoyé que s'il est saisi", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("button", { name: "Modifier" }));
    let dialog = await screen.findByRole("dialog", { name: /Serveur d'envoi/ });
    expect(within(dialog).getByLabelText("Mot de passe")).toHaveValue("");
    await user.type(within(dialog).getByLabelText("Nom affiché (facultatif)"), "Fluxonata");
    await user.click(within(dialog).getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0]?.[1].json.secret).toBeUndefined();
    expect(puts()[0]?.[1].json.from_name).toBe("Fluxonata");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); // la fenêtre se ferme à l'enregistrement

    await user.click(screen.getByRole("button", { name: "Modifier" }));
    dialog = await screen.findByRole("dialog", { name: /Serveur d'envoi/ });
    await user.type(within(dialog).getByLabelText("Mot de passe"), "nouveau-mdp");
    await user.click(within(dialog).getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(puts()).toHaveLength(2));
    expect(puts()[1]?.[1].json.secret).toBe("nouveau-mdp");
  });

  it("annule sans rien enregistrer", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("button", { name: "Modifier" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(puts()).toHaveLength(0);
  });

  it("lance l'essai d'envoi depuis une fenêtre, vers l'adresse saisie", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("button", { name: "Envoyer un e-mail d'essai" }));
    const dialog = await screen.findByRole("dialog", { name: "Essai d'envoi" });
    const send = within(dialog).getByRole("button", { name: "Envoyer l'essai" });
    expect(send).toBeDisabled();
    await user.type(within(dialog).getByLabelText("Adresse de destination"), "moi@exemple.org");
    await user.click(send);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/platform/mail/test/", expect.objectContaining({ json: { to: "moi@exemple.org" } })));
    expect(await within(dialog).findByRole("status")).toHaveTextContent("envoyé");
  });

  it("n'offre pas l'essai tant que le serveur n'est pas configuré", async () => {
    api.mockImplementation(async () => ({ ...CFG, configured: false, enabled: false, host: "", has_secret: false, last_test: null }));
    show();
    expect(await screen.findByText(/Aucun serveur configuré/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Envoyer un e-mail d'essai" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Configurer" })).toBeEnabled();
  });

  it("active ou désactive les notifications d'un clic", async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole("checkbox", { name: "Prévenir les approbateurs par e-mail" }));
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(puts()[0]?.[1].json).toEqual({ enabled: false });
  });

  it("édite le message avec sa barre et ses variables, et n'enregistre que le message", async () => {
    const user = userEvent.setup();
    show();
    const area = (await screen.findByLabelText("Corps du message (Markdown)")) as HTMLTextAreaElement;
    const save = screen.getByRole("button", { name: "Enregistrer le message" });
    expect(save).toBeDisabled();
    await user.click(area);
    area.setSelectionRange(0, 7);
    await user.click(screen.getByRole("button", { name: "Gras (Ctrl+B)" }));
    expect(area.value.startsWith("**Bonjour**")).toBe(true);
    await user.click(screen.getByRole("button", { name: "{titre}" }));
    expect(area.value).toContain("{titre}");
    await waitFor(() => expect(api).toHaveBeenCalledWith("/platform/mail/preview/", expect.objectContaining({ method: "POST" })));
    expect(screen.getByTitle("Corps du message")).toHaveAttribute("sandbox", "");
    expect(screen.getByText("Modifications non enregistrées")).toBeInTheDocument();
    await user.click(save);
    await waitFor(() => expect(puts()).toHaveLength(1));
    expect(Object.keys(puts()[0]?.[1].json).sort()).toEqual(["body_template", "subject_template"]);
  });
});
