"""Profils broker. JustMarkets : serveurs « JustMarkets-Live / -Demo », symboles nus (EURUSD) sur Standard/Pro/Raw/Zero
et suffixe « c » sur les comptes Standard Cent (EURUSDc). La detection ne modifie aucun reglage : elle sert au diagnostic."""
from __future__ import annotations

import re
from collections import Counter


def detect_broker(account: dict, symbol_names: list[str]) -> dict:
    server = (account.get("server") or "")
    low = server.lower().replace(" ", "")
    suffixes = Counter()
    for n in symbol_names:
        m = re.fullmatch(r"[A-Za-z]{6}([A-Za-z#._!]{1,3})", n)
        if m:
            suffixes[m.group(1)] += 1
    suffix = suffixes.most_common(1)[0][0] if suffixes else ""
    if "justmarkets" in low:
        kind = "Standard Cent" if suffix.lower() == "c" else "Standard / Pro / Raw / Zero"
        return {"name": "JustMarkets", "server": server, "demo": "demo" in low, "account_kind": kind, "suffix": suffix,
                "note": "Heure serveur JustMarkets = GMT+2 (GMT+3 en été) : gérée automatiquement par calibration des ticks."}
    return {"name": "Autre broker", "server": server, "demo": "demo" in low, "account_kind": "inconnu", "suffix": suffix, "note": ""}
