import { FormEvent, useEffect, useState } from "react";
import { Building2, Globe, KeyRound, Lock, Mail, ShieldCheck } from "lucide-react";
import { api, setStoredToken, User } from "../api/client";

interface LoginPageProps {
  onAuth: (user: User) => void;
}

export function LoginPage({ onAuth }: LoginPageProps) {
  const [authTab, setAuthTab] = useState<"password" | "otp" | "register">("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // Email OTP state
  const [otpSent, setOtpSent] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [devOtpHint, setDevOtpHint] = useState<string | null>(null);

  // TOTP 2FA state
  const [tempToken, setTempToken] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState("");

  const [providers, setProviders] = useState({
    google: false,
    github: false,
    microsoft: false,
    enterprise_sso: false,
  });
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api
      .getAuthProviders()
      .then((p) =>
        setProviders({
          google: p.google,
          github: p.github,
          microsoft: p.microsoft,
          enterprise_sso: p.enterprise_sso,
        })
      )
      .catch(() => {});
  }, []);

  const handlePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      const res =
        authTab === "password"
          ? await api.login(email, password)
          : await api.register(email, password);

      if (res.requires_2fa && res.temp_token) {
        setTempToken(res.temp_token);
        return;
      }

      if (res.access_token && res.user) {
        setStoredToken(res.access_token);
        onAuth(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const handleRequestOtp = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      const res = await api.requestEmailOtp(email);
      setOtpSent(true);
      setInfo(res.message);
      setDevOtpHint(res.dev_code || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send OTP");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.verifyEmailOtp(email, otpCode);
      if (res.access_token && res.user) {
        setStoredToken(res.access_token);
        onAuth(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid OTP code");
    } finally {
      setLoading(false);
    }
  };

  const handleVerify2FA = async (e: FormEvent) => {
    e.preventDefault();
    if (!tempToken) return;
    setError(null);
    setLoading(true);
    try {
      const res = await api.verify2FALogin(tempToken, totpCode);
      if (res.access_token && res.user) {
        setStoredToken(res.access_token);
        onAuth(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid 2FA code");
    } finally {
      setLoading(false);
    }
  };

  const handleSsoClick = (provider: "google" | "github" | "microsoft" | "enterprise") => {
    const isConfigured =
      provider === "enterprise" ? providers.enterprise_sso : providers[provider];
    if (!isConfigured) {
      const envPrefix = provider === "enterprise" ? "OIDC" : provider.toUpperCase();
      setError(
        `${provider.charAt(0).toUpperCase() + provider.slice(1)} SSO is ready — add ${envPrefix}_CLIENT_ID and ${envPrefix}_CLIENT_SECRET to .env and restart backend.`
      );
      return;
    }
    window.location.href = `/api/auth/sso/${provider}/login`;
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 px-4 py-8">
      <div className="w-full max-w-md bg-slate-900 border border-slate-800 rounded-2xl p-8 shadow-2xl">
        <div className="flex items-center gap-3 mb-6">
          <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center">
            <Globe className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white">BrowserCloud</h1>
            <p className="text-xs text-slate-400">Live Cross-Browser & Automated Testing</p>
          </div>
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
            {error}
          </div>
        )}
        {info && (
          <div className="mb-4 p-3 rounded-lg bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-xs">
            {info}
            {devOtpHint && (
              <div className="mt-1.5 font-mono text-sm font-bold text-emerald-400">
                Dev OTP Code: {devOtpHint}
              </div>
            )}
          </div>
        )}

        {tempToken ? (
          <form onSubmit={handleVerify2FA} className="space-y-4">
            <div className="flex items-center gap-2 text-indigo-300 text-sm font-semibold">
              <ShieldCheck className="w-5 h-5" />
              Two-Factor Authentication Required
            </div>
            <p className="text-xs text-slate-400">
              Enter the 6-digit code from your authenticator app (Google Authenticator / Authy).
            </p>
            <input
              type="text"
              inputMode="numeric"
              autoFocus
              required
              maxLength={6}
              value={totpCode}
              onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, ""))}
              placeholder="123456"
              className="w-full px-4 py-3 bg-slate-950 border border-slate-800 rounded-lg text-center text-lg font-mono tracking-[0.4em] text-white focus:outline-none focus:border-indigo-500"
            />
            <button
              type="submit"
              disabled={loading || totpCode.length < 6}
              className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold rounded-lg transition"
            >
              {loading ? "Verifying..." : "Verify & Sign In"}
            </button>
            <button
              type="button"
              onClick={() => {
                setTempToken(null);
                setTotpCode("");
                setError(null);
              }}
              className="w-full py-2 text-xs text-slate-400 hover:text-white"
            >
              Back to Sign In
            </button>
          </form>
        ) : (
          <>
            {/* Auth Mode Tabs: Password | Email OTP | Register */}
            <div className="grid grid-cols-3 bg-slate-950 rounded-lg p-1 mb-5 border border-slate-800 text-xs font-medium">
              <button
                type="button"
                onClick={() => {
                  setAuthTab("password");
                  setError(null);
                  setInfo(null);
                }}
                className={`py-2 rounded-md transition ${
                  authTab === "password"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Password
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthTab("otp");
                  setOtpSent(false);
                  setError(null);
                  setInfo(null);
                }}
                className={`py-2 rounded-md transition ${
                  authTab === "otp"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Email OTP
              </button>
              <button
                type="button"
                onClick={() => {
                  setAuthTab("register");
                  setError(null);
                  setInfo(null);
                }}
                className={`py-2 rounded-md transition ${
                  authTab === "register"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Sign Up
              </button>
            </div>

            {authTab === "otp" ? (
              !otpSent ? (
                <form onSubmit={handleRequestOtp} className="space-y-4">
                  <div>
                    <label className="block text-xs font-medium text-slate-400 mb-1.5">
                      Email Address (Passwordless OTP)
                    </label>
                    <div className="relative">
                      <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="you@company.com"
                        className="w-full pl-10 pr-3 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                      />
                    </div>
                  </div>
                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold rounded-lg transition flex items-center justify-center gap-2"
                  >
                    <KeyRound className="w-4 h-4" />
                    {loading ? "Sending Code..." : "Send 6-Digit Login Code"}
                  </button>
                </form>
              ) : (
                <form onSubmit={handleVerifyOtp} className="space-y-4">
                  <div>
                    <label className="block text-xs font-medium text-slate-400 mb-1.5">
                      Enter 6-Digit OTP sent to {email}
                    </label>
                    <input
                      type="text"
                      inputMode="numeric"
                      autoFocus
                      required
                      maxLength={6}
                      value={otpCode}
                      onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ""))}
                      placeholder="123456"
                      className="w-full px-4 py-3 bg-slate-950 border border-slate-800 rounded-lg text-center text-lg font-mono tracking-[0.4em] text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={loading || otpCode.length < 6}
                    className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold rounded-lg transition"
                  >
                    {loading ? "Signing In..." : "Verify OTP & Sign In"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setOtpSent(false);
                      setOtpCode("");
                      setDevOtpHint(null);
                    }}
                    className="w-full text-xs text-slate-400 hover:text-white"
                  >
                    Use a different email
                  </button>
                </form>
              )
            ) : (
              <form onSubmit={handlePasswordSubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1.5">
                    Email Address
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@company.com"
                      className="w-full pl-10 pr-3 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-400 mb-1.5">
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="password"
                      required
                      minLength={6}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full pl-10 pr-3 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={loading}
                  className="w-full py-2.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold rounded-lg transition"
                >
                  {loading
                    ? "Please wait..."
                    : authTab === "password"
                      ? "Sign In"
                      : "Create Account"}
                </button>
              </form>
            )}

            {/* SSO Divider */}
            <div className="my-6 flex items-center gap-3">
              <div className="h-px flex-1 bg-slate-800" />
              <span className="text-[11px] uppercase tracking-wider text-slate-500">
                Or continue with SSO
              </span>
              <div className="h-px flex-1 bg-slate-800" />
            </div>

            {/* SSO Buttons: Google, GitHub, Microsoft, Enterprise SAML/OIDC */}
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => handleSsoClick("google")}
                className="py-2.5 px-3 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 transition flex items-center justify-center gap-2"
              >
                <span className="font-bold text-red-400">G</span>
                Google
              </button>
              <button
                type="button"
                onClick={() => handleSsoClick("github")}
                className="py-2.5 px-3 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 transition flex items-center justify-center gap-2"
              >
                <span className="font-bold text-slate-200">GH</span>
                GitHub
              </button>
              <button
                type="button"
                onClick={() => handleSsoClick("microsoft")}
                className="py-2.5 px-3 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 transition flex items-center justify-center gap-2"
              >
                <span className="font-bold text-sky-400">MS</span>
                Microsoft
              </button>
              <button
                type="button"
                onClick={() => handleSsoClick("enterprise")}
                className="py-2.5 px-3 rounded-lg bg-slate-950 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 transition flex items-center justify-center gap-2"
              >
                <Building2 className="w-3.5 h-3.5 text-indigo-400" />
                Enterprise SSO
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
