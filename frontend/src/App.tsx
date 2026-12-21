import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { RequireRole } from "./components/RequireRole";
import { Shell } from "./components/Shell";
import { AuthProvider, useAuth } from "./lib/auth";
import { roleHome } from "./lib/roles";
import { Admin } from "./pages/Admin";
import { AlertQueue } from "./pages/AlertQueue";
import { CaseView } from "./pages/CaseView";
import { Evaluation } from "./pages/Evaluation";
import { Holds } from "./pages/Holds";
import { StrDetail } from "./pages/StrDetail";
import { StrQueue } from "./pages/StrQueue";

const Landing = lazy(() => import("./landing/Landing"));

function LandingPage() {
  return (
    <Suspense fallback={<div style={{ minHeight: "100vh", background: "#050506" }} aria-busy="true" />}>
      <Landing />
    </Suspense>
  );
}

function Home() {
  const { state } = useAuth();
  // Dark while auth loads: "/" is the public home page for most visitors.
  if (state.status === "loading") return <div style={{ minHeight: "100vh", background: "#050506" }} aria-busy="true" />;
  if (state.status === "signed-out") return <LandingPage />;
  if (state.status !== "ready") return <Navigate to="/login" replace />;
  return <Navigate to={roleHome(state.me.role)} replace />;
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
        <Route element={<Shell />}>
          <Route path="/alerts" element={<RequireRole roles={["analyst", "admin"]}><AlertQueue /></RequireRole>} />
          <Route path="/cases/:id" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><CaseView /></RequireRole>} />
          <Route path="/str" element={<RequireRole roles={["reviewer", "admin"]}><StrQueue /></RequireRole>} />
          <Route path="/str/:id" element={<RequireRole roles={["reviewer", "admin"]}><StrDetail /></RequireRole>} />
          <Route path="/holds" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><Holds /></RequireRole>} />
          <Route path="/evaluation" element={<RequireRole roles={["analyst", "reviewer", "admin"]}><Evaluation /></RequireRole>} />
          <Route path="/admin" element={<RequireRole roles={["admin"]}><Admin /></RequireRole>} />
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
