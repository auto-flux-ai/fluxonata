import { act, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { chart, clock, gauge, kpi, list, text } from "./testkit";
import { WidgetCard } from "./WidgetCard";

const withData = (w: ReturnType<typeof kpi>, data: unknown) => ({ ...w, snapshot: { status: "ok" as const, data, fetched_at: null, error: "", stale: false } });

describe("indicator: change and curve", () => {
  const trend = (history: number[], display = {}) => withData(kpi({ display: { trend: true, ...display } }), { value: history.at(-1), tone: null, history });

  it("shows the change since the previous reading in words as well as with an arrow, coloured by what is good news", () => {
    render(<WidgetCard widget={trend([10, 12], { good: "down" })} />);
    const delta = screen.getByTestId("kpi-delta");
    expect(delta).toHaveTextContent("+20,0 %");
    expect(delta).toHaveTextContent("en hausse, défavorable"); // une hausse d'échecs est une mauvaise nouvelle
    expect(delta).toHaveClass("worse");
  });

  it("counts a fall as good news when the direction is up for good, and says « stable » when nothing changed", () => {
    const { unmount } = render(<WidgetCard widget={trend([12, 6])} />);
    expect(screen.getByTestId("kpi-delta")).toHaveTextContent("−50,0 %");
    expect(screen.getByTestId("kpi-delta")).toHaveTextContent("en baisse, défavorable");
    unmount();
    render(<WidgetCard widget={trend([5, 5])} />);
    expect(screen.getByTestId("kpi-delta")).toHaveTextContent("stable");
  });

  it("shows no change with fewer than two readings or when not asked", () => {
    const { unmount } = render(<WidgetCard widget={trend([7])} />);
    expect(screen.queryByTestId("kpi-delta")).toBeNull();
    unmount();
    render(<WidgetCard widget={withData(kpi(), { value: 3, tone: null, history: [1, 3] })} />);
    expect(screen.queryByTestId("kpi-delta")).toBeNull();
  });

  it("draws the last readings as a curve described for a screen reader", () => {
    render(<WidgetCard widget={withData(kpi({ display: { sparkline: true } }), { value: 4, tone: null, history: [1, 2, 4] })} />);
    expect(screen.getByRole("img", { name: /Les 3 dernières lectures, de 1,0 à 4,0/ })).toBeInTheDocument();
  });
});

describe("gauge", () => {
  it("draws a ring as a meter with its value, its maximum and the tone written", () => {
    render(<WidgetCard widget={gauge()} />);
    const meter = screen.getByRole("meter", { name: "Taux de réussite" });
    expect(meter).toHaveAttribute("aria-valuenow", "94");
    expect(meter).toHaveAttribute("aria-valuemin", "0");
    expect(meter).toHaveAttribute("aria-valuemax", "100");
    expect(screen.getByTestId("gauge-value").textContent).toMatch(/94\s%/);
    expect(screen.getByTestId("gauge-percent")).toHaveTextContent("94 % de 100");
    expect(screen.getByText("Attention")).toBeInTheDocument();
  });

  it("draws a bar against its target, and never fills more than 100 %", () => {
    render(
      <WidgetCard
        widget={gauge({
          display: { style: "bar", max: 50, decimals: 0 },
          snapshot: { status: "ok", data: { value: 80, tone: null }, fetched_at: null, error: "", stale: false },
        })}
      />,
    );
    expect(screen.getByRole("meter")).toHaveAttribute("aria-valuemax", "50");
    expect(screen.getByTestId("gauge-percent")).toHaveTextContent("100 % de 50");
    expect(document.querySelector(".dw-bar-fill")).toHaveStyle({ width: "100%" });
  });

  it("shows « — » and no meter when there is no value yet", () => {
    render(<WidgetCard widget={withData(gauge(), { value: null, tone: null })} />);
    expect(screen.queryByRole("meter")).toBeNull();
    expect(screen.getByTestId("gauge-value")).toHaveTextContent("—");
  });
});

describe("list", () => {
  it("shows title, sub-title, value, a badge whose tone is written, and a progress bar per row", () => {
    render(<WidgetCard widget={list()} />);
    const rows = within(screen.getByRole("list", { name: "Liste : Commandes" })).getAllByRole("listitem");
    expect(rows).toHaveLength(3);
    expect(within(rows[0] as HTMLElement).getByText("Commande 1")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText("Souris")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText("12")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText(/Confirmée/)).toHaveClass("tone-ok");
    expect(within(rows[0] as HTMLElement).getByText("(Normal)")).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText("(Critique)")).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByRole("progressbar", { name: "Commande 1 : 80 %" })).toHaveAttribute("value", "80");
  });

  it("has no tone for a text it does not know, no bar without a number, and respects max_rows", () => {
    render(<WidgetCard widget={list({ display: { ...list().display, max_rows: 3 } })} />);
    const third = screen.getAllByRole("listitem")[2] as HTMLElement;
    expect(within(third).getByText("Autre")).not.toHaveClass("tone-ok");
    expect(within(third).queryByRole("progressbar")).toBeNull();
  });

  it("limits the rows and says so when there is none", () => {
    const { unmount } = render(<WidgetCard widget={list({ display: { title: "nom", max_rows: 1 } })} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    unmount();
    render(<WidgetCard widget={withData(list(), { rows: [] })} />);
    expect(screen.getByText("Aucune ligne.")).toBeInTheDocument();
  });
});

describe("text and clock", () => {
  it("shows the text as plain text, never as markup, with its tone written", () => {
    render(<WidgetCard widget={text()} />);
    expect(screen.getByText("Astreinte : <b>voir</b> le planning")).toBeInTheDocument();
    expect(document.querySelector(".dw-text b")).toBeNull();
    expect(screen.getByText("Attention")).toBeInTheDocument();
  });

  it("needs no reading: no waiting message, no refresh button, no age", () => {
    render(<WidgetCard widget={text()} onRefresh={async () => ({})} />);
    expect(screen.queryByText(/Première lecture/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Actualiser/ })).toBeNull();
  });

  afterEach(() => vi.useRealTimers());

  it("shows the time of its time zone and moves every second, then stops when removed", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-14T10:00:00Z")); // 19:00:00 à Tokyo
    const { unmount } = render(<WidgetCard widget={clock()} />);
    expect(screen.getByText("19:00:00")).toBeInTheDocument();
    expect(screen.getByText("Tokyo")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(screen.getByText("19:00:01")).toBeInTheDocument();
    expect(document.querySelector("[aria-live]")?.textContent ?? "").not.toContain("19:00"); // pas une zone vivante
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("only moves every minute when it shows the date and time", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-14T10:00:00Z"));
    render(<WidgetCard widget={clock({ display: { timezone: "UTC", format: "datetime" } })} />);
    const before = document.querySelector("time")?.textContent;
    act(() => {
      vi.advanceTimersByTime(30_000);
    });
    expect(document.querySelector("time")?.textContent).toBe(before);
    act(() => {
      vi.advanceTimersByTime(30_000);
    });
    expect(document.querySelector("time")?.textContent).not.toBe(before);
  });

  it("falls back to UTC for an unknown time zone instead of breaking the page", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-14T10:00:00Z"));
    render(<WidgetCard widget={clock({ display: { timezone: "Mars/Olympus", format: "time" } })} />);
    expect(screen.getByText("10:00:00")).toBeInTheDocument();
  });

  it("still draws the other kinds", () => {
    render(<WidgetCard widget={chart()} />);
    expect(screen.getByRole("img")).toBeInTheDocument();
  });
});
