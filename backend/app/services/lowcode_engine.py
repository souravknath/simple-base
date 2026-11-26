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

# Injected into Chrome/Edge via CDP to record user clicks, typing, Enter keys, and selections
# with multi-selector self-healing chains (testid -> aria-label -> id -> name -> text -> css).
RECORDER_JS = r"""
(() => {
  if (window.__bcRecorderInstalled) return true;
  window.__bcRecorderInstalled = true;

  const KEY = '__bc_recorded_steps_v1';
  const loadSteps = () => {
    try { return JSON.parse(sessionStorage.getItem(KEY) || '[]'); } catch { return []; }
  };
  const saveSteps = (steps) => {
    try { sessionStorage.setItem(KEY, JSON.stringify(steps.slice(-150))); } catch {}
  };

  const buildSelectors = (el) => {
    const list = [];
    if (!el || !el.tagName) return list;
    const tag = el.tagName.toLowerCase();
    const isUnique = (sel) => {
      try { return document.querySelectorAll(sel).length === 1; } catch { return false; }
    };
    const pushIfUnique = (sel) => {
      if (sel && isUnique(sel)) list.push(sel);
    };

    const testId = el.getAttribute('data-testid') || el.getAttribute('data-test');
    if (testId) pushIfUnique(`[data-testid="${CSS.escape(testId)}"]`);
    if (el.id) pushIfUnique(`#${CSS.escape(el.id)}`);

    const href = tag === 'a' ? el.getAttribute('href') : null;
    if (href && href !== '#' && !href.startsWith('javascript:')) {
      pushIfUnique(`a[href="${CSS.escape(href)}"]`);
    }

    const aria = el.getAttribute('aria-label');
    if (aria) pushIfUnique(`${tag}[aria-label="${CSS.escape(aria)}"]`);
    const title = el.getAttribute('title');
    if (title) pushIfUnique(`${tag}[title="${CSS.escape(title)}"]`);
    const name = el.getAttribute('name');
    if (name) pushIfUnique(`${tag}[name="${CSS.escape(name)}"]`);
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) pushIfUnique(`${tag}[placeholder="${CSS.escape(placeholder)}"]`);

    const cls = typeof el.className === 'string'
      ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 3).map(c => '.' + CSS.escape(c)).join('')
      : '';
    if (cls && isUnique(`${tag}${cls}`)) {
      list.push(`${tag}${cls}`);
    } else if (list.length === 0) {
      // Build a short unique ancestor path as fallback
      const parts = [];
      let cur = el;
      for (let depth = 0; cur && cur.tagName && depth < 4; depth++) {
        let seg = cur.tagName.toLowerCase();
        if (cur.id) { parts.unshift(`#${CSS.escape(cur.id)}`); break; }
        const parent = cur.parentElement;
        if (parent) {
          const sibs = Array.from(parent.children).filter(c => c.tagName === cur.tagName);
          if (sibs.length > 1) {
            seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
          }
        }
        parts.unshift(seg);
        const candidate = parts.join(' > ');
        if (isUnique(candidate)) { list.push(candidate); break; }
        cur = parent;
      }
      if (list.length === 0 && cls) list.push(`${tag}${cls}`);
    }
    return [...new Set(list)];
  };

  const labelFor = (el) => {
    const txt = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || el.getAttribute('placeholder') || el.getAttribute('name') || el.id || el.tagName).trim();
    return txt.replace(/\s+/g, ' ').slice(0, 48);
  };

  const pushStep = (step) => {
    const steps = loadSteps();
    const prev = steps[steps.length - 1];
    if (prev && step.action === 'fill' && prev.action === 'fill' && prev.selectors[0] === step.selectors[0]) {
      steps[steps.length - 1] = step;
    } else {
      steps.push(step);
    }
    saveSteps(steps);
  };

  const fingerprintFor = (el) => {
    const r = el.getBoundingClientRect();
    const vw = Math.max(window.innerWidth || 1280, 1);
    const vh = Math.max(window.innerHeight || 800, 1);
    return {
      tag: (el.tagName || '').toLowerCase(),
      role: el.getAttribute('role') || '',
      href: el.getAttribute('href') || '',
      aria: el.getAttribute('aria-label') || '',
      title: el.getAttribute('title') || '',
      name: el.getAttribute('name') || '',
      placeholder: el.getAttribute('placeholder') || '',
      classes: typeof el.className === 'string' ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 8) : [],
      rx: Number(((r.left + r.width / 2) / vw).toFixed(3)),
      ry: Number(((r.top + r.height / 2) / vh).toFixed(3)),
    };
  };

  document.addEventListener('click', (e) => {
    const el = e.target && e.target.closest ? (e.target.closest('a,button,input,select,textarea,[role="button"],[role="menuitem"]') || e.target) : e.target;
    if (!el || !el.tagName) return;
    const lbl = labelFor(el);
    pushStep({
      action: 'click',
      description: `Click "${lbl}"`,
      selectors: buildSelectors(el),
      text: (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().slice(0, 60),
      value: '',
      fingerprint: fingerprintFor(el),
      timeout_ms: 8000,
    });
  }, true);

  document.addEventListener('change', (e) => {
    const el = e.target;
    if (!el || !['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return;
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (type === 'checkbox' || type === 'radio') return;
    const val = el.value ?? '';
    const lbl = labelFor(el);
    pushStep({
      action: 'fill',
      description: `Type "${type === 'password' ? '••••••' : val.slice(0, 30)}" into "${lbl}"`,
      selectors: buildSelectors(el),
      text: '',
      value: val,
      fingerprint: fingerprintFor(el),
      timeout_ms: 8000,
    });
  }, true);

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target && ['INPUT', 'TEXTAREA'].includes(e.target.tagName)) {
      const el = e.target;
      pushStep({
        action: 'press',
        description: `Press Enter in "${labelFor(el)}"`,
        selectors: buildSelectors(el),
        text: '',
        value: 'Enter',
        timeout_ms: 8000,
      });
    }
  }, true);

  window.__bcGetSteps = () => loadSteps();
  window.__bcClearSteps = () => { saveSteps([]); return true; };
  return true;
})()
"""


async def _get_page_ws_url(container_ip: str, cdp_port: int = 9222, timeout: float = 15.0) -> str:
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
            page_target = next(
                (t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")),
                None,
            )
            if page_target:
                ws_url = page_target["webSocketDebuggerUrl"]
                ws_url = ws_url.replace("ws://127.0.0.1:9223", f"ws://{container_ip}:{cdp_port}")
                ws_url = ws_url.replace("ws://127.0.0.1:", f"ws://{container_ip}:")
                ws_url = ws_url.replace("ws://localhost:", f"ws://{container_ip}:")
                return ws_url
        except Exception as exc:
            last_err = exc
        await asyncio.sleep(0.5)
    raise RuntimeError(f"Browser CDP at {container_ip}:{cdp_port} not ready: {last_err}")


async def _cdp_call(
    ws: Any,
    msg_id: int,
    method: str,
    params: dict[str, Any] | None = None,
    console_errors: list[str] | None = None,
) -> dict[str, Any]:
    await ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if console_errors is not None and data.get("method") == "Runtime.exceptionThrown":
            exc_text = (
                data.get("params", {})
                .get("exceptionDetails", {})
                .get("text", "Uncaught page exception")
            )
            console_errors.append(exc_text)
        if data.get("id") == msg_id:
            return data


async def inject_recorder_into_session(container_ip: str, cdp_port: int = 9222) -> None:
    ws_url = await _get_page_ws_url(container_ip, cdp_port)
    async with websockets.connect(ws_url, max_size=None) as ws:
        await _cdp_call(ws, 1, "Page.enable")
        await _cdp_call(ws, 2, "Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER_JS})
        await _cdp_call(ws, 3, "Runtime.evaluate", {"expression": RECORDER_JS, "returnByValue": True})


async def fetch_recorded_steps_from_session(
    container_ip: str, cdp_port: int = 9222, clear: bool = False
) -> list[dict[str, Any]]:
    ws_url = await _get_page_ws_url(container_ip, cdp_port)
    async with websockets.connect(ws_url, max_size=None) as ws:
        expr = "window.__bcGetSteps ? window.__bcGetSteps() : []"
        res = await _cdp_call(ws, 1, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
        steps = res.get("result", {}).get("result", {}).get("value") or []
        if clear:
            await _cdp_call(
                ws, 2, "Runtime.evaluate", {"expression": "window.__bcClearSteps && window.__bcClearSteps()"}
            )
        return steps if isinstance(steps, list) else []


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
    Replays recorded/Playwright steps over CDP with smart timeouts, self-healing selectors,
    per-step timing, and page exception tracking.
    Optionally calls async on_progress(current_step_index, results, console_errors) live.
    Returns (all_passed, step_results, console_errors).
    """
    ws_url = await _get_page_ws_url(container_ip, cdp_port)
    results: list[dict[str, Any]] = []
    console_errors: list[str] = []
    all_passed = True
    msg_id = 10

    async with websockets.connect(ws_url, max_size=None) as ws:
        await _cdp_call(ws, 1, "Page.enable", console_errors=console_errors)
        await _cdp_call(ws, 2, "Runtime.enable", console_errors=console_errors)
        resolved_start = substitute_variables(start_url, variables)
        await _cdp_call(ws, 3, "Page.navigate", {"url": resolved_start}, console_errors=console_errors)
        await asyncio.sleep(2.0)

        for idx, raw_step in enumerate(steps):
            if on_progress:
                await on_progress(idx + 1, results, console_errors)
            step_start = time.monotonic()
            action = raw_step.get("action", "click")
            desc = raw_step.get("description") or f"Step {idx + 1}: {action}"
            selectors = raw_step.get("selectors") or []
            fallback_text = substitute_variables(raw_step.get("text") or "", variables)
            fingerprint = raw_step.get("fingerprint") or {}
            value = substitute_variables(raw_step.get("value") or "", variables)
            timeout_ms = int(raw_step.get("timeout_ms") or 8000)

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
                elif action in {"click", "fill", "press"}:
                    deadline = asyncio.get_running_loop().time() + (timeout_ms / 1000.0)
                    while asyncio.get_running_loop().time() < deadline:
                        msg_id += 1
                        js = f"""
                        (() => {{
                          const sels = {json.dumps(selectors)};
                          const fallbackText = {json.dumps(fallback_text)};
                          const action = {json.dumps(action)};
                          const val = {json.dumps(value)};
                          const isVisible = (node) => {{
                            if (!node) return false;
                            const r = node.getBoundingClientRect();
                            return r.width > 0 && r.height > 0 && getComputedStyle(node).visibility !== 'hidden';
                          }};
                          const matchesText = (node, txt) => {{
                            if (!txt) return false;
                            const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
                            const target = norm(txt);
                            const own = norm(node.innerText || node.getAttribute('aria-label') || node.getAttribute('title') || '');
                            return own === target || own.includes(target);
                          }};
                          let el = null;
                          let used = null;
                          for (let i = 0; i < sels.length; i++) {{
                            try {{
                              const all = Array.from(document.querySelectorAll(sels[i])).filter(isVisible);
                              if (all.length === 1) {{
                                el = all[0]; used = sels[i]; break;
                              }} else if (all.length > 1) {{
                                const byTxt = fallbackText ? all.find(n => matchesText(n, fallbackText)) : null;
                                if (byTxt) {{ el = byTxt; used = sels[i] + ' [text]'; break; }}
                              }}
                            }} catch {{}}
                          }}
                          if (!el && (fallbackText || Object.keys({json.dumps(fingerprint)}).length > 0)) {{
                            const fp = {json.dumps(fingerprint)};
                            const vw = Math.max(window.innerWidth || 1280, 1);
                            const vh = Math.max(window.innerHeight || 800, 1);
                            const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
                            const targetTxt = norm(fallbackText);
                            const candidates = Array.from(document.querySelectorAll('a,button,input,select,textarea,[role="button"],[role="menuitem"],li')).filter(isVisible);
                            let best = null;
                            let bestScore = 0;
                            for (const c of candidates) {{
                              let score = 0;
                              const ownTxt = norm(c.innerText || c.getAttribute('aria-label') || c.getAttribute('title') || '');
                              if (targetTxt) {{
                                if (ownTxt === targetTxt) score += 0.45;
                                else if (ownTxt.includes(targetTxt) || targetTxt.includes(ownTxt)) score += 0.28;
                              }}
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
                                const dist = Math.min(1, Math.hypot(dx, dy));
                                score += (1 - dist) * 0.10;
                              }}
                              if (score > bestScore) {{ bestScore = score; best = c; }}
                            }}
                            if (best && bestScore >= 0.48) {{
                              el = best;
                              used = 'AI-Heal (' + Math.round(Math.min(1, bestScore) * 100) + '% match)';
                            }}
                          }}
                          if (!el) return {{ ok: false }};
                          el.scrollIntoView({{ block: 'center', behavior: 'instant' }});
                          if (action === 'click') {{
                            el.click();
                          }} else if (action === 'fill') {{
                            el.focus();
                            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set
                              || Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                            if (nativeSetter && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {{
                              nativeSetter.call(el, val);
                            }} else {{
                              el.value = val;
                            }}
                            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                          }} else if (action === 'press') {{
                            el.focus();
                            el.dispatchEvent(new KeyboardEvent('keydown', {{ key: val || 'Enter', bubbles: true }}));
                            if (el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
                          }}
                          return {{ ok: true, used, healed: sels.length > 0 && used !== sels[0] }};
                        }})()
                        """
                        res = await _cdp_call(
                            ws,
                            msg_id,
                            "Runtime.evaluate",
                            {"expression": js, "returnByValue": True},
                            console_errors=console_errors,
                        )
                        outcome = res.get("result", {}).get("result", {}).get("value") or {}
                        if outcome.get("ok"):
                            passed = True
                            if outcome.get("healed"):
                                healed_selector = outcome.get("used")
                            await asyncio.sleep(0.9 if action == "click" else 0.4)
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
        val = substitute_variables(step.get("value") or "", variables)
        desc = step.get("description") or action
        lines.append(f"  // {desc}")
        if action == "click":
            lines.append(f"  await page.locator({json.dumps(primary)}).first().click();")
        elif action == "fill":
            lines.append(f"  await page.locator({json.dumps(primary)}).first().fill({json.dumps(val)});")
        elif action == "press":
            lines.append(f"  await page.locator({json.dumps(primary)}).first().press({json.dumps(val or 'Enter')});")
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
