import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { useAuth } from "./lib/auth";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";
import { Requisitions } from "./pages/Requisitions";
import { RequisitionDetail } from "./pages/RequisitionDetail";
import { Candidates } from "./pages/Candidates";
import { Approvals } from "./pages/Approvals";
import { Sourcing } from "./pages/Sourcing";
import { Workflows } from "./pages/Workflows";
import { RunDetail } from "./pages/RunDetail";
import { Analytics } from "./pages/Analytics";
import { Admin } from "./pages/Admin";

function Protected({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();
  if (!ready) return <Loading label="Checking session" />;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <Protected>
            <Layout />
          </Protected>
        }
      >
        <Route path="/" element={<Dashboard />} />
        <Route path="/requisitions" element={<Requisitions />} />
        <Route path="/requisitions/:id" element={<RequisitionDetail />} />
        <Route path="/candidates" element={<Candidates />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/sourcing" element={<Sourcing />} />
        <Route path="/workflows" element={<Workflows />} />
        <Route path="/workflows/:id" element={<RunDetail />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/admin" element={<Admin />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
