import asyncio
import html
import json
import logging
import re
import time
from typing import Any

import httpx
import websockets

logger = logging.getLogger(__name__)

# Full DOM Technology Recorder injected via CDP:
# - Pierces Open Shadow DOM (composedPath + recursive shadowRoot traversal)
# - Attaches to same-origin <iframe> documents automatically
# - Captures Official Playwright ARIA/Label/Role locators + Angular formcontrolname + XPath
# - Properly records <select> dropdowns, checkboxes/radios, inputs, clicks, and Enter keys
# - Captures ML DOM + Spatial Feature Fingerprints for self-healing replay
RECORDER_JS = r"""
(() => {
  const KEY = '__bc_recorded_steps_v1';
  const ENABLED_KEY = '__bc_recording_enabled_v1';
  const loadSteps = () => {
    try { return JSON.parse(sessionStorage.getItem(KEY) || '[]'); } catch { return []; }
  };
  const saveSteps = (steps) => {
    try { sessionStorage.setItem(KEY, JSON.stringify(steps.slice(-200))); } catch {}
  };
  const isRecordingEnabled = () => {
    try { return sessionStorage.getItem(ENABLED_KEY) !== '0'; } catch { return true; }
  };

  window.__bcStartRecording = () => {
    try {
      sessionStorage.setItem(ENABLED_KEY, '1');
      sessionStorage.setItem(KEY, '[]');
    } catch {}
    return true;
  };
  window.__bcResumeRecording = () => {
    try {
      sessionStorage.setItem(ENABLED_KEY, '1');
    } catch {}
    return true;
  };
  window.__bcStopRecording = () => {
    try {
      sessionStorage.setItem(ENABLED_KEY, '0');
      sessionStorage.setItem(KEY, '[]');
    } catch {}
    return true;
  };
  window.__bcDrainSteps = () => {
    const s = loadSteps();
    saveSteps([]);
    return s;
  };

  if (window.__bcRecorderInstalled) return true;
  window.__bcRecorderInstalled = true;

  const queryAllDeep = (sel, root = document) => {
    const out = [];
    const visit = (node) => {
      if (!node || !node.querySelectorAll) return;
      try { out.push(...node.querySelectorAll(sel)); } catch {}
      try {
        for (const el of node.querySelectorAll('*')) {
          if (el.shadowRoot) visit(el.shadowRoot);
          if (el.tagName === 'IFRAME') {
            try { if (el.contentDocument) visit(el.contentDocument); } catch {}
          }
        }
      } catch {}
    };
    visit(root);
    return out;
  };

  const isUnique = (sel) => {
    try { return queryAllDeep(sel).length === 1; } catch { return false; }
  };

  const buildXPath = (el) => {
    if (!el || el.nodeType !== 1) return '';
    if (el.id) return `//*[@id="${el.id}"]`;
    const parts = [];
    let cur = el;
    for (let d = 0; cur && cur.nodeType === 1 && d < 12; d++) {
      const tag = cur.tagName.toLowerCase();
      if (tag === 'html') break;
      let idx = 1;
      let sib = cur.previousElementSibling;
      while (sib) {
        if (sib.tagName === cur.tagName) idx++;
        sib = sib.previousElementSibling;
      }
      parts.unshift(`${tag}[${idx}]`);
      cur = cur.parentElement;
    }
    return parts.length ? '//' + parts.join('/') : '';
  };

  const labelFor = (el) => {
    const tag = (el.tagName || '').toLowerCase();
    const doc = el.ownerDocument || document;
    if (tag === 'select' || tag === 'input' || tag === 'textarea') {
      const byFor = el.id ? doc.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
      const nearby = byFor || (el.parentElement && el.parentElement.querySelector('label')) || el.closest('label');
      const txt = (
        (nearby && nearby.innerText) ||
        el.getAttribute('aria-label') ||
        el.getAttribute('placeholder') ||
        el.getAttribute('formcontrolname') ||
        el.getAttribute('name') ||
        el.id ||
        tag
      ).trim();
      return txt.replace(/\s+/g, ' ').slice(0, 48);
    }
    const childAlt = el.querySelector && el.querySelector('img[alt]') ? el.querySelector('img[alt]').getAttribute('alt') : '';
    const childAria = el.querySelector && el.querySelector('[aria-label]') ? el.querySelector('[aria-label]').getAttribute('aria-label') : '';
    const childTitle = el.querySelector && el.querySelector('[title]') ? el.querySelector('[title]').getAttribute('title') : '';
    const txt = (
      el.innerText ||
      el.getAttribute('aria-label') ||
      el.getAttribute('alt') ||
      el.getAttribute('title') ||
      el.getAttribute('placeholder') ||
      el.getAttribute('name') ||
      childAria ||
      childAlt ||
      childTitle ||
      el.id ||
      el.tagName
    ).trim();
    return txt.replace(/\s+/g, ' ').slice(0, 48);
  };

  const buildPlaywrightLocator = (el, primaryCss) => {
    const tag = (el.tagName || '').toLowerCase();
    const testId = el.getAttribute('data-testid') || el.getAttribute('data-test');
    if (testId) return `page.getByTestId(${JSON.stringify(testId)})`;
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) return `page.getByPlaceholder(${JSON.stringify(placeholder)})`;
    const lbl = labelFor(el);
    if ((tag === 'input' || tag === 'select' || tag === 'textarea') && lbl && lbl !== tag) {
      return `page.getByLabel(${JSON.stringify(lbl)})`;
    }
    const role = el.getAttribute('role') || (tag === 'button' ? 'button' : tag === 'a' ? 'link' : '');
    if (role && lbl && lbl !== tag) {
      return `page.getByRole(${JSON.stringify(role)}, { name: ${JSON.stringify(lbl)} })`;
    }
    return `page.locator(${JSON.stringify(primaryCss || tag)})`;
  };

  const buildSelectors = (el) => {
    const list = [];
    if (!el || !el.tagName) return list;
    const tag = el.tagName.toLowerCase();
    const pushIfUnique = (sel) => { if (sel && isUnique(sel)) list.push(sel); };

    const isDynamicId = (id) => {
      if (!id) return true;
      return /^(:r|react-|mui-|mat-|ng-|ember|el-id-|headlessui-|radix-|downshift-)/i.test(id)
        || /[0-9a-f]{8}-[0-9a-f]{4}/i.test(id)
        || /\d{4,}/.test(id);
    };

    for (const attr of ['data-testid', 'data-test', 'data-test-id', 'data-cy', 'data-qa', 'data-automation-id', 'data-e2e', 'data-id']) {
      const v = el.getAttribute(attr);
      if (v) pushIfUnique(`[${attr}="${CSS.escape(v)}"]`);
    }
    const fcn = el.getAttribute('formcontrolname');
    if (fcn) pushIfUnique(`${tag}[formcontrolname="${CSS.escape(fcn)}"]`);
    if (el.id && !isDynamicId(el.id)) pushIfUnique(`#${CSS.escape(el.id)}`);

    const href = tag === 'a' ? el.getAttribute('href') : null;
    if (href && href !== '#' && !href.startsWith('javascript:')) {
      pushIfUnique(`a[href="${CSS.escape(href)}"]`);
    }

    const alt = el.getAttribute('alt');
    if (alt) pushIfUnique(`${tag}[alt="${CSS.escape(alt)}"]`);
    const childImg = tag !== 'img' && el.querySelector ? el.querySelector('img[alt]') : null;
    if (childImg && childImg.getAttribute('alt')) {
      pushIfUnique(`img[alt="${CSS.escape(childImg.getAttribute('alt'))}"]`);
    }

    const aria = el.getAttribute('aria-label');
    if (aria) pushIfUnique(`${tag}[aria-label="${CSS.escape(aria)}"]`);
    const title = el.getAttribute('title');
    if (title) pushIfUnique(`${tag}[title="${CSS.escape(title)}"]`);
    const name = el.getAttribute('name');
    if (name) pushIfUnique(`${tag}[name="${CSS.escape(name)}"]`);
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) pushIfUnique(`${tag}[placeholder="${CSS.escape(placeholder)}"]`);
    if (el.id && isDynamicId(el.id)) pushIfUnique(`#${CSS.escape(el.id)}`);

    const cls = typeof el.className === 'string'
      ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 3).map(c => '.' + CSS.escape(c)).join('')
      : '';
    if (cls && isUnique(`${tag}${cls}`)) list.push(`${tag}${cls}`);

    if (list.length === 0) {
      const parts = [];
      let cur = el;
      for (let depth = 0; cur && cur.tagName && cur.tagName.toLowerCase() !== 'html' && depth < 16; depth++) {
        let seg = cur.tagName.toLowerCase();
        if (cur.id && isUnique(`#${CSS.escape(cur.id)}`)) {
          parts.unshift(`#${CSS.escape(cur.id)}`);
          break;
        }
        const curFcn = cur.getAttribute && cur.getAttribute('formcontrolname');
        if (curFcn) seg += `[formcontrolname="${CSS.escape(curFcn)}"]`;
        const parent = cur.parentElement;
        if (parent) {
          const sibs = Array.from(parent.children).filter(c => c.tagName === cur.tagName);
          if (sibs.length > 1) seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
        }
        parts.unshift(seg);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) { list.push(candidate); break; }
        cur = parent;
      }
      if (list.length === 0 && parts.length > 0) list.push(parts.join(' > '));
    }
    return [...new Set(list)];
  };

  const fingerprintFor = (el) => {
    const r = el.getBoundingClientRect();
    const vw = Math.max(window.innerWidth || 1280, 1);
    const vh = Math.max(window.innerHeight || 800, 1);
    return {
      tag: (el.tagName || '').toLowerCase(),
      role: el.getAttribute('role') || '',
      label: labelFor(el),
      href: el.getAttribute('href') || '',
      fcn: el.getAttribute('formcontrolname') || '',
      aria: el.getAttribute('aria-label') || '',
      title: el.getAttribute('title') || '',
      name: el.getAttribute('name') || '',
      placeholder: el.getAttribute('placeholder') || '',
      xpath: buildXPath(el),
      classes: typeof el.className === 'string' ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 8) : [],
      rx: Number(((r.left + r.width / 2) / vw).toFixed(3)),
      ry: Number(((r.top + r.height / 2) / vh).toFixed(3)),
    };
  };

  const pushStep = (step) => {
    if (!isRecordingEnabled()) return;
    const steps = loadSteps();
    const prev = steps[steps.length - 1];
    if (prev && step.action === 'fill' && prev.action === 'fill' && prev.selectors[0] === step.selectors[0]) {
      steps[steps.length - 1] = step;
    } else {
      steps.push(step);
    }
    saveSteps(steps);
  };

  const recordFillOrSelect = (el) => {
    if (!el) return;
    const isContentEditable = el.isContentEditable || el.getAttribute?.('contenteditable') === 'true';
    if (!isContentEditable && !['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return;
    const type = (el.getAttribute('type') || '').toLowerCase();
    const sels = buildSelectors(el);
    const lbl = labelFor(el);
    if (isContentEditable && !['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) {
      const val = (el.innerText || el.textContent || '').trim();
      pushStep({
        action: 'fill',
        description: `Type "${val.slice(0, 30)}" into "${lbl}"`,
        selectors: sels,
        pw_locator: buildPlaywrightLocator(el, sels[0]),
        text: lbl,
        value: val,
        fingerprint: fingerprintFor(el),
        timeout_ms: 15000,
      });
      return;
    }
    if (el.tagName === 'SELECT') {
      const optText = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : el.value;
      pushStep({
        action: 'select',
        description: `Select "${optText}" in "${lbl}"`,
        selectors: sels,
        pw_locator: buildPlaywrightLocator(el, sels[0]),
        text: lbl,
        value: el.value ?? '',
        fingerprint: fingerprintFor(el),
        timeout_ms: 15000,
      });
      return;
    }
    if (type === 'checkbox' || type === 'radio') {
      pushStep({
        action: 'check',
        description: `${el.checked ? 'Check' : 'Uncheck'} "${lbl}"`,
        selectors: sels,
        pw_locator: buildPlaywrightLocator(el, sels[0]),
        text: lbl,
        value: el.checked ? 'true' : 'false',
        fingerprint: fingerprintFor(el),
        timeout_ms: 15000,
      });
      return;
    }
    const val = el.value ?? '';
    pushStep({
      action: 'fill',
      description: `Type "${type === 'password' ? '••••••' : val.slice(0, 30)}" into "${lbl}"`,
      selectors: sels,
      pw_locator: buildPlaywrightLocator(el, sels[0]),
      text: lbl,
      value: val,
      fingerprint: fingerprintFor(el),
      timeout_ms: 15000,
    });
  };

  const attachToDoc = (doc) => {
    if (!doc || doc.__bcAttached) return;
    doc.__bcAttached = true;

    const SVG_TAGS = new Set(['svg', 'path', 'g', 'use', 'circle', 'rect', 'polygon', 'line', 'polyline', 'ellipse']);

    doc.addEventListener('click', (e) => {
      try {
        const path = e.composedPath ? e.composedPath() : [e.target];
        let raw = path.find(n => n && n.nodeType === 1) || e.target;
        if (!raw || !raw.tagName) return;
        while (raw && raw.parentElement && SVG_TAGS.has((raw.tagName || '').toLowerCase())) {
          raw = raw.parentElement;
        }
        const el = raw.closest ? (raw.closest('a,button,input,select,textarea,label,[role="button"],[role="menuitem"],[role="link"],[role="tab"],[role="option"],[tabindex="0"]') || raw) : raw;
        if (!el || !el.tagName) return;
        // Avoid duplicate click + change on <select> or checkboxes (handled cleanly by change)
        if (el.tagName === 'SELECT') return;
        const sels = buildSelectors(el);
        const lbl = labelFor(el);
        pushStep({
          action: 'click',
          description: `Click "${lbl}"`,
          selectors: sels,
          pw_locator: buildPlaywrightLocator(el, sels[0]),
          text: lbl,
          value: '',
          fingerprint: fingerprintFor(el),
          timeout_ms: 15000,
        });
      } catch {}
    }, { capture: true, passive: true });

    doc.addEventListener('input', (e) => {
      try {
        const raw = (e.composedPath && e.composedPath()[0]) || e.target;
        if (raw && raw.tagName !== 'SELECT') recordFillOrSelect(raw);
      } catch {}
    }, { capture: true, passive: true });

    doc.addEventListener('change', (e) => {
      try {
        const raw = (e.composedPath && e.composedPath()[0]) || e.target;
        recordFillOrSelect(raw);
      } catch {}
    }, { capture: true, passive: true });

    doc.addEventListener('keydown', (e) => {
      try {
        const raw = (e.composedPath && e.composedPath()[0]) || e.target;
        if (e.key === 'Enter' && raw && (['INPUT', 'TEXTAREA'].includes(raw.tagName) || raw.isContentEditable)) {
          recordFillOrSelect(raw);
          const sels = buildSelectors(raw);
          const lbl = labelFor(raw);
          pushStep({
            action: 'press',
            description: `Press Enter in "${lbl}"`,
            selectors: sels,
            pw_locator: buildPlaywrightLocator(raw, sels[0]),
            text: lbl,
            value: 'Enter',
            fingerprint: fingerprintFor(raw),
            timeout_ms: 15000,
          });
        }
      } catch {}
    }, { capture: true, passive: true });

    // Attach to any same-origin iframes
    try {
      doc.querySelectorAll('iframe').forEach((f) => {
        try { if (f.contentDocument) attachToDoc(f.contentDocument); } catch {}
      });
    } catch {}
  };

  attachToDoc(document);
  try {
    const mo = new MutationObserver(() => {
      document.querySelectorAll('iframe').forEach((f) => {
        try { if (f.contentDocument) attachToDoc(f.contentDocument); } catch {}
      });
    });
    mo.observe(document.documentElement || document, { childList: true, subtree: true });
  } catch {}

  window.__bcGetSteps = () => loadSteps();
  window.__bcClearSteps = () => { saveSteps([]); return true; };
  return true;
})()
"""


def _rewrite_ws_url(raw_ws_url: str, container_ip: str, cdp_port: int) -> str:
    ws_url = raw_ws_url.replace("ws://127.0.0.1:9223", f"ws://{container_ip}:{cdp_port}")
    ws_url = ws_url.replace("ws://127.0.0.1:", f"ws://{container_ip}:")
    ws_url = ws_url.replace("ws://localhost:", f"ws://{container_ip}:")
    return ws_url


async def _get_all_page_ws_urls(
    container_ip: str, cdp_port: int = 9222, timeout: float = 15.0
) -> list[str]:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(
                    f"http://{container_ip}:{cdp_port}/json/list",
                    headers={"Host": "127.0.0.1:9223"},
                )
                resp.raise_for_status()
                targets = resp.json()
            urls = [
                _rewrite_ws_url(t["webSocketDebuggerUrl"], container_ip, cdp_port)
                for t in targets
                if t.get("type") == "page"
                and t.get("webSocketDebuggerUrl")
                and not str(t.get("url", "")).startswith(("devtools://", "chrome-extension://"))
            ]
            if urls:
                return urls
        except Exception as exc:
            last_err = exc
        await asyncio.sleep(0.5)
    raise RuntimeError(f"Browser CDP at {container_ip}:{cdp_port} not ready: {last_err}")


async def _get_page_ws_url(container_ip: str, cdp_port: int = 9222, timeout: float = 15.0) -> str:
    urls = await _get_all_page_ws_urls(container_ip, cdp_port, timeout=timeout)
    return urls[0]


async def _cdp_call(
    ws: Any,
    msg_id: int,
    method: str,
    params: dict[str, Any] | None = None,
    console_errors: list[str] | None = None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"CDP call '{method}' timed out after {timeout}s (tab may have crashed or is unresponsive)")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        data = json.loads(raw)
        if data.get("method") == "Page.javascriptDialogOpening":
            try:
                await ws.send(
                    json.dumps(
                        {
                            "id": 999999,
                            "method": "Page.handleJavaScriptDialog",
                            "params": {"accept": True},
                        }
                    )
                )
            except Exception:
                pass
        if console_errors is not None and data.get("method") == "Runtime.exceptionThrown":
            exc_text = (
                data.get("params", {})
                .get("exceptionDetails", {})
                .get("text", "Uncaught page exception")
            )
            console_errors.append(exc_text)
        if data.get("id") == msg_id:
            return data


_ACTIVE_RECORDERS: dict[str, asyncio.Task[Any]] = {}


def stop_persistent_recorder(session_id: str) -> None:
    task = _ACTIVE_RECORDERS.pop(session_id, None)
    if task and not task.done():
        task.cancel()


async def _persistent_recorder_loop(session_id: str, container_ip: str, cdp_port: int) -> None:
    """Keeps a CDP WebSocket open while recording so Page.addScriptToEvaluateOnNewDocument
    persists across full-page navigations on multi-page sites like Amazon."""
    try:
        ws_url = await _get_page_ws_url(container_ip, cdp_port, timeout=10.0)
        async with websockets.connect(ws_url, max_size=None) as ws:
            await _cdp_call(ws, 1, "Page.enable")
            await _cdp_call(ws, 2, "Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER_JS})
            # Hold connection open (auto-expires after 30 minutes max)
            deadline = time.monotonic() + 1800.0
            while time.monotonic() < deadline:
                try:
                    await asyncio.wait_for(ws.recv(), timeout=15.0)
                except asyncio.TimeoutError:
                    await ws.ping()
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("Persistent recorder loop ended for %s: %s", session_id, exc)
    finally:
        if _ACTIVE_RECORDERS.get(session_id) is asyncio.current_task():
            _ACTIVE_RECORDERS.pop(session_id, None)


def start_persistent_recorder(session_id: str, container_ip: str, cdp_port: int = 9222) -> None:
    stop_persistent_recorder(session_id)
    _ACTIVE_RECORDERS[session_id] = asyncio.create_task(
        _persistent_recorder_loop(session_id, container_ip, cdp_port)
    )


async def inject_recorder_into_session(container_ip: str, cdp_port: int = 9222) -> None:
    ws_urls = await _get_all_page_ws_urls(container_ip, cdp_port)
    for ws_url in ws_urls:
        try:
            async with websockets.connect(ws_url, max_size=None) as ws:
                await _cdp_call(ws, 1, "Page.enable")
                await _cdp_call(ws, 2, "Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER_JS})
                await _cdp_call(ws, 3, "Runtime.evaluate", {"expression": RECORDER_JS, "returnByValue": True})
                await _cdp_call(
                    ws,
                    4,
                    "Runtime.evaluate",
                    {"expression": "window.__bcStartRecording && window.__bcStartRecording()", "returnByValue": True},
                )
        except Exception as exc:
            logger.debug("Skipping tab during recorder inject: %s", exc)


async def fetch_recorded_steps_from_session(
    container_ip: str,
    cdp_port: int = 9222,
    clear: bool = False,
    auto_inject: bool = True,
) -> list[dict[str, Any]]:
    ws_urls = await _get_all_page_ws_urls(container_ip, cdp_port, timeout=6.0)
    drained_all: list[dict[str, Any]] = []
    for ws_url in ws_urls:
        try:
            async with websockets.connect(ws_url, max_size=None) as ws:
                # Auto-attach recorder to newly opened tabs or cross-origin navigations
                # IMPORTANT: use __bcResumeRecording (NOT __bcStartRecording) so steps saved
                # in sessionStorage right before a full-page navigation are NEVER wiped!
                if auto_inject and not clear:
                    check = await _cdp_call(
                        ws,
                        1,
                        "Runtime.evaluate",
                        {"expression": "Boolean(window.__bcRecorderInstalled)", "returnByValue": True},
                    )
                    installed = bool(check.get("result", {}).get("result", {}).get("value"))
                    if not installed:
                        await _cdp_call(ws, 2, "Page.enable")
                        await _cdp_call(ws, 3, "Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER_JS})
                        await _cdp_call(ws, 4, "Runtime.evaluate", {"expression": RECORDER_JS, "returnByValue": True})
                        await _cdp_call(
                            ws,
                            5,
                            "Runtime.evaluate",
                            {"expression": "window.__bcResumeRecording && window.__bcResumeRecording()", "returnByValue": True},
                        )

                expr = "window.__bcDrainSteps ? window.__bcDrainSteps() : (window.__bcGetSteps ? window.__bcGetSteps() : [])"
                res = await _cdp_call(ws, 6, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
                steps = res.get("result", {}).get("result", {}).get("value") or []
                if isinstance(steps, list) and steps:
                    drained_all.extend(steps)

                if clear:
                    await _cdp_call(
                        ws,
                        7,
                        "Runtime.evaluate",
                        {"expression": "window.__bcStopRecording ? window.__bcStopRecording() : (window.__bcClearSteps && window.__bcClearSteps())"},
                    )
        except Exception as exc:
            logger.debug("Skipping tab during step sync: %s", exc)
    return drained_all


def substitute_variables(text: str, variables: dict[str, str]) -> str:
    if not text or not variables:
        return text
    return re.sub(
        r"\{\{(\w+)\}\}",
        lambda m: str(variables.get(m.group(1), m.group(0))),
        text,
    )


async def execute_steps_via_cdp(
    container_ip: str,
    cdp_port: int,
    start_url: str,
    steps: list[dict[str, Any]],
    variables: dict[str, str],
    on_progress: Any = None,
) -> tuple[bool, list[dict[str, Any]], list[str]]:
    """
    Replays recorded/Playwright steps over CDP across Main DOM, Open Shadow DOM, and iframes
    with smart timeouts, XPath fallback, and ML weighted similarity self-healing.
    """
    ws_url = await _get_page_ws_url(container_ip, cdp_port)
    known_ws_urls: set[str] = set(await _get_all_page_ws_urls(container_ip, cdp_port, timeout=5.0))
    results: list[dict[str, Any]] = []
    console_errors: list[str] = []
    all_passed = True
    msg_id = 10

    ws = await websockets.connect(ws_url, max_size=None)
    try:
        async def _init_tab(sock: Any) -> None:
            nonlocal msg_id
            msg_id += 1
            await _cdp_call(sock, msg_id, "Page.enable", console_errors=console_errors)
            msg_id += 1
            await _cdp_call(sock, msg_id, "Runtime.enable", console_errors=console_errors)
            msg_id += 1
            await _cdp_call(sock, msg_id, "Network.enable", console_errors=console_errors)

        async def _switch_to_new_tab_if_opened() -> bool:
            nonlocal ws, ws_url
            try:
                cur_urls = await _get_all_page_ws_urls(container_ip, cdp_port, timeout=2.0)
            except Exception:
                return False
            new_tabs = [u for u in cur_urls if u not in known_ws_urls]
            if new_tabs:
                known_ws_urls.update(new_tabs)
                target_url = new_tabs[-1]
                try:
                    await ws.close()
                except Exception:
                    pass
                ws_url = target_url
                ws = await websockets.connect(ws_url, max_size=None)
                await _init_tab(ws)
                await asyncio.sleep(1.2)
                return True
            return False

        await _init_tab(ws)
        try:
            await _cdp_call(ws, 4, "Network.clearBrowserCookies", console_errors=console_errors)
            await _cdp_call(
                ws,
                5,
                "Runtime.evaluate",
                {"expression": "try { window.__bcStopRecording && window.__bcStopRecording(); localStorage.clear(); sessionStorage.clear(); } catch {}"},
                console_errors=console_errors,
            )
        except Exception:
            pass
        resolved_start = substitute_variables(start_url, variables)
        await _cdp_call(ws, 6, "Page.navigate", {"url": resolved_start}, console_errors=console_errors)
        await asyncio.sleep(2.5)

        for idx, raw_step in enumerate(steps):
            await _switch_to_new_tab_if_opened()
            if on_progress:
                await on_progress(idx + 1, results, console_errors)
            step_start = time.monotonic()
            action = raw_step.get("action", "click")
            desc = raw_step.get("description") or f"Step {idx + 1}: {action}"
            selectors = raw_step.get("selectors") or []
            fallback_text = substitute_variables(raw_step.get("text") or "", variables)
            fingerprint = raw_step.get("fingerprint") or {}
            value = substitute_variables(raw_step.get("value") or "", variables)
            timeout_ms = max(int(raw_step.get("timeout_ms") or 15000), 15000)

            healed_selector: str | None = None
            passed = False
            error_msg = ""

            try:
                if action == "goto":
                    msg_id += 1
                    await _cdp_call(ws, msg_id, "Page.navigate", {"url": value}, console_errors=console_errors)
                    await asyncio.sleep(1.5)
                    passed = True
                elif action == "wait":
                    ms = int(value) if str(value).isdigit() else 1000
                    await asyncio.sleep(min(ms, 15000) / 1000.0)
                    passed = True
                elif action == "scroll":
                    msg_id += 1
                    dy = int(value) if str(value).lstrip("-").isdigit() else 500
                    await _cdp_call(
                        ws,
                        msg_id,
                        "Runtime.evaluate",
                        {"expression": f"window.scrollBy(0, {dy});"},
                        console_errors=console_errors,
                    )
                    passed = True
                elif action == "assert_text":
                    deadline = asyncio.get_running_loop().time() + (timeout_ms / 1000.0)
                    while asyncio.get_running_loop().time() < deadline:
                        msg_id += 1
                        expr = f"document.body && document.body.innerText.includes({json.dumps(value)})"
                        res = await _cdp_call(
                            ws,
                            msg_id,
                            "Runtime.evaluate",
                            {"expression": expr, "returnByValue": True},
                            console_errors=console_errors,
                        )
                        if res.get("result", {}).get("result", {}).get("value") is True:
                            passed = True
                            break
                        await asyncio.sleep(0.4)
                    if not passed:
                        error_msg = f'Assertion failed: expected text "{value}" was not visible on page'
                elif action in {"click", "fill", "select", "check", "press"}:
                    deadline = asyncio.get_running_loop().time() + (timeout_ms / 1000.0)
                    while asyncio.get_running_loop().time() < deadline:
                        msg_id += 1
                        js = rf"""
                        (() => {{
                          const sels = {json.dumps(selectors)};
                          const fallbackText = {json.dumps(fallback_text)};
                          const fp = {json.dumps(fingerprint)};
                          const action = {json.dumps(action)};
                          const val = {json.dumps(value)};

                          const queryAllDeep = (sel, root = document) => {{
                            const out = [];
                            const visit = (node) => {{
                              if (!node || !node.querySelectorAll) return;
                              try {{ out.push(...node.querySelectorAll(sel)); }} catch {{}}
                              try {{
                                for (const el of node.querySelectorAll('*')) {{
                                  if (el.shadowRoot) visit(el.shadowRoot);
                                  if (el.tagName === 'IFRAME') {{
                                    try {{ if (el.contentDocument) visit(el.contentDocument); }} catch {{}}
                                  }}
                                }}
                              }} catch {{}}
                            }};
                            visit(root);
                            return out;
                          }};

                          const isVisible = (node) => {{
                            if (!node) return false;
                            const r = node.getBoundingClientRect();
                            return r.width > 0 && r.height > 0 && getComputedStyle(node).visibility !== 'hidden';
                          }};
                          const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
                          const diceSim = (a, b) => {{
                            if (!a || !b) return 0;
                            if (a === b) return 1;
                            if (a.includes(b) || b.includes(a)) return 0.78;
                            const bigrams = (s) => {{
                              const set = new Set();
                              for (let i = 0; i < s.length - 1; i++) set.add(s.slice(i, i + 2));
                              return set;
                            }};
                            const A = bigrams(a), B = bigrams(b);
                            if (!A.size || !B.size) return 0;
                            let hit = 0;
                            A.forEach(x => {{ if (B.has(x)) hit++; }});
                            return (2 * hit) / (A.size + B.size);
                          }};

                          const nodeLabel = (n) => {{
                            const tag = (n.tagName || '').toLowerCase();
                            const doc = n.ownerDocument || document;
                            if (tag === 'select' || tag === 'input' || tag === 'textarea') {{
                              const byFor = n.id ? doc.querySelector(`label[for="${{CSS.escape(n.id)}}"]`) : null;
                              const nearby = byFor || (n.parentElement && n.parentElement.querySelector('label')) || n.closest('label');
                              return norm((nearby && nearby.innerText) || n.getAttribute('aria-label') || n.getAttribute('placeholder') || n.getAttribute('formcontrolname') || n.getAttribute('name') || '');
                            }}
                            return norm(n.innerText || n.getAttribute('aria-label') || n.getAttribute('title') || '');
                          }};

                          let el = null;
                          let used = null;

                          // 1. Deep CSS selectors (Main DOM + Shadow DOM + same-origin iframes)
                          for (let i = 0; i < sels.length; i++) {{
                            const all = queryAllDeep(sels[i]).filter(isVisible);
                            if (all.length === 1) {{
                              el = all[0]; used = sels[i]; break;
                            }} else if (all.length > 1) {{
                              const targetTxt = norm(fallbackText || fp.label || '');
                              const byTxt = targetTxt ? all.find(n => diceSim(nodeLabel(n), targetTxt) >= 0.75) : null;
                              if (byTxt) {{ el = byTxt; used = sels[i] + ' [text]'; break; }}
                            }}
                          }}

                          // 2. XPath fallback
                          if (!el && fp.xpath) {{
                            try {{
                              const xr = document.evaluate(fp.xpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
                              if (xr.singleNodeValue && isVisible(xr.singleNodeValue)) {{
                                el = xr.singleNodeValue; used = 'xpath=' + fp.xpath;
                              }}
                            }} catch {{}}
                          }}

                          // 3. ML Weighted Feature Similarity Classifier (AI-Heal across Main + Shadow + iframes)
                          if (!el && (fallbackText || Object.keys(fp).length > 0)) {{
                            const vw = Math.max(window.innerWidth || 1280, 1);
                            const vh = Math.max(window.innerHeight || 800, 1);
                            const targetTxt = norm(fallbackText || fp.label || '');
                            const candidates = queryAllDeep('a,button,input,select,textarea,label,[role="button"],[role="menuitem"],li').filter(isVisible);
                            let best = null;
                            let bestScore = 0;
                            for (const c of candidates) {{
                              let score = 0;
                              const ownTxt = nodeLabel(c);
                              if (targetTxt) score += diceSim(ownTxt, targetTxt) * 0.45;
                              if (fp.fcn && c.getAttribute('formcontrolname') === fp.fcn) score += 0.38;
                              if (fp.href && c.getAttribute('href') === fp.href) score += 0.35;
                              if (fp.aria && c.getAttribute('aria-label') === fp.aria) score += 0.25;
                              if (fp.name && c.getAttribute('name') === fp.name) score += 0.25;
                              if (fp.placeholder && c.getAttribute('placeholder') === fp.placeholder) score += 0.25;
                              if (fp.tag && c.tagName.toLowerCase() === fp.tag) score += 0.12;
                              if (fp.classes && fp.classes.length && typeof c.className === 'string') {{
                                const cSet = new Set(c.className.trim().split(/\s+/));
                                const overlap = fp.classes.filter(x => cSet.has(x)).length / fp.classes.length;
                                score += overlap * 0.13;
                              }}
                              if (typeof fp.rx === 'number' && typeof fp.ry === 'number') {{
                                const r = c.getBoundingClientRect();
                                const dx = (r.left + r.width / 2) / vw - fp.rx;
                                const dy = (r.top + r.height / 2) / vh - fp.ry;
                                score += (1 - Math.min(1, Math.hypot(dx, dy))) * 0.10;
                              }}
                              if (score > bestScore) {{ bestScore = score; best = c; }}
                            }}
                            if (best && bestScore >= 0.45) {{
                              el = best;
                              used = 'AI-Heal (' + Math.round(Math.min(1, bestScore) * 100) + '% match)';
                            }}
                          }}

                          if (!el) return {{ ok: false }};
                          el.scrollIntoView({{ block: 'center', behavior: 'instant' }});

                          if (action === 'click') {{
                            const r = el.getBoundingClientRect();
                            if (el.ownerDocument === document && r.width > 0 && r.height > 0) {{
                              const cx = Math.round(r.left + r.width / 2);
                              const cy = Math.round(r.top + r.height / 2);
                              if (cx > 0 && cy > 0) {{
                                return {{ ok: true, used, healed: sels.length > 0 && used !== sels[0], cdpClick: {{ x: cx, y: cy }} }};
                              }}
                            }}
                            el.click();
                          }} else if (action === 'select') {{
                            el.focus();
                            el.value = val;
                            el.dispatchEvent(new Event('input', {{ bubbles: true, composed: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true, composed: true }}));
                          }} else if (action === 'check') {{
                            const desired = val === 'true';
                            if (el.checked !== desired) el.click();
                          }} else if (action === 'fill') {{
                            el.focus();
                            if (el.isContentEditable && !['INPUT', 'TEXTAREA'].includes(el.tagName)) {{
                              el.innerText = val;
                              el.dispatchEvent(new Event('input', {{ bubbles: true, composed: true }}));
                            }} else {{
                              const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set
                                || Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                              if (nativeSetter && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {{
                                nativeSetter.call(el, val);
                              }} else {{
                                el.value = val;
                              }}
                              el.dispatchEvent(new Event('input', {{ bubbles: true, composed: true }}));
                              el.dispatchEvent(new Event('change', {{ bubbles: true, composed: true }}));
                            }}
                          }} else if (action === 'press') {{
                            el.focus();
                            const k = val || 'Enter';
                            const kOpts = {{ key: k, code: k === 'Enter' ? 'Enter' : k, bubbles: true, cancelable: true, composed: true }};
                            el.dispatchEvent(new KeyboardEvent('keydown', kOpts));
                            el.dispatchEvent(new KeyboardEvent('keypress', kOpts));
                            el.dispatchEvent(new KeyboardEvent('keyup', kOpts));
                            if (k === 'Enter' && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
                          }}
                          return {{ ok: true, used, healed: sels.length > 0 && used !== sels[0] }};
                        }})()
                        """
                        async def _dispatch_real_click(sock: Any, pt: dict[str, Any]) -> None:
                            nonlocal msg_id
                            x, y = pt["x"], pt["y"]
                            for ev_type, extra in (
                                ("mouseMoved", {}),
                                ("mousePressed", {"button": "left", "clickCount": 1}),
                                ("mouseReleased", {"button": "left", "clickCount": 1}),
                            ):
                                msg_id += 1
                                await _cdp_call(
                                    sock,
                                    msg_id,
                                    "Input.dispatchMouseEvent",
                                    {"type": ev_type, "x": x, "y": y, **extra},
                                    console_errors=console_errors,
                                )

                        res = await _cdp_call(
                            ws,
                            msg_id,
                            "Runtime.evaluate",
                            {"expression": js, "returnByValue": True},
                            console_errors=console_errors,
                        )
                        outcome = res.get("result", {}).get("result", {}).get("value") or {}
                        if outcome.get("ok"):
                            if outcome.get("cdpClick"):
                                await _dispatch_real_click(ws, outcome["cdpClick"])
                            passed = True
                            if outcome.get("healed"):
                                healed_selector = outcome.get("used")
                            await asyncio.sleep(0.9 if action == "click" else 0.4)
                            break
                        switched = await _switch_to_new_tab_if_opened()
                        if not switched and (time.monotonic() - step_start) > 3.5:
                            # Probe other open tabs (handles switching back to Tab 1 after Tab 2)
                            try:
                                other_urls = [
                                    u
                                    for u in await _get_all_page_ws_urls(container_ip, cdp_port, timeout=2.0)
                                    if u != ws_url
                                ]
                                for cand_url in other_urls:
                                    try:
                                        async with websockets.connect(cand_url, max_size=None) as probe_ws:
                                            msg_id += 1
                                            p_res = await _cdp_call(
                                                probe_ws,
                                                msg_id,
                                                "Runtime.evaluate",
                                                {"expression": js, "returnByValue": True},
                                                console_errors=console_errors,
                                                timeout=4.0,
                                            )
                                            p_out = p_res.get("result", {}).get("result", {}).get("value") or {}
                                            if p_out.get("ok"):
                                                if p_out.get("cdpClick"):
                                                    await _dispatch_real_click(probe_ws, p_out["cdpClick"])
                                                passed = True
                                                if p_out.get("healed"):
                                                    healed_selector = p_out.get("used")
                                                try:
                                                    await ws.close()
                                                except Exception:
                                                    pass
                                                ws_url = cand_url
                                                ws = await websockets.connect(ws_url, max_size=None)
                                                await _init_tab(ws)
                                                await asyncio.sleep(0.9 if action == "click" else 0.4)
                                                break
                                    except Exception:
                                        continue
                            except Exception:
                                pass
                            if passed:
                                break
                        await asyncio.sleep(0.4)
                    if not passed:
                        error_msg = f"Element not found after {timeout_ms}ms (selectors={selectors})"
                else:
                    error_msg = f"Unsupported action: {action}"
            except Exception as exc:
                error_msg = str(exc)

            step_ms = int((time.monotonic() - step_start) * 1000)
            results.append(
                {
                    "step": idx + 1,
                    "description": desc,
                    "action": action,
                    "status": "passed" if passed else "failed",
                    "duration_ms": step_ms,
                    "healed_selector": healed_selector,
                    "error": error_msg or None,
                }
            )
            if on_progress:
                await on_progress(idx + 1, results, console_errors)
            if not passed:
                all_passed = False
                break
    finally:
        try:
            await ws.close()
        except Exception:
            pass

    return all_passed, results, console_errors


def export_to_playwright_ts(
    name: str, start_url: str, steps: list[dict[str, Any]], variables: dict[str, str]
) -> str:
    lines = [
        'import { test, expect } from "@playwright/test";',
        "",
        f"test({json.dumps(name)}, async ({{ page }}) => {{",
        f"  await page.goto({json.dumps(substitute_variables(start_url, variables))});",
    ]
    for step in steps:
        action = step.get("action")
        sels = step.get("selectors") or []
        primary = sels[0] if sels else "body"
        pw_loc = step.get("pw_locator") or f"page.locator({json.dumps(primary)})"
        val = substitute_variables(step.get("value") or "", variables)
        desc = step.get("description") or action
        lines.append(f"  // {desc}")
        if action == "click":
            lines.append(f"  await {pw_loc}.first().click();")
        elif action == "fill":
            lines.append(f"  await {pw_loc}.first().fill({json.dumps(val)});")
        elif action == "select":
            lines.append(f"  await {pw_loc}.first().selectOption({json.dumps(val)});")
        elif action == "check":
            method = "check" if val == "true" else "uncheck"
            lines.append(f"  await {pw_loc}.first().{method}();")
        elif action == "press":
            lines.append(f"  await {pw_loc}.first().press({json.dumps(val or 'Enter')});")
        elif action == "goto":
            lines.append(f"  await page.goto({json.dumps(val)});")
        elif action == "assert_text":
            lines.append(f"  await expect(page.locator('body')).toContainText({json.dumps(val)});")
        elif action == "scroll":
            dy = int(val) if str(val).lstrip("-").isdigit() else 500
            lines.append(f"  await page.mouse.wheel(0, {dy});")
        elif action == "wait":
            ms = int(val) if str(val).isdigit() else 1000
            lines.append(f"  await page.waitForTimeout({ms});")
    lines.append("});")
    return "\n".join(lines)


def export_to_vitest_ts(
    name: str, start_url: str, steps: list[dict[str, Any]], variables: dict[str, str]
) -> str:
    """Generates a runnable Vitest + Playwright browser test (.test.ts)."""
    lines = [
        'import { describe, it, expect, beforeAll, afterAll } from "vitest";',
        'import { chromium, type Browser, type Page } from "playwright";',
        "",
        f"describe({json.dumps(name)}, () => {{",
        "  let browser: Browser;",
        "  let page: Page;",
        "",
        "  beforeAll(async () => {",
        "    browser = await chromium.launch({ headless: true });",
        "    const context = await browser.newContext({ ignoreHTTPSErrors: true });",
        "    page = await context.newPage();",
        "  });",
        "",
        "  afterAll(async () => {",
        "    await browser?.close();",
        "  });",
        "",
        f"  it({json.dumps(f'runs {name} end-to-end')}, async () => {{",
        f"    await page.goto({json.dumps(substitute_variables(start_url, variables))});",
    ]
    for step in steps:
        action = step.get("action")
        sels = step.get("selectors") or []
        primary = sels[0] if sels else "body"
        pw_loc = step.get("pw_locator") or f"page.locator({json.dumps(primary)})"
        val = substitute_variables(step.get("value") or "", variables)
        desc = step.get("description") or action
        lines.append(f"    // {desc}")
        if action == "click":
            lines.append(f"    await {pw_loc}.first().click();")
        elif action == "fill":
            lines.append(f"    await {pw_loc}.first().fill({json.dumps(val)});")
        elif action == "select":
            lines.append(f"    await {pw_loc}.first().selectOption({json.dumps(val)});")
        elif action == "check":
            method = "check" if val == "true" else "uncheck"
            lines.append(f"    await {pw_loc}.first().{method}();")
        elif action == "press":
            lines.append(f"    await {pw_loc}.first().press({json.dumps(val or 'Enter')});")
        elif action == "goto":
            lines.append(f"    await page.goto({json.dumps(val)});")
        elif action == "assert_text":
            lines.append(
                f"    expect(await page.locator('body').innerText()).toContain({json.dumps(val)});"
            )
        elif action == "scroll":
            dy = int(val) if str(val).lstrip("-").isdigit() else 500
            lines.append(f"    await page.mouse.wheel(0, {dy});")
        elif action == "wait":
            ms = int(val) if str(val).isdigit() else 1000
            lines.append(f"    await page.waitForTimeout({ms});")
    lines.append("  }, 60_000);")
    lines.append("});")
    return "\n".join(lines)


def render_html_report(
    test_name: str,
    start_url: str,
    browser_name: str,
    status: str,
    duration_ms: int,
    created_at: str,
    step_results: list[dict[str, Any]],
    console_errors: list[str],
    playwright_code: str,
) -> str:
    badge_color = "#10b981" if status == "passed" else "#ef4444"
    rows = []
    for r in step_results:
        st = r.get("status", "failed")
        st_color = "#10b981" if st == "passed" else "#ef4444"
        err = html.escape(r.get("error") or "")
        healed = html.escape(r.get("healed_selector") or "")
        detail = f'<span style="color:#f59e0b">Self-healed: {healed}</span>' if healed else ""
        if err:
            detail += f'<div style="color:#f87171;margin-top:4px">{err}</div>'
        rows.append(
            f"<tr>"
            f"<td>#{r.get('step')}</td>"
            f"<td><code>{html.escape(str(r.get('action', '')))}</code></td>"
            f"<td>{html.escape(str(r.get('description', '')))} {detail}</td>"
            f"<td><span style='color:{st_color};font-weight:700;text-transform:uppercase'>{st}</span></td>"
            f"<td>{r.get('duration_ms', 0)} ms</td>"
            f"</tr>"
        )

    errors_html = (
        "<ul>" + "".join(f"<li><code>{html.escape(e)}</code></li>" for e in console_errors) + "</ul>"
        if console_errors
        else "<p style='color:#94a3b8'>No uncaught browser console exceptions.</p>"
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>BrowserCloud Test Report — {html.escape(test_name)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background:#020617; color:#e2e8f0; margin:0; padding:32px; }}
  .card {{ max-width:960px; margin:0 auto; background:#0f172a; border:1px solid #1e293b; border-radius:16px; padding:28px; }}
  .badge {{ display:inline-block; padding:4px 12px; border-radius:999px; background:{badge_color}; color:#fff; font-weight:700; font-size:12px; text-transform:uppercase; }}
  table {{ width:100%; border-collapse:collapse; margin-top:16px; font-size:13px; }}
  th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid #1e293b; }}
  th {{ color:#94a3b8; font-size:11px; text-transform:uppercase; }}
  pre {{ background:#020617; border:1px solid #1e293b; border-radius:10px; padding:16px; overflow-x:auto; color:#a5b4fc; font-size:12px; }}
</style>
</head>
<body>
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <div>
        <h1 style="margin:0;font-size:22px;">{html.escape(test_name)}</h1>
        <p style="margin:6px 0 0;color:#94a3b8;font-size:13px;">URL: {html.escape(start_url)} • Browser: {html.escape(browser_name)} • Duration: {duration_ms} ms • Run: {html.escape(created_at)}</p>
      </div>
      <span class="badge">{html.escape(status)}</span>
    </div>
    <h2 style="margin-top:24px;font-size:15px;">Step-by-Step Execution Report</h2>
    <table>
      <thead><tr><th>Step</th><th>Action</th><th>Description / Failure Reason</th><th>Result</th><th>Time</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
    <h2 style="margin-top:24px;font-size:15px;">Browser Console Exceptions</h2>
    {errors_html}
    <h2 style="margin-top:24px;font-size:15px;">Auto-Generated Playwright Test (.spec.ts)</h2>
    <pre>{html.escape(playwright_code)}</pre>
  </div>
</body>
</html>"""
