"""Generation des signaux : analyse multi-timeframe -> setup -> Entry/SL/TP -> score -> validation."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import pandas as pd

from . import confluence_engine as ce
from . import price_action as pa
from . import smart_money as smc
from . import technical_analysis as ta
from .config import Settings
from .models import SymbolSpec, Signal, Status
from .risk_engine import rr_ratio, round_to_tick, validate_levels

log = logging.getLogger("fsi.signal")

# Fenetres maximales par timeframe (performance + pas de dependance a un historique infini)
WINDOW = {"M1": 300, "M5": 600, "M15": 600, "M30": 400, "H1": 400, "H4": 300, "D1": 250}
MIN_BARS = {"M5": 150, "M15": 150, "M30": 100, "H1": 100, "H4": 80, "D1": 60}


@dataclass
class Analysis:
    signal: Optional[Signal] = None
    best_score: float = 0.0
    best_direction: str = ""
    reasons: list = field(default_factory=list)
    market_state: str = ""


class TFData:
    """Bougies cloturees + indicateurs + structure pour un timeframe."""

    def __init__(self, df: pd.DataFrame):
        self.df = df.reset_index(drop=True)
        self.ind = ta.add_indicators(self.df)
        self.atr = float(self.ind["atr"].iloc[-1])
        self.swings = pa.find_swings(self.df, 3, 3)
        self.struct = pa.market_structure(self.swings)
        self.events = smc.structure_events(self.df, self.swings)

    @property
    def trend(self) -> int:
        """Tendance structurelle confirmee par la position vs EMA50 (evite les faux signaux en range)."""
        s = self.struct["trend"]
        last = self.ind.iloc[-1]
        if s == 1 and last["close"] >= last["ema50"]:
            return 1
        if s == -1 and last["close"] <= last["ema50"]:
            return -1
        if s == 0:
            if last["ema20"] > last["ema50"] > last["ema100"] and last["close"] > last["ema50"]:
                return 1
            if last["ema20"] < last["ema50"] < last["ema100"] and last["close"] < last["ema50"]:
                return -1
        return 0


def _recent_event(td: TFData, d: int, bars: int) -> bool:
    n = len(td.df)
    return any(e.direction == d and n - 1 - e.idx <= bars for e in td.events)


class SignalAnalyzer:
    def __init__(self, settings: Settings):
        self.s = settings
        self._cache: dict = {}  # (symbole, tf) -> (cle, TFData) : on ne recalcule un timeframe que lorsqu'une nouvelle bougie cloture

    def _tfdata(self, symbol: str, tf: str, df: pd.DataFrame) -> "TFData":
        key = (str(df["time"].iloc[-1]), len(df), float(df["close"].iloc[-1]))
        hit = self._cache.get((symbol, tf))
        if hit and hit[0] == key:
            return hit[1]
        td = TFData(df)
        self._cache[(symbol, tf)] = (key, td)
        return td

    def analyze(self, spec: SymbolSpec, frames: dict, bid: float, ask: float, now_server: datetime,
                created_bar: Optional[datetime] = None) -> Analysis:
        res = Analysis()
        for tf, mn in MIN_BARS.items():
            if tf not in frames or len(frames[tf]) < mn:
                res.reasons.append(f"historique {tf} insuffisant")
                return res
        try:
            T = {tf: self._tfdata(spec.name, tf, frames[tf].tail(WINDOW[tf])) for tf in MIN_BARS}
        except Exception as e:  # noqa: BLE001 - une paire defaillante ne doit pas bloquer le cycle
            res.reasons.append(f"erreur calcul: {e}")
            log.exception("analyse %s", spec.name)
            return res
        spread_price = max(ask - bid, 0.0)
        m15 = T["M15"]
        if m15.atr <= 0 or np.isnan(m15.atr):
            res.reasons.append("ATR indisponible")
            return res
        mkt = ta.classify_market(m15.ind)
        res.market_state = mkt["state"]
        spread_ratio = spread_price / m15.atr
        if spread_ratio > self.s.max_spread_atr_ratio:
            res.reasons.append(f"spread excessif ({spread_ratio:.2f} ATR)")
            return res
        if mkt["state"] in ("LOW_VOL", "VOLATILE"):
            res.reasons.append(f"conditions defavorables ({mkt['state']})")
            return res
        candidates = []
        for d in (1, -1):
            c = self._build(d, spec, T, frames, bid, ask, spread_price, spread_ratio, mkt, now_server, created_bar, res)
            if c:
                candidates.append(c)
        if not candidates:
            return res
        best = max(candidates, key=lambda x: x.score)
        res.best_score, res.best_direction = best.score, best.direction
        if best.score >= self.s.publish_threshold:
            res.signal = best
        else:
            res.reasons.append(f"score {best.score} < seuil {self.s.publish_threshold}")
        return res

    # ------------------------------------------------------------------
    def _build(self, d, spec, T, frames, bid, ask, spread_price, spread_ratio, mkt, now_server, created_bar, res) -> Optional[Signal]:
        name = "BUY" if d > 0 else "SELL"
        m5, m15, m30, h1, h4, d1 = T["M5"], T["M15"], T["M30"], T["H1"], T["H4"], T["D1"]
        trend = {"D1": d1.trend, "H4": h4.trend, "H1": h1.trend, "M30": m30.trend, "M15": m15.trend}
        # Filtres durs : jamais contre la tendance H4/H1
        if trend["H4"] == -d or trend["H1"] == -d or (trend["H1"] == 0 and trend["H4"] != d):
            res.reasons.append(f"{name}: tendance HTF non alignee")
            return None
        price = ask if d > 0 else bid
        atr15 = m15.atr
        # --- zones candidates (M15 + M30) alignees
        zones: list[tuple[smc.Zone, str]] = []
        for tf, td in (("M15", m15), ("M30", m30)):
            for z in smc.order_blocks(td.df, td.events, td.atr) + smc.fair_value_gaps(td.df, td.atr):
                if z.direction == d:
                    zones.append((z, tf))
        pdz = smc.premium_discount(m30.swings, price)
        usable = []
        for z, tf in zones:
            inside = z.low - 1e-12 <= price <= z.high + 1e-12
            dist = (price - z.high) if d > 0 else (z.low - price)  # >0 : zone encore a atteindre
            if inside or (0 < dist <= 1.5 * atr15):  # entree sur zone : l'ordre theorique attend le retour du prix
                usable.append((z, tf, inside, dist))
        if not usable:
            res.reasons.append(f"{name}: aucune zone OB/FVG exploitable proche du prix")
            return None
        # Zone retenue : OB prioritaire, puis la moins touchee, puis la plus proche
        usable.sort(key=lambda u: (u[0].kind != "OB", u[0].touches, max(u[3], 0)))
        z, ztf, inside, _ = usable[0]
        # chevauchement OB + FVG
        ob = any(u[0].kind == "OB" for u in usable)
        fvg = any(u[0].kind == "FVG" for u in usable)
        overlap = any(a[0].kind == "OB" and b[0].kind == "FVG" and a[0].low <= b[0].high and b[0].low <= a[0].high
                      for a in usable for b in usable)
        # --- confirmation M5 (bougies cloturees)
        pat5 = pa.candle_patterns(m5.df, m5.atr, 3)
        pats15 = pa.candle_patterns(m15.df, m15.atr, 2)
        key = "bull" if d > 0 else "bear"
        m5_shift = _recent_event(m5, d, 24)
        pin = any(p[0] == "pin_bar" for p in pat5[key] + pats15[key])
        eng = any(p[0] == "engulfing" for p in pat5[key] + pats15[key])
        rej = bool(pat5[key] or pats15[key])
        confirmed = inside and (pin or eng or rej or m5_shift)
        # --- niveaux
        sw_sweep = smc.liquidity_sweep(m15.df, m15.swings)
        sweep_aligned = sw_sweep == d
        recent_extreme = float(m15.df["low"].tail(12).min() if d > 0 else m15.df["high"].tail(12).max())
        buf = 0.25 * atr15 + spread_price
        if confirmed:
            entry_type, entry = "MARKET", price
        elif inside:
            entry_type = "CONDITIONAL"
            ref = float(m5.df["high"].tail(3).max() if d > 0 else m5.df["low"].tail(3).min())
            entry = ref + spread_price if d > 0 else ref
        else:
            entry_type = "ZONE"
            entry = z.mid + (spread_price if d > 0 else 0.0) if z.kind == "OB" else (z.high if d > 0 else z.low) + (spread_price if d > 0 else 0.0)
        if d > 0:
            base = min(z.low, recent_extreme) if sweep_aligned else z.low
            sl = base - buf
        else:
            base = max(z.high, recent_extreme) if sweep_aligned else z.high
            sl = base + buf
        if abs(entry - sl) < 0.8 * atr15:  # SL jamais plus serre que 0.8 ATR M15
            sl = entry - 0.8 * atr15 if d > 0 else entry + 0.8 * atr15
        # --- cibles : liquidite + S/R (H1/M30/M15) dans le sens du trade
        sr_levels = []
        for td, w in ((h1, 3), (m30, 2), (m15, 1)):
            for lv in pa.support_resistance(td.swings, td.atr):
                sr_levels.append({**lv, "w": w})
        liq = smc.liquidity_pools(m15.swings + h1.swings, atr15)
        targets = []
        for p in ([x["price"] for x in (liq["bsl"] + liq["equal_highs"])] if d > 0 else [x["price"] for x in (liq["ssl"] + liq["equal_lows"])]):
            targets.append(p)
        targets += [lv["price"] for lv in sr_levels if lv["touches"] >= 2]
        if d > 0:
            targets = sorted({round(t, spec.digits) for t in targets if t > entry + 0.5 * abs(entry - sl)})
        else:
            targets = sorted({round(t, spec.digits) for t in targets if t < entry - 0.5 * abs(entry - sl)}, reverse=True)
        risk = abs(entry - sl)
        main = next((t for t in targets if abs(t - entry) / risk >= self.s.min_rr), None)
        if main is None or abs(main - entry) / risk > 6.5:
            res.reasons.append(f"{name}: aucune cible de liquidite avec R/R >= {self.s.min_rr}")
            return None
        tps = [t for t in targets if abs(t - entry) / risk >= 1.0 and (t < main if d > 0 else t > main)][:1] + [main]
        entry, sl, main = (round_to_tick(x, spec) for x in (entry, sl, main))
        tps = [round_to_tick(t, spec) for t in tps]
        spread_pts = spread_price / spec.point if spec.point else 0.0
        ok, why = validate_levels(name, entry, sl, main, spec, spread_pts, atr15, self.s.min_rr)
        if not ok:
            res.reasons.append(f"{name}: {why}")
            return None
        rr = rr_ratio(name, entry, sl, main)
        # blocage : S/R fort oppose entre entree et 1.5R
        lim = entry + d * 1.5 * abs(entry - sl)
        blocked = any(lv["w"] >= 2 and lv["touches"] >= 3 and min(entry, lim) < lv["price"] < max(entry, lim) for lv in sr_levels)
        near = [lv for lv in sr_levels if abs(lv["price"] - (z.low if d > 0 else z.high)) <= 0.4 * atr15 and lv["price"] < entry + 1e-12 * d]
        sr_touch = max([lv["touches"] for lv in near] + [0])
        patterns = pa.chart_patterns(m15.swings, m15.df, atr15) + pa.chart_patterns(h1.swings, h1.df, h1.atr)
        pat_ok = any(p["bias"] == d for p in patterns)
        br = pa.breakout_retest(m15.df, [lv for lv in sr_levels if lv["w"] >= 1][:8], atr15)
        last15, prev15 = m15.ind.iloc[-1], m15.ind.iloc[-2]
        rsi_turn = (last15["rsi"] - prev15["rsi"]) * d > 0
        facts = {
            "trend": trend,
            "ema_stack_h1": 1 if (h1.ind.iloc[-1]["ema20"] > h1.ind.iloc[-1]["ema50"] > h1.ind.iloc[-1]["ema200"]) else
                            -1 if (h1.ind.iloc[-1]["ema20"] < h1.ind.iloc[-1]["ema50"] < h1.ind.iloc[-1]["ema200"]) else 0,
            "m15_aligned": trend["M15"] == d or _recent_event(m15, d, 30),
            "m5_shift": m5_shift,
            "pullback": (pdz["zone"] == "DISCOUNT" and d > 0) or (pdz["zone"] == "PREMIUM" and d < 0),
            "sweep": bool(sweep_aligned),
            "target_liquidity": bool(targets),
            "target_equal": any(abs(x["price"] - main) <= 0.1 * atr15 for x in (liq["equal_highs"] if d > 0 else liq["equal_lows"])),
            "zone_touches": int(z.touches),
            "second_zone": 1.0 if (ob and fvg) else 0.0,
            "inducement": smc.inducement(m15.df, d),
            "ob": z.kind == "OB",
            "fvg": fvg,
            "ob_fvg_overlap": overlap,
            "sr_touches": sr_touch,
            "sr_blocked": blocked,
            "pa": {"pin": pin, "engulf": eng, "rejection": rej, "retest": 1.0 if br["retest"] == d else 0.0,
                   "fakeout": 1.0 if br["fakeout"] == d else 0.0, "pattern": pat_ok},
            "momentum": {"rsi": float(last15["rsi"]), "rsi_turn": bool(rsi_turn), "macd_hist": float(last15["macd_hist"]),
                         "macd_slope": float(last15["macd_hist"] - prev15["macd_hist"]), "adx": float(last15["adx"]),
                         "pdi": float(last15["pdi"]), "mdi": float(last15["mdi"])},
            "market_state": mkt["state"],
            "spread_ratio": spread_ratio,
            "confirmed": confirmed,
            "sl_atr": abs(entry - sl) / atr15,
            "zone_position": (pdz["zone"] == "DISCOUNT" and d > 0) or (pdz["zone"] == "PREMIUM" and d < 0),
            "rr": rr,
        }
        sc = ce.score_setup(facts, d)
        for k in ("sweep", "target_liquidity", "target_equal", "inducement", "ob", "fvg", "ob_fvg_overlap", "sr_blocked", "confirmed", "m5_shift", "m15_aligned", "pullback"):
            facts[k] = bool(facts[k])
        strategies = ["Smart Money Concepts"] + (["Price Action"] if (confirmed or br["retest"] == d or br["fakeout"] == d) else []) \
            + (["Figures chartistes"] if pat_ok else []) + ["Indicateurs techniques"]
        why_txt = self._rationale(name, trend, z, ztf, sweep_aligned, pin, eng, m5_shift, mkt, rr, sc, entry_type, patterns, d)
        now_utc = datetime.now(timezone.utc)
        sig = Signal(
            id=f"{spec.pair}-{now_utc.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}",
            symbol=spec.name, direction=name, entry_type=entry_type, entry=entry, sl=sl, tp=main, tps=tps,
            rr=round(rr, 2), score=sc["total"], timeframes=["D1", "H4", "H1", "M30", "M15", "M5"],
            strategies=strategies, rationale=why_txt,
            invalidation=(f"Cloture {'sous' if d > 0 else 'au-dessus de'} {sl:.{spec.digits}f} (niveau de Stop Loss / invalidation de la zone {z.kind} {ztf}). "
                          f"Signal invalide si le TP est atteint avant l'entree, ou expire apres {self.s.pending_expiry_hours:g} h sans execution."),
            status=Status.PENDING.value,
            created_at=now_utc.strftime("%Y-%m-%dT%H:%M:%S"),
            created_bar=(created_bar or now_server).strftime("%Y-%m-%dT%H:%M:%S"),
            expires_at=(now_server + timedelta(hours=self.s.pending_expiry_hours)).strftime("%Y-%m-%dT%H:%M:%S"),
            spread_points=round(spread_price / spec.point, 1) if spec.point else 0.0,
            point=spec.point, digits=spec.digits, chart_tf=self.s.chart_timeframe,
            analysis={"score": sc, "facts": facts, "market": mkt,
                      "zone": {"kind": z.kind, "tf": ztf, "low": z.low, "high": z.high, "time": str(z.time)},
                      "draw": self._draw_plan(d, spec, m15, z, ztf, sr_levels, targets, liq, entry, sl, tps, name, sc["total"], now_server),
                      "patterns": patterns, "bid": bid, "ask": ask, "pair": spec.pair},
        )
        return sig

    @staticmethod
    def _rationale(name, trend, z, ztf, sweep, pin, eng, m5_shift, mkt, rr, sc, entry_type, patterns, d) -> str:
        n = {1: "haussier", -1: "baissier", 0: "neutre"}
        parts = [f"Tendance D1 {n[trend['D1']]}, H4 {n[trend['H4']]}, H1 {n[trend['H1']]} ; M30 {n[trend['M30']]}.",
                 f"Zone {'Order Block' if z.kind == 'OB' else 'Fair Value Gap'} {ztf} entre {z.low:.5g} et {z.high:.5g}."]
        if sweep:
            parts.append("Balayage de liquidite avant le retour dans la zone.")
        if pin or eng:
            parts.append("Confirmation Price Action (" + ("pin bar" if pin else "engulfing") + ") cloturee.")
        if m5_shift:
            parts.append("Changement de structure M5 dans le sens du trade.")
        pn = [p["name"] for p in patterns if p["bias"] == d]
        if pn:
            parts.append("Figure chartiste : " + ", ".join(pn) + ".")
        parts.append(f"Marche : {mkt['state']} (ADX {mkt['adx']:.0f}). R/R {rr:.2f}. Score de confluence {sc['total']}/100 ({sc['label']}).")
        parts.append({"MARKET": "Entree immediate au marche apres confirmation.",
                      "ZONE": "Entree sur zone (ordre limite theorique) : le prix doit revenir dans la zone.",
                      "CONDITIONAL": "Entree conditionnelle : en attente de cassure du dernier extreme M5."}[entry_type])
        return " ".join(parts)

    @staticmethod
    def _draw_plan(d, spec, m15, z, ztf, sr_levels, targets, liq, entry, sl, tps, name, score, now_server) -> list:
        """Plan de dessin (limite a ~14 objets) transmis a l'EA MT5."""
        df = m15.df
        t_last = pd.Timestamp(df["time"].iloc[-1])
        t_end = t_last + pd.Timedelta(minutes=15 * 24)
        t_start = pd.Timestamp(df["time"].iloc[max(0, len(df) - 60)])
        objs = [
            {"kind": "RECT", "key": "zone", "t1": str(pd.Timestamp(z.time)), "p1": z.high, "t2": str(t_end), "p2": z.low,
             "color": "3FB950" if d > 0 else "F85149", "label": f"{z.kind} {ztf}"},
            {"kind": "RECT", "key": "entry", "t1": str(t_last), "p1": entry + 0.1 * abs(entry - sl), "t2": str(t_end), "p2": entry - 0.1 * abs(entry - sl),
             "color": "58A6FF", "label": "ENTRY"},
            {"kind": "HLINE", "key": "sl", "t1": str(t_start), "p1": sl, "t2": str(t_end), "p2": sl, "color": "F85149", "label": f"SL {sl:.{spec.digits}f}"},
        ]
        for i, tp in enumerate(tps):
            objs.append({"kind": "HLINE", "key": f"tp{i+1}", "t1": str(t_start), "p1": tp, "t2": str(t_end), "p2": tp, "color": "3FB950", "label": f"TP{i+1} {tp:.{spec.digits}f}"})
        lv = sorted([x for x in sr_levels if x["touches"] >= 2 and x["w"] >= 2], key=lambda x: abs(x["price"] - entry))[:2]
        for i, x in enumerate(lv):
            objs.append({"kind": "HLINE", "key": f"sr{i}", "t1": str(t_start), "p1": x["price"], "t2": str(t_end), "p2": x["price"], "color": "8B949E", "label": "S/R"})
        eq = (liq["equal_highs"] if d > 0 else liq["equal_lows"])[-1:]
        for i, x in enumerate(eq):
            objs.append({"kind": "HLINE", "key": f"liq{i}", "t1": str(t_start), "p1": x["price"], "t2": str(t_end), "p2": x["price"], "color": "D29922", "label": "LIQUIDITE"})
        pts = [s for s in m15.swings if s.kind == ("L" if d > 0 else "H")][-2:]
        if len(pts) == 2:
            objs.append({"kind": "TREND", "key": "trend", "t1": str(pts[0].time), "p1": pts[0].price, "t2": str(pts[1].time), "p2": pts[1].price, "color": "A371F7", "label": ""})
        objs.append({"kind": "TEXT", "key": "label", "t1": str(t_last), "p1": entry, "t2": "", "p2": 0.0, "color": "3FB950" if d > 0 else "F85149",
                     "label": f"{name} {score:.0f}/100"})
        return objs
