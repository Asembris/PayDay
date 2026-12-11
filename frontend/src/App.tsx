import { lazy, Suspense, useState } from "react";
import { EvidenceProvider } from "./components/Evidence";
import { Intro, introSeen } from "./components/Intro";
import { Shell } from "./components/Shell";
import { useRoute } from "./lib/router";
import { Overview } from "./views/Overview";

const Investigations = lazy(() => import("./views/Investigations"));
const CaseView = lazy(() => import("./views/Case"));
const Funding = lazy(() => import("./views/Funding"));
const Settlement = lazy(() => import("./views/Settlement"));
const Verification = lazy(() => import("./views/Verification"));
const Markets = lazy(() => import("./views/Markets"));

export function App() {
  const route = useRoute();
  const [intro, setIntro] = useState(() => !introSeen());
  return (
    <EvidenceProvider>
      {intro && <Intro onDone={() => setIntro(false)} />}
      <div inert={intro || undefined} className="app" data-intro={intro || undefined}>
        <Shell route={route}>
          <Suspense fallback={<p className="loading">Opening view…</p>}>
            {route.view === "overview" && <Overview />}
            {route.view === "investigations" && <Investigations id={route.id} />}
            {route.view === "case" && <CaseView id={route.id} />}
            {route.view === "funding" && <Funding />}
            {route.view === "settlement" && <Settlement />}
            {route.view === "verification" && <Verification />}
            {route.view === "markets" && <Markets />}
          </Suspense>
        </Shell>
      </div>
    </EvidenceProvider>
  );
}
