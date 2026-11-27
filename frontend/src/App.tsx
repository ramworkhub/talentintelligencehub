import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { useAuth } from "./lib/auth";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";
import { Requisitions } from "./pages/Requisitions";
import { RequisitionDetail } from "./pages/RequisitionDetail";
import { Candidates } from "./pages/Candidates";
import { CandidateProfile } from "./pages/CandidateProfile";
import { Approvals } from "./pages/Approvals";
import { Sourcing } from "./pages/Sourcing";
import { Interviews } from "./pages/Interviews";
import { Offers } from "./pages/Offers";
import { Communications } from "./pages/Communications";
import { Workflows } from "./pages/Workflows";
import { WorkflowDefinitions } from "./pages/WorkflowDefinitions";
import { RunDetail } from "./pages/RunDetail";
import { Simulation } from "./pages/Simulation";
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
        <Route path="/candidates/:id" element={<CandidateProfile />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/sourcing" element={<Sourcing />} />
        <Route path="/interviews" element={<Interviews />} />
        <Route path="/offers" element={<Offers />} />
        <Route path="/communications" element={<Communications />} />
        <Route path="/workflows" element={<Workflows />} />
        <Route path="/workflows/definitions" element={<WorkflowDefinitions />} />
        <Route path="/workflows/:id" element={<RunDetail />} />
        <Route path="/simulation" element={<Simulation />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/admin" element={<Admin />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
