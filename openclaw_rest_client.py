"""Minimal OpenClaw REST client (sync, stdlib-only).

Usage:
    client = OpenClawClient(gateway_url, token)
    session = client.create_session(name="pocexample")  # optional
    client.send_message(session_id, payload)
"""
from __future__ import annotations

import json
import urllib.request
import urllib.error
from typing import Optional, Dict, Any


class OpenClawClient:
    def __init__(self, gateway_url: str = "http://127.0.0.1:18789", token: Optional[str] = None):
        self.gateway_url = gateway_url.rstrip("/")
        self.token = token

    def _request(self, path: str, method: str = "GET", data: Optional[Dict] = None) -> Dict[str, Any]:
        url = f"{self.gateway_url}{path}"
        body = None
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode(errors="ignore")
                try:
                    return {"status": resp.status, "body": json.loads(raw)}
                except Exception:
                    return {"status": resp.status, "body": raw}
        except urllib.error.HTTPError as he:
            try:
                err = he.read().decode(errors="ignore")
            except Exception:
                err = str(he)
            return {"status": he.code, "body": err}
        except Exception as exc:
            return {"status": 0, "body": str(exc)}

    def create_session(self, name: str = "poc_session") -> Optional[str]:
        """Create a session and return its id if the gateway supports it."""
        path = "/api/v1/sessions"
        payload = {"name": name}
        res = self._request(path, method="POST", data=payload)
        body = res.get("body")
        if isinstance(body, dict):
            # Try common fields
            return body.get("id") or body.get("sessionId") or body.get("session_id")
        return None

    def send_message(self, session_id: str, message: Dict[str, Any]) -> Dict[str, Any]:
        """Send a structured JSON message to a session.

        POST /api/v1/sessions/{sessionId}/messages
        """
        path = f"/api/v1/sessions/{session_id}/messages"
        payload = {"type": "message", "payload": message}
        return self._request(path, method="POST", data=payload)

    def get_session(self, session_id: str) -> Dict[str, Any]:
        path = f"/api/v1/sessions/{session_id}"
        return self._request(path, method="GET")
