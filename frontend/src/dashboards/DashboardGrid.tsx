import { type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { COLS, GAP, moveTo, type Rect, readingOrder, resizeTo, ROW, rowsOf } from "./grid";
import type { Widget } from "./types";
import "./dashboards.css";

type Drag = { i: number; mode: "move" | "size"; sx: number; sy: number; start: Rect[]; colW: number; rowH: number };

/**
 * A 12-column grid with free placement: each widget sits at (x, y) and spans w x h cells; one column on a phone, in reading order.
 * With `onLayout` (customising), a widget is moved by its « Déplacer » handle and resized by the corner handle, with the pointer or the keyboard
 * (arrows move, Shift + arrows resize). What a widget lands on is pushed down; nothing is compacted behind the user's back.
 */
export function DashboardGrid({
  widgets,
  label = "Widgets",
  render,
  onLayout,
}: {
  widgets: Widget[];
  label?: string;
  render: (w: Widget, index: number) => ReactNode;
  onLayout?: (layouts: Rect[]) => void;
}) {
  const ref = useRef<HTMLUListElement>(null);
  const drag = useRef<Drag | null>(null);
  const liveRef = useRef<Rect[] | null>(null);
  const [live, setLive] = useState<Rect[] | null>(null);
  const [dragging, setDragging] = useState<number | null>(null);
  const [said, setSaid] = useState("");
  const base: Rect[] = widgets.map((w) => w.layout);
  const layouts = live ?? base;
  const say = (i: number, l: Rect[]) => {
    const r = l[i] as Rect;
    setSaid(`« ${widgets[i]?.title} » : colonne ${r.x + 1}, rangée ${r.y + 1}, ${r.w} colonnes sur ${r.h} rangées.`);
  };

  // The drag follows the window, not the handle: moving a widget reorders the DOM (reading order), which drops the pointer capture
  // of the handle and its « pointerup » would never arrive: the widget would keep following the mouse after the release.
  const stop = useRef<() => void>(() => {});
  useEffect(() => () => stop.current(), []);

  const begin = (e: PointerEvent<HTMLElement>, i: number, mode: Drag["mode"]) => {
    if (!onLayout || !ref.current) return;
    e.preventDefault();
    stop.current();
    const move = (ev: globalThis.PointerEvent) => (ev.buttons === 0 ? end() : track(ev)); // no button held: the release was missed
    const up = () => end();
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    stop.current = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      stop.current = () => {};
    };
    const box = ref.current.getBoundingClientRect();
    drag.current = { i, mode, sx: e.clientX, sy: e.clientY, start: base, colW: (box.width + GAP) / COLS, rowH: ROW + GAP };
    setDragging(i);
  };
  const track = (e: { clientX: number; clientY: number }) => {
    const d = drag.current;
    if (!d) return;
    const dx = Math.round((e.clientX - d.sx) / d.colW);
    const dy = Math.round((e.clientY - d.sy) / d.rowH);
    const s = d.start[d.i] as Rect;
    const next = d.mode === "move" ? moveTo(d.start, d.i, s.x + dx, s.y + dy) : resizeTo(d.start, d.i, s.w + dx, s.h + dy);
    liveRef.current = next;
    setLive(next);
  };
  const end = () => {
    stop.current();
    const d = drag.current;
    drag.current = null;
    setDragging(null);
    const done = liveRef.current;
    liveRef.current = null;
    setLive(null);
    if (d && done) {
      onLayout?.(done);
      say(d.i, done);
    }
  };
  const key = (e: KeyboardEvent<HTMLElement>, i: number) => {
    const by: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const step = by[e.key];
    if (!step || !onLayout) return;
    e.preventDefault();
    const s = base[i] as Rect;
    const next = e.shiftKey ? resizeTo(base, i, s.w + step[0], s.h + step[1]) : moveTo(base, i, s.x + step[0], s.y + step[1]);
    onLayout(next);
    say(i, next);
  };

  return (
    <>
      <ul
        ref={ref}
        className={`dash-grid${onLayout ? " is-editing" : ""}`}
        aria-label={label}
        style={{ "--rows": Math.max(rowsOf(layouts), 1) } as CSSProperties}
      >
        {readingOrder(layouts).map((i) => {
          const w = widgets[i] as Widget;
          const r = layouts[i] as Rect;
          return (
            <li
              key={w.key || `new-${i}`}
              className={dragging === i ? "is-dragging" : undefined}
              style={{ "--x": r.x, "--y": r.y, "--w": r.w, "--h": r.h } as CSSProperties}
            >
              {render(w, i)}
              {onLayout && (
                <>
                  <button
                    type="button"
                    className="dash-handle dash-move"
                    aria-label={`Déplacer « ${w.title} »`}
                    title="Glisser pour déplacer, ou flèches du clavier"
                    onPointerDown={(e) => begin(e, i, "move")}
                    onKeyDown={(e) => key(e, i)}
                  >
                    ⠿
                  </button>
                  <button
                    type="button"
                    className="dash-handle dash-size"
                    aria-label={`Redimensionner « ${w.title} »`}
                    title="Glisser pour redimensionner, ou Maj + flèches"
                    onPointerDown={(e) => begin(e, i, "size")}
                    onKeyDown={(e) => key(e, i)}
                  >
                    ◢
                  </button>
                </>
              )}
            </li>
          );
        })}
      </ul>
      <p className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
    </>
  );
}
