import { WidgetBody } from "./WidgetCard";
import { TEMPLATES, type Template } from "./templates";
import type { Widget } from "./types";

/** The first step of a new widget: models with a small preview (made-up figures), to start from instead of from a blank page. */
export function WidgetGallery({ onPick }: { onPick: (w: Widget) => void }) {
  return (
    <section aria-label="Modèles de widget">
      <p className="hint">Choisissez un modèle : vous réglerez ensuite la source et l'affichage, rien n'est enregistré avant « Appliquer ».</p>
      <ul className="wg-grid">
        {TEMPLATES.map((t: Template) => {
          const widget = t.make();
          return (
            <li key={t.id}>
              <button type="button" className="wg-card" onClick={() => onPick(widget)}>
                <span className="wg-mini" aria-hidden="true">
                  <span className="wg-scale">
                    <WidgetBody widget={widget} data={t.sample} />
                  </span>
                </span>
                <span className="wg-title">{t.title}</span>
                <span className="wg-desc">{t.description}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
