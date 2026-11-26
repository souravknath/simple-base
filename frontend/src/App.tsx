import { useEffect, useState } from "react";
import { api, BrowserSession, getStoredToken, setStoredToken, User } from "./api/client";
import { DashboardPage } from "./pages/DashboardPage";
import { LiveSessionPage } from "./pages/LiveSessionPage";
import { LoginPage } from "./pages/LoginPage";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [activeSession, setActiveSession] = useState<BrowserSession | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  useEffect(() => {
    // Handle SSO callback redirect (?sso_token=...)
    const params = new URLSearchParams(window.location.search);
    const ssoToken = params.get("sso_token");
    if (ssoToken) {
      setStoredToken(ssoToken);
      window.history.replaceState({}, document.title, window.location.pathname);
    }

    const token = getStoredToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    api
      .me()
      .then(setUser)
      .catch(() => setStoredToken(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  const handleLogout = () => {
    setStoredToken(null);
    setActiveSession(null);
    setUser(null);
  };

  if (checkingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-400 text-sm">
        Loading BrowserCloud...
      </div>
    );
  }

  if (!user) {
    return <LoginPage onAuth={setUser} />;
  }

  if (activeSession) {
    return (
      <LiveSessionPage
        session={activeSession}
        selectedProjectId={selectedProjectId}
        onExit={() => setActiveSession(null)}
      />
    );
  }

  return (
    <DashboardPage
      user={user}
      selectedProjectId={selectedProjectId}
      onSelectProjectId={setSelectedProjectId}
      onUserUpdated={setUser}
      onLogout={handleLogout}
      onOpenSession={setActiveSession}
    />
  );
}
