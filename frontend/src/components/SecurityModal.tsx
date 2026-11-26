import { FormEvent, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Copy, ShieldCheck, ShieldOff, X } from "lucide-react";
import { api, User } from "../api/client";

interface SecurityModalProps {
  user: User;
  onUserUpdated: (user: User) => void;
  onClose: () => void;
}

export function SecurityModal({ user, onUserUpdated, onClose }: SecurityModalProps) {
  const [setupData, setSetupData] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const handleStartSetup = async () => {
    setError(null);
    setBusy(true);
    try {
      const data = await api.setup2FA();
      setSetupData(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize 2FA");
    } finally {
      setBusy(false);
    }
  };

  const handleEnable = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const updated = await api.enable2FA(code);
      onUserUpdated(updated);
      setSetupData(null);
      setCode("");
      setMessage("Two-Factor Authentication is now enabled!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid code");
    } finally {
      setBusy(false);
    }
  };

  const handleDisable = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const updated = await api.disable2FA(code);
      onUserUpdated(updated);
      setCode("");
      setMessage("Two-Factor Authentication has been disabled.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid code");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-2xl w-full max-w-md p-6 shadow-2xl space-y-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-indigo-400" />
            <h3 className="font-semibold text-white">2FA Account Security</h3>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
            {error}
          </div>
        )}
        {message && (
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">
            {message}
          </div>
        )}

        <div className="p-3.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between">
          <div>
            <div className="text-xs text-slate-400">Authenticator App (TOTP)</div>
            <div className="text-sm font-semibold text-white mt-0.5">
              {user.totp_enabled ? "Enabled" : "Not Enabled"}
            </div>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
              user.totp_enabled
                ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                : "bg-slate-800 text-slate-400"
            }`}
          >
            {user.totp_enabled ? "Protected" : "Off"}
          </span>
        </div>

        {!user.totp_enabled && !setupData && (
          <button
            onClick={handleStartSetup}
            disabled={busy}
            className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-semibold transition"
          >
            {busy ? "Generating QR..." : "Set Up 2FA (Google Authenticator / Authy)"}
          </button>
        )}

        {setupData && (
          <form onSubmit={handleEnable} className="space-y-4">
            <p className="text-xs text-slate-400">
              1. Scan this QR code in Google Authenticator, Authy, or 1Password:
            </p>
            <div className="flex justify-center bg-white p-4 rounded-xl">
              <QRCodeSVG value={setupData.otpauth_uri} size={168} />
            </div>
            <div className="bg-slate-950 border border-slate-800 rounded-lg p-2.5 flex items-center justify-between gap-2">
              <code className="text-xs text-indigo-300 font-mono truncate">{setupData.secret}</code>
              <button
                type="button"
                onClick={() => navigator.clipboard.writeText(setupData.secret).catch(() => {})}
                className="p-1.5 rounded bg-slate-800 hover:bg-indigo-600 text-slate-300 hover:text-white"
                title="Copy manual key"
              >
                <Copy className="w-3.5 h-3.5" />
              </button>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1.5">
                2. Enter the 6-digit code to verify & activate:
              </label>
              <input
                type="text"
                inputMode="numeric"
                required
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                placeholder="123456"
                className="w-full px-3 py-2.5 bg-slate-950 border border-slate-800 rounded-lg text-center font-mono text-base tracking-[0.3em] text-white"
              />
            </div>
            <button
              type="submit"
              disabled={busy || code.length < 6}
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-semibold"
            >
              {busy ? "Activating..." : "Confirm & Enable 2FA"}
            </button>
          </form>
        )}

        {user.totp_enabled && (
          <form onSubmit={handleDisable} className="space-y-3 pt-2 border-t border-slate-800">
            <label className="block text-xs text-slate-400">
              Enter your current 6-digit code to disable 2FA:
            </label>
            <input
              type="text"
              inputMode="numeric"
              required
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="123456"
              className="w-full px-3 py-2 bg-slate-950 border border-slate-800 rounded-lg text-center font-mono tracking-[0.3em] text-white"
            />
            <button
              type="submit"
              disabled={busy || code.length < 6}
              className="w-full py-2 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/30 text-red-300 text-xs font-semibold flex items-center justify-center gap-1.5"
            >
              <ShieldOff className="w-3.5 h-3.5" />
              Disable 2FA
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
