"""
site_data.py — read-only access to the data behind the site.

Shared by the gameweek preview and review tools. Uses the same public (anon)
key as the web pages, read straight out of players.html so there is only one
copy to maintain. It never touches .env or the service key.
"""

import base64
import json
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PAGE_SIZE = 1000


class CheckFailed(Exception):
    """The data isn't fit to publish. `retry` = it may just not be ready yet."""

    def __init__(self, message: str, retry: bool = False):
        super().__init__(message)
        self.retry = retry


def _page_const(html: str, name: str) -> str:
    m = re.search(rf"const {name}\s*=\s*'([^']+)'", html)
    if not m:
        raise RuntimeError(f"{name} not found in players.html")
    return m[1]


def _key_role(key: str) -> str:
    payload = key.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload)).get("role", "")


class Site:
    def __init__(self):
        html = (ROOT / "players.html").read_text(encoding="utf-8")
        self.url = _page_const(html, "SUPABASE_URL")
        self.season = _page_const(html, "SEASON")
        key = _page_const(html, "SUPABASE_KEY")
        if _key_role(key) != "anon":
            raise RuntimeError("The key in players.html is not the public one. Stopping.")
        self._http = requests.Session()
        self._http.headers.update({"apikey": key, "Authorization": f"Bearer {key}"})

    def rows(self, table: str, select: str, order: str, **filters) -> list[dict]:
        """Every matching row for this season, paged in a stable order."""
        params = {"season": f"eq.{self.season}", "select": select, "order": order, **filters}
        out: list[dict] = []
        while True:
            r = self._http.get(f"{self.url}/rest/v1/{table}", timeout=30,
                               params={**params, "limit": PAGE_SIZE, "offset": len(out)})
            r.raise_for_status()
            batch = r.json()
            out += batch
            if len(batch) < PAGE_SIZE:
                return out
