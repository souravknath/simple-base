declare module "@novnc/novnc" {
  export default class RFB {
    constructor(target: HTMLElement, url: string, options?: Record<string, unknown>);
    scaleViewport: boolean;
    resizeSession: boolean;
    clipViewport: boolean;
    background: string;
    focusOnClick: boolean;
    addEventListener(event: string, callback: (e: CustomEvent) => void): void;
    removeEventListener(event: string, callback: (e: CustomEvent) => void): void;
    disconnect(): void;
    focus(): void;
    clipboardPasteFrom(text: string): void;
  }
}
