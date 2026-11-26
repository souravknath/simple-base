import { useEffect, useRef, useState } from "react";
import RFB from "@novnc/novnc";

interface BrowserCanvasProps {
  wsUrl: string;
  onStatusChange?: (status: "connecting" | "connected" | "disconnected") => void;
  onRfbReady?: (rfb: RFB | null) => void;
}

export function BrowserCanvas({ wsUrl, onStatusChange, onRfbReady }: BrowserCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const rfbRef = useRef<RFB | null>(null);
  const [status, setStatus] = useState<"connecting" | "connected" | "disconnected">("connecting");

  useEffect(() => {
    if (!containerRef.current || !wsUrl) return;

    setStatus("connecting");
    onStatusChange?.("connecting");

    const rfb = new RFB(containerRef.current, wsUrl, {
      wsProtocols: ["binary"],
    });
    rfb.scaleViewport = true;
    rfb.resizeSession = false;
    rfb.clipViewport = false;
    rfb.focusOnClick = true;
    rfb.background = "#020617";

    const handleConnect = () => {
      setStatus("connected");
      onStatusChange?.("connected");
      rfb.focus();
    };

    const handleDisconnect = () => {
      setStatus("disconnected");
      onStatusChange?.("disconnected");
    };

    rfb.addEventListener("connect", handleConnect);
    rfb.addEventListener("disconnect", handleDisconnect);
    rfbRef.current = rfb;
    onRfbReady?.(rfb);

    return () => {
      rfb.removeEventListener("connect", handleConnect);
      rfb.removeEventListener("disconnect", handleDisconnect);
      onRfbReady?.(null);
      try {
        rfb.disconnect();
      } catch {
        // ignore cleanup error
      }
      rfbRef.current = null;
    };
  }, [wsUrl, onStatusChange, onRfbReady]);

  return (
    <div className="relative flex-1 w-full h-full bg-slate-950 overflow-hidden">
      <div ref={containerRef} className="w-full h-full" />
      {status !== "connected" && (
        <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950/80 backdrop-blur-sm pointer-events-none">
          <div className="w-8 h-8 border-2 border-indigo-500 border-t-transparent rounded-full animate-spin mb-3" />
          <p className="text-sm text-slate-300 font-medium">
            {status === "connecting"
              ? "Connecting to remote browser stream..."
              : "Disconnected from remote browser"}
          </p>
        </div>
      )}
    </div>
  );
}
