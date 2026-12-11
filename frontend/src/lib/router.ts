import { useEffect, useState } from "react";

export type Route =
  | { view: "overview" }
  | { view: "investigations"; id?: string }
  | { view: "case"; id: string }
  | { view: "funding" }
  | { view: "settlement" }
  | { view: "verification" }
  | { view: "markets" };

export function parse(hash: string): Route {
  const [view = "", id] = hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  switch (view) {
    case "investigations":
      return id ? { view, id } : { view };
    case "case":
      return id ? { view, id } : { view: "overview" };
    case "funding":
    case "settlement":
    case "verification":
    case "markets":
      return { view };
    default:
      return { view: "overview" };
  }
}

export function href(route: Route): string {
  if ("id" in route && route.id) return `#/${route.view}/${encodeURIComponent(route.id)}`;
  return route.view === "overview" ? "#/" : `#/${route.view}`;
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parse(window.location.hash));
  useEffect(() => {
    const onHash = () => {
      setRoute(parse(window.location.hash));
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return route;
}
