import { useEffect, useState } from "react";
import { TONE_ICON } from "./format";
import type { ClockDisplay, TextDisplay, Widget } from "./types";
import { TONE_LABELS } from "./types";

/** A note written by the designer: plain text (React escapes it), line breaks kept. */
export function TextWidget({ widget }: { widget: Widget }) {
  const d = widget.display as TextDisplay;
  return (
    <div className={`dw-text${d.tone ? ` tone-${d.tone}` : ""}`}>
      {d.tone && (
        <p className="dw-tone">
          <span aria-hidden="true">{TONE_ICON[d.tone]}</span> {TONE_LABELS[d.tone]}
        </p>
      )}
      <p className="dw-text-body">{d.text || "—"}</p>
    </div>
  );
}

function formatter(d: ClockDisplay): Intl.DateTimeFormat {
  const format = d.format ?? "datetime";
  const opts: Intl.DateTimeFormatOptions =
    format === "time"
      ? { hour: "2-digit", minute: "2-digit", second: "2-digit" }
      : format === "date"
        ? { weekday: "long", day: "numeric", month: "long", year: "numeric" }
        : { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  try {
    return new Intl.DateTimeFormat("fr-FR", { ...opts, timeZone: d.timezone || "Europe/Paris" });
  } catch {
    return new Intl.DateTimeFormat("fr-FR", { ...opts, timeZone: "UTC" });
  }
}

/** The time in a time zone, drawn by the browser: every second for hh:mm:ss, every minute otherwise. Not a live region (it would read out every tick). */
export function ClockWidget({ widget }: { widget: Widget }) {
  const d = widget.display as ClockDisplay;
  const [now, setNow] = useState(() => new Date());
  const every = (d.format ?? "datetime") === "time" ? 1000 : 60_000;
  useEffect(() => {
    setNow(new Date());
    const t = window.setInterval(() => setNow(new Date()), every);
    return () => window.clearInterval(t);
  }, [every]);
  return (
    <div className="dw-clock">
      <time className="dw-clock-time" dateTime={now.toISOString()}>
        {formatter(d).format(now)}
      </time>
      <p className="dw-kpi-label">{d.label || d.timezone || "Europe/Paris"}</p>
    </div>
  );
}
