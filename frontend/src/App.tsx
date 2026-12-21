import { lazy, Suspense, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";

import { LoadBoundary, PageFailed } from "./components/LoadBoundary";
import { RequireRole } from "./components/RequireRole";
import { AuthProvider, useAuth } from "./lib/auth";
import { roleHome } from "./lib/roles";

// Every route is its own chunk. The public pages are what most visitors (and the Vercel deploy with no
// API behind it) see, so the analyst app's pages, cytoscape and the shell load only once someone signs in.
const Landing = lazy(() => import("./landing/Landing"));
const Shell = lazy(() => import("./components/Shell").then((m) => ({ default: m.Shell })));
const AlertQueue = lazy(() => import("./pages/AlertQueue").then((m) => ({ default: m.AlertQueue })));
const CaseView = lazy(() => import("./pages/CaseView").then((m) => ({ default: m.CaseView })));
const StrQueue = lazy(() => import("./pages/StrQueue").then((m) => ({ default: m.StrQueue })));
const StrDetail = lazy(() => import("./pages/StrDetail").then((m) => ({ default: m.StrDetail })));
const Holds = lazy(() => import("./pages/Holds").then((m) => ({ default: m.Holds })));
const Evaluation = lazy(() => import("./pages/Evaluation").then((m) => ({ default: m.Evaluation })));
const Admin = lazy(() => import("./pages/Admin").then((m) => ({ default: m.Admin })));

const DARK = <div style={{ minHeight: "100vh", background: "#050506" }} aria-busy="true" />;

function LandingPage() {
  return (
    <LoadBoundary fallback={<PageFailed />}>
      <Suspense fallback={DARK}>
        <Landing />
      </Suspense>
    </LoadBoundary>
  );
}

function AppPage({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  return (
    <LoadBoundary fallback={<PageFailed />} resetKey={pathname}>
      <Suspense fallback={<div className="page" aria-busy="true" />}>{children}</Suspense>
    </LoadBoundary>
  );
}

function Home() {
  const { state } = useAuth();
  if (state.status === "ready") return <Navigate to={roleHome(state.me.role)} replace />;
  if (state.status === "no-account") return <Navigate to="/login" replace />;
  // Loading, signed out, or the API is unreachable (the public Vercel site has no API behind it): "/"
  // is the public home page, so it never waits on the API or bounces a returning visitor to sign-in.
  return <LandingPage />;
}

/** The route table without a router, so tests can mount it in a MemoryRouter. */
export function AppRoutes() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LandingPage />} />
        <Route path="/" element={<Home />} />
        <Route path="/about" element={<LandingPage />} />
        <Route path="/how" element={<LandingPage />} />
        <Route path="/demo" element={<LandingPage />} />
        <Route path="/trust" element={<LandingPage />} />
        <Route path="/team" element={<LandingPage />} />
        <Route element={<LoadBoundary fallback={<PageFailed />}><Suspense fallback={DARK}><Shell /></Suspense></LoadBoundary>}>
          <Route path="/alerts" element={<RequireRole roles={["analyst", "admin"]}><AppPage><AlertQueue /></AppPage></RequireRole>} />
          <Route path="/cases/:id" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><AppPage><CaseView /></AppPage></RequireRole>} />
          <Route path="/str" element={<RequireRole roles={["reviewer", "admin"]}><AppPage><StrQueue /></AppPage></RequireRole>} />
          <Route path="/str/:id" element={<RequireRole roles={["reviewer", "admin"]}><AppPage><StrDetail /></AppPage></RequireRole>} />
          <Route path="/holds" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><AppPage><Holds /></AppPage></RequireRole>} />
          <Route path="/evaluation" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><AppPage><Evaluation /></AppPage></RequireRole>} />
          <Route path="/admin" element={<RequireRole roles={["admin"]}><AppPage><Admin /></AppPage></RequireRole>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
