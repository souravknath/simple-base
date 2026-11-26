import copy
from typing import Any


def generate_edge_case_suggestions(
    test_name: str, start_url: str, steps: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """
    Analyzes recorded user steps in real time and generates concrete, runnable
    QA edge-case test variants (empty required fields, invalid formats,
    boundary overflow, XSS/SQLi sanitization, negative auth, and double-submit).
    """
    if not steps:
        return []

    suggestions: list[dict[str, Any]] = []
    fill_indices = [i for i, s in enumerate(steps) if s.get("action") == "fill"]
    click_indices = [i for i, s in enumerate(steps) if s.get("action") == "click"]

    def _field_hint(step: dict[str, Any]) -> str:
        fp = step.get("fingerprint") or {}
        parts = [
            step.get("description", ""),
            fp.get("name", ""),
            fp.get("placeholder", ""),
            fp.get("aria", ""),
            " ".join(step.get("selectors") or []),
        ]
        return " ".join(parts).lower()

    # 1. Empty Required Fields (Validation)
    if fill_indices:
        empty_steps = copy.deepcopy(steps)
        first_fill = fill_indices[0]
        empty_steps[first_fill]["value"] = ""
        empty_steps[first_fill]["description"] = f"[Edge] Leave field empty ({empty_steps[first_fill].get('description', 'input')})"
        suggestions.append(
            {
                "id": "empty-required",
                "title": f"{test_name} — Empty Required Field",
                "category": "Validation",
                "severity": "high",
                "reason": "Verifies form blocks submission and displays a clear validation message when required input is blank.",
                "start_url": start_url,
                "steps": empty_steps,
            }
        )

    # 2. Invalid Format (Email / Phone / Username)
    for idx in fill_indices:
        hint = _field_hint(steps[idx])
        if any(k in hint for k in ("email", "mail", "user", "login", "eth-f-1")):
            bad_email_steps = copy.deepcopy(steps)
            bad_email_steps[idx]["value"] = "invalid-email@@broken..com"
            bad_email_steps[idx]["description"] = '[Edge] Enter malformed email "invalid-email@@broken..com"'
            suggestions.append(
                {
                    "id": f"invalid-email-{idx}",
                    "title": f"{test_name} — Invalid Email / Login Format",
                    "category": "Validation",
                    "severity": "high",
                    "reason": "Checks that malformed email/username input is rejected cleanly without 500 server errors.",
                    "start_url": start_url,
                    "steps": bad_email_steps,
                }
            )
            break

    # 3. Negative Authentication (Wrong Password)
    for idx in fill_indices:
        hint = _field_hint(steps[idx])
        desc = (steps[idx].get("description") or "").lower()
        if any(k in hint for k in ("pass", "pwd", "secret", "eth-f-2")) or "••••" in desc:
            bad_pwd_steps = copy.deepcopy(steps)
            bad_pwd_steps[idx]["value"] = "WrongPassword!999"
            bad_pwd_steps[idx]["description"] = '[Edge] Enter incorrect password "WrongPassword!999"'
            suggestions.append(
                {
                    "id": f"wrong-password-{idx}",
                    "title": f"{test_name} — Invalid Password (Negative Auth)",
                    "category": "Auth",
                    "severity": "high",
                    "reason": "Ensures invalid credentials are denied and an authentication error is shown instead of granting access.",
                    "start_url": start_url,
                    "steps": bad_pwd_steps,
                }
            )
            break

    # 4. Security / XSS & Special Characters Injection
    if fill_indices:
        xss_steps = copy.deepcopy(steps)
        target_idx = fill_indices[0]
        xss_payload = "O'Brien <script>alert(1)</script> \"test\""
        xss_steps[target_idx]["value"] = xss_payload
        xss_steps[target_idx]["description"] = "[Edge] Inject special chars & XSS payload"
        suggestions.append(
            {
                "id": "xss-special-chars",
                "title": f"{test_name} — Special Characters & XSS Sanitization",
                "category": "Security / XSS",
                "severity": "high",
                "reason": "Tests input escaping for quotes, angle brackets, and script tags to prevent XSS or SQL syntax errors.",
                "start_url": start_url,
                "steps": xss_steps,
            }
        )

    # 5. Boundary Overflow (256-char string)
    if fill_indices:
        long_steps = copy.deepcopy(steps)
        target_idx = fill_indices[0]
        long_steps[target_idx]["value"] = "A" * 256
        long_steps[target_idx]["description"] = "[Edge] Enter 256-character boundary overflow string"
        suggestions.append(
            {
                "id": "boundary-overflow",
                "title": f"{test_name} — Max Length / 256-Char Boundary",
                "category": "Boundary",
                "severity": "medium",
                "reason": "Verifies UI layout and backend database column limits gracefully handle oversized text input.",
                "start_url": start_url,
                "steps": long_steps,
            }
        )

    # 6. Double-Click / Rapid Submit Resilience
    if click_indices:
        last_click = click_indices[-1]
        double_steps = copy.deepcopy(steps)
        dup_click = copy.deepcopy(double_steps[last_click])
        dup_click["description"] = f"[Edge] Rapid double-click ({dup_click.get('description', 'button')})"
        double_steps.insert(last_click + 1, dup_click)
        suggestions.append(
            {
                "id": "double-submit",
                "title": f"{test_name} — Rapid Double-Click Resilience",
                "category": "Resilience",
                "severity": "medium",
                "reason": "Detects duplicate record creation or race-condition errors when a user clicks an action button twice.",
                "start_url": start_url,
                "steps": double_steps,
            }
        )

    return suggestions
