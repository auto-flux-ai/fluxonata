export const slug = (s: string) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40) || "widget";

/** A key made from a title that no other widget of the dashboard uses. */
export const uniqueKey = (title: string, taken: string[]) => {
  const base = slug(title);
  let k = base;
  for (let n = 2; taken.includes(k); n++) k = `${base}-${n}`;
  return k;
};
