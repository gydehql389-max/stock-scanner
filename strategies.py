"""
시장별 급등 후보 전략

  국내(kr) — 복합 신호 전략
    트리거: 60일 박스 상단 돌파 (종가가 직전 60거래일 최고가를 처음 넘은 날)
    점수: 변동성 수축 · 박스/52주 신고가 위치 · 이평선 밀집과 정배열 · 거래량(마름→급증)
          · OBV 매집 · 지수 대비 상대강도

  미국(us) — 사용자 전략
    트리거: 5일선이 20일선을 상향 돌파
    조건: 돌파 이전 3개월 이상 박스권 횡보
    점수: 횡보 폭·기간 · 거래량 · 양봉 · 112/224/448일선 밀집과 위치
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZON = 5              # 성과 측정 기간 (거래일)
TARGET = 10.0            # 손절 규칙 백테스트의 익절 목표 (%)
MAX_SIGNAL_JUMP = 15.0   # 신호일 상승률이 이 이상이면 '이미 급등'으로 제외 (%)
TRIGGER_WINDOW = 3       # 최근 며칠 안의 신호를 후보로 볼지
BOX_DAYS = {"3개월": 63, "6개월": 126, "12개월": 252}
STRATEGY_NAME = {"kr": "복합 신호 (변동성 수축·박스 돌파·매집·상대강도)",
                 "us": "소형주($0.1~$10) · 조용한 횡보 + 매집 흔적 + 5일선↗20일선 돌파"}
QUIET_MAX = 0.8          # 미국: 3개월 박스 폭이 그 종목 평소(2년 중앙값)의 80% 이하면 '조용한 횡보'


# ============================================================ 공통 지표
def features(df: pd.DataFrame, index_close: pd.Series | None = None) -> pd.DataFrame:
    # 거래정지일 등 시가·고가·저가가 0으로 기록된 날 제거
    df = df[(df["Open"] > 0) & (df["High"] > 0) & (df["Low"] > 0) & (df["Close"] > 0)]
    c, h, l, v, o = df["Close"], df["High"], df["Low"], df["Volume"], df["Open"]
    f = pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": v}, index=df.index)
    for n in (5, 20, 60, 112, 224, 448):
        f[f"ma{n}"] = c.rolling(n).mean()
    f["chg"] = c.pct_change() * 100
    avgv20 = v.shift(1).rolling(20).mean()
    f["avgv20"] = avgv20
    f["vol_ratio"] = v / avgv20
    f["value20"] = (c * v).rolling(20).mean()
    f["bull"] = (c > o).astype(float)

    # 박스 (신호일 이전 구간)
    for n in (60, 63, 126, 252):
        hh, ll = h.shift(1).rolling(n).max(), l.shift(1).rolling(n).min()
        f[f"box{n}"] = (hh / ll - 1) * 100
        if n in (60, 63):
            f[f"boxhi{n}"], f[f"boxlo{n}"] = hh, ll
    f["near52"] = (c / h.rolling(252, min_periods=120).max() - 1) * 100

    # 변동성 수축: 볼린저밴드 폭의 120일 내 백분위 (낮을수록 수축)
    std20 = c.rolling(20).std()
    f["bbw"] = 4 * std20 / f["ma20"] * 100
    f["bbw_rank"] = f["bbw"].rolling(120, min_periods=60).rank(pct=True)
    f["squeeze"] = f["bbw_rank"].rolling(5).min()

    # 이평선 밀집·정배열
    m3 = f[["ma5", "ma20", "ma60"]]
    f["spread3"] = (m3.max(axis=1) / m3.min(axis=1) - 1) * 100
    f["aligned"] = ((f["ma5"] > f["ma20"]) & (f["ma20"] > f["ma60"])).astype(float)
    lt = f[["ma112", "ma224", "ma448"]]
    f["lt_spread"] = (lt.max(axis=1) / lt.min(axis=1) - 1) * 100
    for n in (112, 224, 448):
        f[f"pos{n}"] = (c / f[f"ma{n}"] - 1) * 100

    # 거래량 마름 (직전 10일 / 직전 60일)
    f["dry"] = v.shift(1).rolling(10).mean() / v.shift(1).rolling(60).mean()

    # OBV 매집: 40일 OBV 증가분을 평균거래량*40으로 나눔 (−1~1), 같은 기간 주가 변화
    obv = (np.sign(c.diff()).fillna(0) * v).cumsum()
    f["obv40"] = (obv - obv.shift(40)) / (v.rolling(40).mean() * 40)
    f["px40"] = (c / c.shift(40) - 1) * 100

    # 조용한 횡보: 3개월 박스 폭 ÷ 그 종목의 평소 3개월 박스 폭(최근 2년 중앙값)
    f["quiet_ratio"] = f["box63"] / f["box63"].rolling(500, min_periods=200).median()
    # 자금 흐름(CMF 20일): 종가가 고가 쪽에서 끝나며 거래가 실리면 +
    rng = (h - l).replace(0, np.nan)
    mfv = ((c - l) - (h - c)) / rng * v
    f["cmf"] = mfv.rolling(20).sum() / v.rolling(20).sum()
    # 매집봉: 신호 전 60일 동안 거래량 2배 이상 + 양봉 + 상승 마감한 날 수
    acc = (v > 2 * avgv20) & (c > o) & (c.pct_change() > 0)
    f["accum_days"] = acc.astype(float).shift(1).rolling(60).sum()

    # 상대강도·시장 국면
    if index_close is not None and len(index_close):
        idx = index_close.reindex(f.index).ffill()
        f["rs60"] = ((c / c.shift(60)) - (idx / idx.shift(60))) * 100
        f["mkt_up"] = (idx > idx.rolling(20).mean()).astype(float)
    else:
        f["rs60"], f["mkt_up"] = np.nan, np.nan

    # 신호
    above = f["ma5"] > f["ma20"]
    f["above"] = above
    f["cross"] = above & ~above.shift(1, fill_value=True) & f["ma20"].shift(1).notna()
    over = c > f["boxhi60"]
    f["breakout"] = over & ~over.shift(1, fill_value=True) & f["boxhi60"].shift(1).notna()
    return f


# ============================================================ 점수
def score_kr(f: pd.DataFrame) -> pd.Series:
    s = pd.Series(0.0, index=f.index)
    s += (20 * (1 - f["squeeze"])).fillna(0)                                      # 변동성 수축 20
    s += (8 * (35 - f["box60"]).clip(0, 25) / 25).fillna(0)                       # 박스 좁음 8
    s += 7 * (f["near52"] >= -5)                                                  # 52주 신고가 근처 7
    s += (10 * (8 - f["spread3"].shift(1)).clip(0, 6) / 6).fillna(0)             # 이평선 밀집 10
    s += 5 * f["aligned"].fillna(0)                                               # 정배열 5
    s += (8 * (1 - f["dry"]).clip(0, 0.5) / 0.5).fillna(0)                        # 거래량 마름 8
    s += (12 * (f["vol_ratio"] - 1).clip(0, 2) / 2).fillna(0)                     # 거래량 급증 12
    obv = (15 * (f["obv40"] / 0.3).clip(0, 1)).fillna(0)
    s += np.where(f["px40"].abs() < 10, obv, obv * 0.5)                           # OBV 매집 15
    s += (10 * (f["rs60"] / 20).clip(0, 1)).fillna(0)                             # 상대강도 10
    return s.round(1)


def score_us(f: pd.DataFrame) -> pd.Series:
    """매집 45 · 조용한 횡보 20 · 돌파일 거래량 15 · 112/224/448일선 15 · 양봉 5"""
    s = pd.Series(0.0, index=f.index)
    obv = (15 * (f["obv40"] / 0.3).clip(0, 1)).fillna(0)
    s += np.where(f["px40"].abs() < 15, obv, obv * 0.5)                           # OBV 매집 15
    s += (15 * (f["cmf"].shift(1) / 0.15).clip(0, 1)).fillna(0)                   # 자금 유입 15
    s += (15 * (f["accum_days"] / 4).clip(0, 1)).fillna(0)                        # 매집봉 15
    s += (20 * (1 - f["quiet_ratio"]).clip(0, 0.6) / 0.6).fillna(0)               # 조용한 횡보 20
    s += (15 * (f["vol_ratio"] - 1).clip(0, 2) / 2).fillna(0)                     # 돌파일 거래량 15
    s += (8 * (20 - f["lt_spread"]).clip(0, 15) / 15).fillna(0)                   # 장기선 밀집 8
    for n in (112, 224, 448):                                                     # 장기선 위/직전 7
        p = f[f"pos{n}"]
        s += np.where(p >= 0, 7 / 3, np.where(p >= -5, 1.2, 0)) * p.notna()
    s += 5 * f["bull"].fillna(0)                                                  # 양봉 5
    return s.round(1)


def prepare(f: pd.DataFrame, market: str) -> pd.DataFrame:
    """시장별 신호·점수·손절가를 붙임."""
    if market == "kr":
        f["signal"] = f["breakout"]
        f["score"] = score_kr(f)
        f["stop"] = f["boxhi60"] * 0.95              # 박스 안으로 5% 되밀리면 실패한 돌파
        f["target"] = f["boxhi60"] + (f["boxhi60"] - f["boxlo60"])
    else:
        f["signal"] = f["cross"] & (f["quiet_ratio"] <= QUIET_MAX)
        f["score"] = score_us(f)
        f["stop"] = f["ma20"] * 0.98                 # 20일선 2% 이탈
        f["target"] = f["boxhi63"] + (f["boxhi63"] - f["boxlo63"])
    f["signal"] = f["signal"] & (f["chg"] < MAX_SIGNAL_JUMP)     # 이미 급등한 날 제외
    return f


# ============================================================ 오늘 후보
def reasons_kr(r: dict) -> list[str]:
    out = []
    if r["type"] == "돌파":
        out.append("오늘 60일 박스 상단 돌파" if r["days_ago"] == 0
                   else f"{r['days_ago']}거래일 전 60일 박스 상단 돌파")
    else:
        out.append(f"60일 박스 상단까지 {r['to_trigger']:.1f}% 남음")
    if r.get("squeeze") is not None and r["squeeze"] <= 0.2:
        out.append("볼린저밴드 폭이 4개월 중 최저 수준 (변동성 수축)")
    if r.get("near52") is not None and r["near52"] >= -5:
        out.append("52주 신고가 근처")
    if r.get("spread3") is not None and r["spread3"] <= 3:
        out.append(f"5·20·60일선 밀집 (간격 {r['spread3']:.1f}%)")
    if r.get("aligned"):
        out.append("5>20>60일선 정배열")
    if r.get("dry") is not None and r["dry"] <= 0.7:
        out.append("돌파 전 거래량이 말라 있었음")
    if r.get("vol_ratio") and r["vol_ratio"] >= 1.5:
        out.append(f"거래량 평소의 {r['vol_ratio']:.1f}배")
    if r.get("obv40") is not None and r["obv40"] >= 0.15:
        out.append("OBV 상승 — 매집 흔적")
    if r.get("rs60") is not None and r["rs60"] >= 10:
        out.append(f"최근 3개월 지수보다 {r['rs60']:.0f}%p 강함")
    return out


def reasons_us(r: dict) -> list[str]:
    out = []
    if r["type"] == "돌파":
        out.append("오늘 5일선이 20일선 상향 돌파" if r["days_ago"] == 0
                   else f"{r['days_ago']}거래일 전 5일선이 20일선 상향 돌파")
    else:
        out.append(f"5일선이 20일선 바로 아래 ({r['to_trigger']:.1f}% 차이), 상승 중")
    if r.get("obv40") is not None and r["obv40"] >= 0.15:
        out.append("OBV 상승 — 주가는 제자리인데 거래량이 쌓임 (매집 흔적)")
    if r.get("accum_days") and r["accum_days"] >= 2:
        out.append(f"횡보 중 거래량 실린 양봉 {r['accum_days']:.0f}번 (매집봉)")
    if r.get("cmf") is not None and r["cmf"] >= 0.1:
        out.append(f"자금 유입 지표(CMF) +{r['cmf']:.2f}")
    if r.get("quiet_ratio") is not None:
        out.append(f"3개월 변동 폭이 평소의 {r['quiet_ratio'] * 100:.0f}% (조용한 횡보, 폭 {r.get('box63') or 0:.0f}%)")
    if r.get("vol_ratio") and r["vol_ratio"] >= 1.5:
        out.append(f"거래량 평소의 {r['vol_ratio']:.1f}배")
    if r.get("lt_spread") is not None and r["lt_spread"] <= 10:
        out.append(f"112·224·448일선 밀집 (간격 {r['lt_spread']:.0f}%)")
    above = [str(n) for n in (112, 224, 448) if r.get(f"pos{n}") is not None and r[f"pos{n}"] >= 0]
    if above:
        out.append(f"주가가 {'·'.join(above)}일선 위")
    if r.get("price") is not None and r["price"] < 1:
        out.append("⚠️ 1달러 미만 — 상장폐지·급등락 위험 큼")
    return out


def _n(x, d=2):
    return None if x is None or pd.isna(x) else round(float(x), d)


KEEP = ["quiet_ratio", "cmf", "accum_days", "box60", "box63", "box126", "box252", "vol_ratio", "lt_spread", "pos112", "pos224", "pos448",
        "squeeze", "near52", "spread3", "dry", "obv40", "rs60", "chg"]


def pick(f: pd.DataFrame, meta: dict, market: str, min_value: float, min_price: float) -> dict | None:
    """돌파형(최근 3일 신호, 아직 유효) 또는 임박형 후보를 하나 돌려줌. 해당 없으면 None."""
    last = f.iloc[-1]
    if last["close"] < min_price or not (last["value20"] >= min_value) or pd.isna(last["ma20"]):
        return None
    recent = f["signal"].iloc[-TRIGGER_WINDOW:]
    typ, sig_row, days_ago = None, last, 0
    if recent.any():
        idx = recent[recent].index[-1]
        sig_row = f.loc[idx]
        days_ago = len(f) - 1 - f.index.get_loc(idx)
        valid = last["close"] >= sig_row["stop"] and (market == "kr" or last["above"])
        typ = "돌파" if valid else None
    if typ is None:
        if market == "kr":
            hi = last["boxhi60"]
            ok = (pd.notna(hi) and hi * 0.95 <= last["close"] <= hi
                  and (last["squeeze"] if pd.notna(last["squeeze"]) else 1) <= 0.35)
            to_trig = (hi / last["close"] - 1) * 100 if pd.notna(hi) else None
        else:
            gap = (last["ma20"] / last["ma5"] - 1) * 100
            ok = (not last["above"] and 0 <= gap <= 2 and last["ma5"] > f["ma5"].iloc[-2]
                  and pd.notna(last["quiet_ratio"]) and last["quiet_ratio"] <= QUIET_MAX)
            to_trig = gap
        if not ok or last["chg"] >= MAX_SIGNAL_JUMP:
            return None
        typ, sig_row, days_ago = "임박", last, 0
    else:
        to_trig = 0.0

    r = {"ticker": meta["ticker"], "code": meta.get("code"), "name": meta["name"],
         "exch": meta.get("exch"), "type": typ, "days_ago": int(days_ago),
         "signal_date": sig_row.name.strftime("%Y-%m-%d"),
         "price": _n(last["close"]), "day_chg": _n(last["chg"]),
         "since_signal": _n((last["close"] / sig_row["close"] - 1) * 100),
         "to_trigger": _n(to_trig), "aligned": bool(sig_row["aligned"]),
         "stop": _n(sig_row["stop"]), "target": _n(sig_row["target"]),
         "boxhi": _n(sig_row["boxhi60" if market == "kr" else "boxhi63"]),
         "boxlo": _n(sig_row["boxlo60" if market == "kr" else "boxlo63"])}
    for k in KEEP:
        r[k] = _n(sig_row[k], 3 if k in ("squeeze", "dry", "obv40", "quiet_ratio", "cmf") else 2)
    bonus = {0: 5, 1: 3, 2: 1}.get(days_ago, 0) if typ == "돌파" else 0
    r["score"] = round(float(sig_row["score"]) + bonus, 1)
    r["reasons"] = reasons_kr(r) if market == "kr" else reasons_us(r)
    # 장중 실시간 계산용: 직전 19일 종가, 20일 평균 거래량
    r["live"] = {"closes19": [round(float(x), 4) for x in f["close"].iloc[-19:]],
                 "boxhi": _n(f["boxhi60"].iloc[-1] if market == "kr" else f["boxhi63"].iloc[-1]),
                 "avgv20": _n(f["volume"].iloc[-20:].mean(), 0),
                 "prev_close": _n(last["close"])}
    return r


# ============================================================ 백테스트
def simulate(f: pd.DataFrame, rows: np.ndarray) -> pd.DataFrame:
    """신호 다음 날 시가 매수. 5일 보유 / 손절·익절 규칙 두 가지 성과."""
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    stop_arr = f["stop"].to_numpy()
    out = []
    n = len(f)
    for i in rows:
        if i + HORIZON >= n:
            continue
        entry = o[i + 1]
        if not entry or np.isnan(entry) or entry <= 0:
            continue
        stop, target = stop_arr[i], entry * (1 + TARGET / 100)
        hi = np.nanmax(h[i + 1:i + 1 + HORIZON])
        hold = c[i + HORIZON] / entry - 1
        exit_px = c[i + HORIZON]
        for j in range(i + 1, i + 1 + HORIZON):
            if not np.isnan(stop) and l[j] <= stop:
                exit_px = min(o[j], stop) if j > i + 1 else min(entry, stop)
                break
            if h[j] >= target:
                exit_px = max(o[j], target) if j > i + 1 else target
                break
        out.append((i, (hi / entry - 1) * 100, hold * 100, (exit_px / entry - 1) * 100))
    return pd.DataFrame(out, columns=["i", "max_up", "hold", "rule"])


def base_stats(f: pd.DataFrame, valid: pd.Series) -> dict:
    """아무 날이나 다음 날 시가에 샀을 때 (비교 기준). 합계로 돌려줘 여러 종목 합산 가능."""
    entry = f["open"].shift(-1).where(lambda x: x > 0)
    mx = (f["high"].shift(-1).rolling(HORIZON).max().shift(-(HORIZON - 1)) / entry - 1) * 100
    hold = (f["close"].shift(-HORIZON) / entry - 1) * 100
    m = valid & mx.notna() & hold.notna()
    return {"n": int(m.sum()), "hit10": int((mx[m] >= 10).sum()), "hit20": int((mx[m] >= 20).sum()),
            "max_sum": float(mx[m].sum()), "hold_sum": float(hold[m].sum()), "win": int((hold[m] > 0).sum())}


def stats(d: pd.DataFrame) -> dict:
    if d is None or len(d) == 0:
        return {"n": 0}
    return {"n": int(len(d)),
            "hit10": round(float((d["max_up"] >= 10).mean() * 100), 1),
            "hit20": round(float((d["max_up"] >= 20).mean() * 100), 1),
            "avg_max": round(float(d["max_up"].mean()), 2),
            "win": round(float((d["hold"] > 0).mean() * 100), 1),
            "avg_hold": round(float(d["hold"].mean()), 2),
            "rule_avg": round(float(d["rule"].mean()), 2),
            "rule_win": round(float((d["rule"] > 0).mean() * 100), 1)}


def summarize(rows: pd.DataFrame, base: dict, market: str) -> dict:
    b = {"n": base["n"]}
    if base["n"]:
        b.update({"hit10": round(base["hit10"] / base["n"] * 100, 1),
                  "hit20": round(base["hit20"] / base["n"] * 100, 1),
                  "avg_max": round(base["max_sum"] / base["n"], 2),
                  "win": round(base["win"] / base["n"] * 100, 1),
                  "avg_hold": round(base["hold_sum"] / base["n"], 2)})
    groups = [{"label": "아무 날이나 매수 (비교 기준)", "stats": b}]
    if market == "kr":
        main = rows[rows["score"] >= 50]
        groups += [{"label": "60일 박스 돌파만", "stats": stats(rows)},
                   {"label": "박스 돌파 + 점수 50 이상", "stats": stats(main)},
                   {"label": "박스 돌파 + 점수 65 이상", "stats": stats(rows[rows["score"] >= 65])}]
        main_label = "박스 돌파 + 점수 50 이상"
        core = rows
    else:
        allx = rows.attrs.get("all_cross")
        if allx is not None:
            groups.append({"label": "5일선↗20일선 돌파만 (횡보 조건 없이)", "stats": stats(allx)})
        groups.append({"label": "돌파 + 조용한 횡보", "stats": stats(rows)})
        groups.append({"label": "돌파 + 조용한 횡보 + 매집 점수 50 이상", "stats": stats(rows[rows["score"] >= 50])})
        groups.append({"label": "돌파 + 조용한 횡보 + 매집 점수 65 이상", "stats": stats(rows[rows["score"] >= 65])})
        if "close" in rows:
            for lo, hi, lb in ((0, 1, "$1 미만"), (1, 5, "$1~5"), (5, 10.01, "$5~10")):
                groups.append({"label": f"돌파 + 조용한 횡보 · 주가 {lb}",
                               "stats": stats(rows[(rows["close"] >= lo) & (rows["close"] < hi)])})
        main = rows[rows["score"] >= 50]
        main_label = "돌파 + 조용한 횡보 + 매집 점수 50 이상"
        core = rows
    buckets = [{"label": f"{lo}~{min(hi, 100)}점", "stats": stats(core[(core["score"] >= lo) & (core["score"] < hi)])}
               for lo, hi in ((0, 40), (40, 55), (55, 70), (70, 101))]
    regime = [{"label": f"{main_label} · 지수 상승장 (20일선 위)", "stats": stats(main[main["mkt_up"] == 1])},
              {"label": f"{main_label} · 지수 하락장 (20일선 아래)", "stats": stats(main[main["mkt_up"] == 0])}]
    return {"strategy": STRATEGY_NAME[market], "groups": groups, "score_buckets": buckets, "regime": regime,
            "horizon": HORIZON, "target": TARGET,
            "note": (f"신호 다음 날 시가에 매수했다고 가정. ‘5일 보유’는 {HORIZON}거래일 뒤 종가에 매도, "
                     f"‘손절·익절 규칙’은 손절가 이탈 시 손절, +{TARGET:.0f}% 도달 시 익절, 아니면 {HORIZON}일 뒤 매도. "
                     "같은 날 손절가와 목표가를 모두 건드리면 손절로 계산(보수적). 이미 15% 이상 급등한 날의 신호는 제외. "
                     "상장폐지 종목이 빠져 있어 실제보다 좋게 나올 수 있음.")}
