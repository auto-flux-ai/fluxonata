import { useEffect } from "react";

/** Sur un serveur qui n'ouvre qu'un environnement, les couleurs « production » (rouge, orange) ne signalent plus rien : on les neutralise partout (voir theme.css). */
export function EnvMode({ single }: { single: boolean }) {
  useEffect(() => {
    if (single) document.documentElement.dataset.envSingle = "1";
    else delete document.documentElement.dataset.envSingle;
    return () => {
      delete document.documentElement.dataset.envSingle;
    };
  }, [single]);
  return null;
}
