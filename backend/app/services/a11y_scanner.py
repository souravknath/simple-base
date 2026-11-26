import json
import logging
from typing import Any

import httpx
import websockets

logger = logging.getLogger(__name__)

# Fast, zero-CDN WCAG 2.1 AA DOM audit script executed via Chrome DevTools Protocol
A11Y_AUDIT_JS = r"""
(() => {
  const issues = [];
  const push = (id, impact, rule, selector, detail) => {
    if (issues.length < 100) issues.push({ id, impact, rule, selector, detail });
  };
  const sel = (el) => {
    if (!el) return 'document';
    if (el.id) return '#' + el.id;
    const cls = (typeof el.className === 'string' ? el.className.trim().split(/\s+/).slice(0,2).join('.') : '');
    return el.tagName.toLowerCase() + (cls ? '.' + cls : '');
  };

  if (!document.documentElement.getAttribute('lang')) {
    push('html-has-lang', 'serious', 'WCAG 3.1.1', 'html', '<html> element is missing a lang attribute.');
  }
  if (!document.title || !document.title.trim()) {
    push('document-title', 'serious', 'WCAG 2.4.2', 'head > title', 'Page is missing a non-empty <title>.');
  }

  document.querySelectorAll('img').forEach((img) => {
    const alt = img.getAttribute('alt');
    const role = img.getAttribute('role');
    if (alt === null && role !== 'presentation' && role !== 'none') {
      push('image-alt', 'critical', 'WCAG 1.1.1', sel(img), 'Image is missing an alt attribute.');
    }
  });

  document.querySelectorAll('a[href]').forEach((a) => {
    const text = (a.innerText || a.getAttribute('aria-label') || a.getAttribute('title') || '').trim();
    const imgAlt = a.querySelector('img[alt]:not([alt=""])');
    if (!text && !imgAlt) {
      push('link-name', 'serious', 'WCAG 2.4.4', sel(a), 'Link has no discernible text or aria-label.');
    }
  });

  document.querySelectorAll('button').forEach((btn) => {
    const text = (btn.innerText || btn.getAttribute('aria-label') || btn.getAttribute('title') || '').trim();
    if (!text) {
      push('button-name', 'critical', 'WCAG 4.1.2', sel(btn), 'Button has no accessible name.');
    }
  });

  document.querySelectorAll('input:not([type="hidden"]):not([type="submit"]):not([type="button"]), select, textarea').forEach((el) => {
    const id = el.id;
    const hasLabel = (id && document.querySelector(`label[for="${CSS.escape(id)}"]`)) ||
                     el.closest('label') ||
                     el.getAttribute('aria-label') ||
                     el.getAttribute('aria-labelledby');
    if (!hasLabel) {
      push('label', 'critical', 'WCAG 1.3.1', sel(el), 'Form control is missing an associated <label> or aria-label.');
    }
  });

  const h1s = document.querySelectorAll('h1');
  if (h1s.length === 0) {
    push('page-has-heading-one', 'moderate', 'WCAG 1.3.1', 'body', 'Page should contain at least one <h1> heading.');
  }
  let prevLevel = 0;
  document.querySelectorAll('h1,h2,h3,h4,h5,h6').forEach((h) => {
    const lvl = parseInt(h.tagName.substring(1), 10);
    if (prevLevel > 0 && lvl > prevLevel + 1) {
      push('heading-order', 'moderate', 'WCAG 1.3.1', sel(h), `Heading level skipped from h${prevLevel} to h${lvl}.`);
    }
    prevLevel = lvl;
  });

  const weights = { critical: 12, serious: 7, moderate: 3 };
  const penalty = issues.reduce((acc, i) => acc + (weights[i.impact] || 2), 0);
  const score = Math.max(0, 100 - Math.min(100, penalty));
  return { url: location.href, score, total_issues: issues.length, issues };
})()
"""


async def run_cdp_accessibility_audit(container_ip: str, cdp_port: int = 9222) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=6.0) as client:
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
    if not page_target:
        raise RuntimeError("No inspectable browser page target found via CDP")

    ws_url = page_target["webSocketDebuggerUrl"]
    ws_url = ws_url.replace("ws://127.0.0.1:9223", f"ws://{container_ip}:{cdp_port}")
    ws_url = ws_url.replace("ws://127.0.0.1:", f"ws://{container_ip}:")
    ws_url = ws_url.replace("ws://localhost:", f"ws://{container_ip}:")

    async with websockets.connect(ws_url, max_size=None) as ws:
        await ws.send(
            json.dumps(
                {
                    "id": 1,
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": A11Y_AUDIT_JS,
                        "returnByValue": True,
                    },
                }
            )
        )
        while True:
            raw = await ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == 1:
                value = msg.get("result", {}).get("result", {}).get("value")
                if not isinstance(value, dict):
                    raise RuntimeError(f"Unexpected CDP audit response: {msg}")
                return value
