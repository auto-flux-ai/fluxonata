import { type KeyboardEvent, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { api } from "../../api";
import { errorText } from "../../lib";
import { useFitHeight } from "../../workflow/useFitHeight";
import { applyFormat, type Edit, type FormatKind, FORMAT_TOOLS, insertText } from "../../workflow/markdownEdit";

interface Preview {
  subject: string;
  html: string;
  from: string;
}

/** L'éditeur du message des notifications : Markdown à gauche avec sa barre de mise en forme et ses variables, aperçu à droite tel que
 *  le destinataire le recevra (rendu par le serveur, le même moteur que les modèles de document, sur une demande d'exemple). */
export function MailBodyEditor({
  subject,
  onSubject,
  body,
  onBody,
  tokens,
}: {
  subject: string;
  onSubject: (v: string) => void;
  body: string;
  onBody: (v: string) => void;
  tokens: string[];
}) {
  const id = useId();
  const area = useRef<HTMLTextAreaElement>(null);
  const subjectInput = useRef<HTMLInputElement>(null);
  const pending = useRef<Edit | null>(null);
  const panes = useRef<HTMLDivElement>(null);
  const height = useFitHeight(panes, 300); // les deux volets prennent toute la hauteur qui reste dans la fenêtre
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    const t = setTimeout(() => {
      api<Preview>("/platform/mail/preview/", { method: "POST", json: { subject_template: subject || " ", body_template: body || " " } })
        .then((p) => {
          if (current) {
            setPreview(p);
            setError(null);
          }
        })
        .catch((e) => current && setError(errorText(e)));
    }, 350);
    return () => {
      current = false;
      clearTimeout(t);
    };
  }, [subject, body]);

  // la sélection est rétablie après le rendu qui suit une mise en forme
  useLayoutEffect(() => {
    const p = pending.current;
    const el = area.current;
    if (p && el) {
      el.focus();
      el.setSelectionRange(p.start, p.end);
      pending.current = null;
    }
  });

  const sel = (): [number, number] => [area.current?.selectionStart ?? body.length, area.current?.selectionEnd ?? body.length];
  const commit = (e: Edit) => {
    pending.current = e;
    onBody(e.value);
  };
  const format = (kind: FormatKind) => {
    const [s, e] = sel();
    commit(applyFormat(body, s, e, kind));
  };
  const variable = (t: string) => {
    if (document.activeElement === subjectInput.current) {
      const el = subjectInput.current;
      const s = el?.selectionStart ?? subject.length;
      const e = el?.selectionEnd ?? subject.length;
      onSubject(`${subject.slice(0, s)}{${t}}${subject.slice(e)}`);
    } else {
      const [s, e] = sel();
      commit(insertText(body, s, e, `{${t}}`));
    }
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    const tool = FORMAT_TOOLS.find((x) => x.key === e.key.toLowerCase());
    if (tool) {
      e.preventDefault();
      format(tool.kind);
    }
  };

  return (
    <div className="mail-editor">
      <div className="field">
        <label htmlFor={`${id}-subj`}>Objet</label>
        <input id={`${id}-subj`} ref={subjectInput} value={subject} maxLength={200} onChange={(e) => onSubject(e.target.value)} />
      </div>
      {/* biome-ignore lint/a11y/useSemanticElements: simple rangée de boutons, un fieldset changerait la mise en forme */}
      <div className="mail-vars" role="group" aria-label="Variables à insérer">
        <span className="hint">Insérer une variable :</span>
        {tokens.map((t) => (
          <button
            key={t}
            type="button"
            className="btn-s mail-var"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => variable(t)}
            title={t === "message" ? "Le texte de la demande, mis en forme" : `Insère {${t}}`}
          >{`{${t}}`}</button>
        ))}
      </div>
      <div className="mail-panes" ref={panes} style={height ? { height } : undefined}>
        <div className="mail-pane">
          <div className="md-toolbar" role="toolbar" aria-label="Mise en forme">
            {FORMAT_TOOLS.map((t) => (
              <button
                key={t.kind}
                type="button"
                className="btn-s"
                aria-label={t.label}
                title={t.label}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => format(t.kind)}
              >
                {t.short}
              </button>
            ))}
          </div>
          <label className="sr-only" htmlFor={`${id}-body`}>
            Corps du message (Markdown)
          </label>
          <textarea
            id={`${id}-body`}
            ref={area}
            className="mail-source"
            value={body}
            maxLength={20000}
            spellCheck
            onChange={(e) => onBody(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <p className="hint">
            Markdown : titres, <strong>gras</strong>, listes, tableaux, liens. Le texte de la demande (<code>{"{message}"}</code>) garde sa mise en forme ; le
            HTML brut n'est jamais interprété.
          </p>
        </div>
        <div className="mail-pane">
          {/* biome-ignore lint/a11y/useSemanticElements: région nommée autour de l'aperçu (en-têtes et message) */}
          <div className="mail-frame" role="region" aria-label="Aperçu du message">
            <dl className="mail-head">
              <div>
                <dt>De</dt>
                <dd>{preview?.from || "—"}</dd>
              </div>
              <div>
                <dt>À</dt>
                <dd>claire@exemple.org</dd>
              </div>
              <div>
                <dt>Objet</dt>
                <dd>
                  <strong>{preview?.subject ?? "…"}</strong>
                </dd>
              </div>
            </dl>
            <iframe title="Corps du message" className="mail-body-frame" sandbox="" srcDoc={preview?.html ?? ""} />
          </div>
          <p className="hint" role={error ? "alert" : undefined}>
            {error ? `Aperçu indisponible : ${error}` : "Aperçu avec une demande d'exemple."}
          </p>
        </div>
      </div>
    </div>
  );
}
