import type { NodeType } from "./types";

const PATHS: Record<string, React.ReactElement> = {
  script: <><path d="M7 3h7l4 4v14H7z" /><path d="M14 3v4h4M9.5 12h6M9.5 15h6M9.5 18h4" /></>,
  condition: <path d="M12 3l9 9-9 9-9-9z" />,
  switch: <path d="M12 3l9 9-9 9-9-9zM12 8v8M8 12h8" />,
  transform: <path d="M4 6h16M4 12h10M4 18h6M17 14l3 4-3 4" />,
  schedule: <><rect x="3" y="5" width="14" height="14" rx="2" /><path d="M3 10h14M7 3v4M13 3v4" /><circle cx="18" cy="17" r="4" /><path d="M18 15v2l1.2 1" /></>,
  model: <><path d="M6 3h9l4 4v14H6z" /><path d="M15 3v4h4M9 11h7M9 14h7M9 17h4" /></>,
  file: <><path d="M6 3h8l5 5v13H6z" /><path d="M14 3v5h5M12 11v6M9.5 14.5L12 17l2.5-2.5" /></>,
  cache: <><ellipse cx="12" cy="6" rx="7" ry="3" /><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3" /><path d="M16 17l2 2 3-3" /></>,
  ask: <><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 9h8M8 13h5M8 17h3" /></>,
  http_public: <><circle cx="12" cy="12" r="8" /><path d="M4 12h16M12 4c2.5 2.5 2.5 13.5 0 16M12 4c-2.5 2.5-2.5 13.5 0 16" /></>,
  feed: <><path d="M5 5a14 14 0 0 1 14 14M5 11a8 8 0 0 1 8 8" /><circle cx="6" cy="18" r="1.5" /></>,
  vault: <><rect x="4" y="5" width="16" height="14" rx="2" /><circle cx="12" cy="12" r="3.5" /><path d="M12 8.5V6M12 18v-2.5M15.5 12H18M6 12h2.5" /></>,
  sftp: <><path d="M4 4h10l6 6v10H4z" /><path d="M14 4v6h6M9 15h6M12 12v6" /></>,
  ssh: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 9l3 3-3 3M12 15h5" /></>,
  ansible: <><path d="M5 20l7-16 7 16" /><path d="M8.2 14h7.6M12 11l-3 6" /></>,
  smtp: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 7l9 6 9-6" /></>,
  ldap: <><circle cx="12" cy="5" r="2.5" /><circle cx="5" cy="19" r="2.5" /><circle cx="19" cy="19" r="2.5" /><path d="M12 7.5v4M12 11.5H5V16.5M12 11.5h7v5" /></>,
  while: <path d="M4 12a8 8 0 0 1 14-5M18 3v4h-4M20 12a8 8 0 0 1-14 5M6 21v-4h4M12 9v3l2 1.5" />,
  agent: <><circle cx="12" cy="8" r="3.5" /><path d="M5 20c0-4 3-6.5 7-6.5s7 2.5 7 6.5M3 6l2 1M21 6l-2 1" /></>,
  sql: <><ellipse cx="12" cy="6" rx="7" ry="3" /><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6" /></>,
  http: <path d="M4 12h16M14 6l6 6-6 6M10 6l-6 6 6 6" />,
  wait: <path d="M7 3h10v4l-5 5 5 5v4H7v-4l5-5-5-5z" />,
  approval: <><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.5 3.5-7 8-7s8 2.5 8 7" /></>,
  action: <><circle cx="12" cy="12" r="3.5" /><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" /></>,
  subworkflow: <><rect x="3" y="3" width="18" height="18" rx="2" /><rect x="6.5" y="6.5" width="4.5" height="4.5" /><rect x="13" y="13" width="4.5" height="4.5" /><path d="M11 8.75h2.25V13" /></>,
  foreach: <path d="M4 12a8 8 0 0 1 14-5M18 3v4h-4M20 12a8 8 0 0 1-14 5M6 21v-4h4" />,
  race: <path d="M6 21V4M6 4h11l-2.5 4 2.5 4H6" />,
  join: <path d="M5 4v6a4 4 0 0 0 4 4h6a4 4 0 0 0 4-4V4M12 14v7" />,
  ai: <path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z" />,
  throw: <><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.2v.8" /></>,
  note: <><path d="M5 4h14v12l-4 4H5z" /><path d="M15 20v-4h4M8 9h8M8 13h5" /></>,
  end: <><path d="M12 22s7-6.5 7-12a7 7 0 0 0-14 0c0 5.5 7 12 7 12z" /><circle cx="12" cy="10" r="2.6" /></>,
};

export type IconKind = NodeType | "note" | "end" | "start";

/** Decorative line icon (the accessible name always comes from the visible label next to it). */
export function NodeIcon({ kind, size = 28 }: { kind: IconKind; size?: number }) {
  if (kind === "start") {
    return (
      <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <circle cx="12" cy="12" r="10" className="icon-start" />
        <path d="M6.5 12h9M12 7.5l4.5 4.5-4.5 4.5" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" className={`icon icon-${kind}`}>
      {PATHS[kind]}
    </svg>
  );
}
