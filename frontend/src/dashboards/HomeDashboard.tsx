import { Link } from "react-router-dom";
import { useApp } from "../context";
import { useDashboardActions, useHomeDashboard } from "./api";
import { DashboardGrid } from "./DashboardGrid";
import { WidgetCard } from "./WidgetCard";

/** The dashboard chosen for the home page, read-only; nothing is shown when there is none and the person cannot create one. */
export function HomeDashboard() {
  const { can } = useApp();
  const home = useHomeDashboard();
  const actions = useDashboardActions();
  const d = home.data?.dashboard;
  if (home.isLoading || home.isError) return null;
  if (!d) {
    return can("publish") ? (
      <section aria-labelledby="home-dash" className="card" style={{ marginTop: 16 }}>
        <h2 id="home-dash">Tableau de bord</h2>
        <p className="hint">Affichez ici des chiffres et des graphiques lus depuis un workflow, une API ou une base de données.</p>
        <Link className="button" to="/dashboards">
          Créer un tableau de bord
        </Link>
      </section>
    ) : null;
  }
  return (
    <section aria-labelledby="home-dash" style={{ marginTop: 16 }}>
      <header className="adm-card-h">
        <h2 id="home-dash">{d.name}</h2>
        <span className="actions">
          {d.can_edit && (
            <Link className="button" to={`/dashboards/${d.slug}`}>
              Personnaliser
            </Link>
          )}
        </span>
      </header>
      {d.description && <p className="hint">{d.description}</p>}
      <DashboardGrid
        widgets={d.widgets}
        label={`Widgets de « ${d.name} »`}
        render={(w) => <WidgetCard widget={w} onRefresh={(key) => actions.refreshWidget(d.slug, key)} />}
      />
    </section>
  );
}
