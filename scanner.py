"""
급등 후보 스캐너 — 매일 장 마감 후 GitHub Actions에서 실행

  python scanner.py --market kr     # 국내: 복합 신호 전략
  python scanner.py --market us     # 미국: 장기 횡보 + 5/20 돌파 전략
  python scanner.py --market kr --limit 50   # 테스트용 일부만

결과 (results/ 폴더)
  {market}_candidates.json  오늘 후보 (돌파형 + 임박형) — 앱의 급등 후보·실시간 감시 탭
  {market}_backtest.json    과거 검증 결과
  {market}_history.json     매일 후보 기록과 실제 5일 성과 — 앱의 성적표 탭
"""
from __future__ import annotations

import argparse
import io
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import strategies as S

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
CACHE = ROOT / "cache"
KST = timezone(timedelta(hours=9))
HISTORY_YEARS = 5
HISTORY_KEEP_DAYS = 180

MIN_VALUE = {"kr": 5e8, "us": 5e5}      # 20일 평균 거래대금: 5억원 / 50만달러
MIN_PRICE = {"kr": 1000, "us": 0.1}
MAX_PRICE = {"kr": float("inf"), "us": 10.0}   # 미국은 $10 이하 소형주만 (사용자 요청)
INDEX = {"KOSPI": "^KS11", "KOSDAQ": "^KQ11", "US": "^GSPC"}
INDEX_NAME = {"KOSPI": "코스피", "KOSDAQ": "코스닥", "US": "S&P500"}
MAX_BREAKOUT = 300                     # 저장할 돌파형 최대 종목 수 (점수 순)
MAX_NEAR = 200                         # 저장할 임박형 최대 종목 수 (점수 순)
EXCH_MAP = {"Q": "NAS", "N": "NYS", "A": "AMS", "P": "AMS", "Z": "NYS", "V": "NAS"}


# ============================================================ 종목 목록
def universe_kr() -> pd.DataFrame:
    import FinanceDataReader as fdr
    df = fdr.StockListing("KRX").rename(columns={"Symbol": "Code"})
    df = df[df["Market"].isin(["KOSPI", "KOSDAQ", "KOSDAQ GLOBAL"])]
    df = df[df["Code"].str.endswith("0")]                                   # 우선주 제외
    df = df[~df["Name"].str.contains(r"스팩|리츠|제\d+호", regex=True)]
    mkt = df["Market"].str.replace(" GLOBAL", "", regex=False)
    return pd.DataFrame({"ticker": df["Code"] + np.where(mkt == "KOSDAQ", ".KQ", ".KS"),
                         "code": df["Code"], "name": df["Name"], "market": mkt, "exch": "KRX"})


def universe_us() -> pd.DataFrame:
    """나스닥 공식 종목 디렉터리 (NYSE·NASDAQ·AMEX 전체). ETF·워런트·우선주 등 제외."""
    import requests
    txt = requests.get("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", timeout=60).text
    df = pd.read_csv(io.StringIO(txt), sep="|", dtype=str)
    df = df[(df["ETF"] == "N") & (df["Test Issue"] == "N") & df["Financial Status"].fillna("N").eq("N")]
    # 워런트·우선주 등 + 폐쇄형 펀드·신탁·스팩(주가가 거의 안 움직여 횡보 조건에 대량으로 걸림) 제외
    bad = ("Warrant|Unit|Right|Preferred|Depositary Shares|Notes|Debenture"
           r"|\bFund\b|Trust\b|Income|Municipal|Acquisition|\bSPAC\b|Blank Check")
    name = df["Security Name"].astype(str)
    keep = ~name.str.contains(bad, case=False) & df["Symbol"].astype(str).str.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?")
    df, name = df[keep], name[keep]
    short = name.str.replace(r"\s*-\s*(Class [A-Z] )?Common Stock.*$", "", regex=True)
    short = short.str.replace(r"\s+(Common Stock|Ordinary Shares).*$", "", regex=True)
    return pd.DataFrame({"ticker": df["Symbol"].str.replace(".", "-", regex=False), "code": None,
                         "name": short.str.slice(0, 40), "market": "US",
                         "exch": df["Listing Exchange"].map(EXCH_MAP).fillna("NAS")}).drop_duplicates("ticker")


def universe(market: str) -> pd.DataFrame:
    """종목 목록. 받아오기에 실패하면 지난번 저장본 사용."""
    path = RESULTS / f"{market}_universe.csv"
    try:
        df = universe_kr() if market == "kr" else universe_us()
        if len(df) < 100:
            raise ValueError("목록이 너무 짧음")
        df.to_csv(path, index=False)
        return df
    except Exception as e:
        print("  종목 목록 받기 실패, 저장본 사용:", e)
        return pd.read_csv(path, dtype={"code": str})


# ============================================================ 시세 (증분 캐시)
def download_batch(tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    try:
        raw = yf.download(tickers, period=period, interval="1d", group_by="ticker",
                          auto_adjust=True, threads=True, progress=False)
    except Exception as e:
        print("  다운로드 오류:", e)
        return {}
    out = {}
    if raw is None or raw.empty:
        return out
    if not isinstance(raw.columns, pd.MultiIndex):
        raw = pd.concat({tickers[0]: raw}, axis=1)
    lv0 = set(raw.columns.get_level_values(0))
    for t in tickers:
        if t not in lv0:
            continue
        d = raw[t].dropna(subset=["Close"])
        if len(d):
            d.index = pd.to_datetime(d.index).tz_localize(None)
            out[t] = d[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    return out


def download_fdr(code: str) -> pd.DataFrame | None:
    try:
        import FinanceDataReader as fdr
        start = (datetime.now() - timedelta(days=365 * HISTORY_YEARS)).strftime("%Y-%m-%d")
        d = fdr.DataReader(code, start)[["Open", "High", "Low", "Close", "Volume"]].astype(float)
        return d[d["Close"] > 0] if len(d) > 30 else None
    except Exception:
        return None


def load_cache(market: str) -> dict[str, pd.DataFrame]:
    p = CACHE / f"{market}_prices.parquet"
    if not p.exists():
        return {}
    try:
        long = pd.read_parquet(p)
        return {t: g.drop(columns="ticker").set_index("date").sort_index()
                for t, g in long.groupby("ticker", sort=False)}
    except Exception as e:
        print("  캐시 읽기 실패:", e)
        return {}


def save_cache(market: str, data: dict[str, pd.DataFrame]) -> None:
    CACHE.mkdir(exist_ok=True)
    if not data:
        return
    long = pd.concat({t: d for t, d in data.items()}, names=["ticker", "date"]).reset_index()
    long[["Open", "High", "Low", "Close"]] = long[["Open", "High", "Low", "Close"]].astype("float32")
    long.to_parquet(CACHE / f"{market}_prices.parquet", index=False)


def get_prices(tickers: list[str], metas: dict, market: str, sleep=1.0) -> dict[str, pd.DataFrame]:
    cache = load_cache(market)
    cutoff = pd.Timestamp.now() - pd.Timedelta(days=10)
    start_keep = pd.Timestamp.now() - pd.DateOffset(years=HISTORY_YEARS)
    inc = [t for t in tickers if t in cache and cache[t].index[-1] >= cutoff]
    full = [t for t in tickers if t not in inc]
    data: dict[str, pd.DataFrame] = {}
    print(f"  캐시 이어받기 {len(inc)}개 / 전체 받기 {len(full)}개")

    for i in range(0, len(inc), 200):
        chunk = inc[i:i + 200]
        new = download_batch(chunk, "1mo")
        for t in chunk:
            old = cache[t]
            if t not in new:
                data[t] = old
                continue
            nd = new[t]
            ov = old.index.intersection(nd.index)
            if len(ov) and (nd.loc[ov, "Close"] / old.loc[ov, "Close"] - 1).abs().max() > 0.01:
                full.append(t)          # 액면분할·배당 조정으로 과거 가격이 바뀜 → 전체 다시
                continue
            data[t] = pd.concat([old[old.index < nd.index[0]], nd])
        time.sleep(sleep)

    for i in range(0, len(full), 100):
        chunk = full[i:i + 100]
        new = download_batch(chunk, f"{HISTORY_YEARS}y")
        for t in chunk:
            d = new.get(t)
            if (d is None or len(d) < 30) and market == "kr" and metas[t].get("code"):
                d = download_fdr(str(metas[t]["code"]))
            if d is not None and len(d):
                data[t] = d
            elif t in cache:
                data[t] = cache[t]
        print(f"    전체 받기 {min(i + 100, len(full))}/{len(full)}")
        time.sleep(sleep)

    data = {t: d[d.index >= start_keep] for t, d in data.items()}
    save_cache(market, data)
    return data


def get_index(market: str) -> dict[str, pd.Series]:
    names = ["KOSPI", "KOSDAQ"] if market == "kr" else ["US"]
    out = {}
    for n in names:                      # 지수별로 따로, 최대 3번 시도
        for _ in range(3):
            raw = download_batch([INDEX[n]], f"{HISTORY_YEARS}y")
            if INDEX[n] in raw and len(raw[INDEX[n]]) > 100:
                out[n] = raw[INDEX[n]]["Close"]
                break
            time.sleep(3)
    return out


# ============================================================ 성적표
def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def evaluate(entry: dict, f: pd.DataFrame) -> dict:
    d = pd.Timestamp(entry["date"])
    if d not in f.index:
        return entry
    i = f.index.get_loc(d)
    res = S.simulate(f, np.array([i]))
    if len(res):
        r = res.iloc[0]
        entry.update({"done": True, "entry": round(float(f["open"].iloc[i + 1]), 4),
                      "max_up": round(float(r["max_up"]), 2), "hold": round(float(r["hold"]), 2),
                      "rule": round(float(r["rule"]), 2)})
    return entry


# ============================================================ 메인
def run(market: str, limit: int | None = None) -> None:
    t0 = time.time()
    uni = universe(market)
    if limit:
        uni = uni.head(limit)
    metas = {r["ticker"]: r for r in uni.to_dict("records")}
    tickers = list(metas)
    print(f"[{market}] {len(tickers)}종목 스캔 시작")

    indexes = get_index(market)
    prices = get_prices(tickers, metas, market)

    hist_path = RESULTS / f"{market}_history.json"
    history = load_json(hist_path, [])
    pending = {}
    for e in history:
        if not e.get("done"):
            pending.setdefault(e["ticker"], []).append(e)

    cands, bt_parts, cross_parts = [], [], []
    base = {"n": 0, "hit10": 0, "hit20": 0, "max_sum": 0.0, "hold_sum": 0.0, "win": 0}
    ok = fail = 0
    last_date = None
    for t in tickers:
        df = prices.get(t)
        if df is None or len(df) < 90:
            fail += 1
            continue
        ok += 1
        m = metas[t]
        idx = indexes.get(m.get("market") if market == "kr" else "US")
        f = S.prepare(S.features(df, idx), market)
        last_date = max(last_date or f.index[-1], f.index[-1])

        c = S.pick(f, m, market, MIN_VALUE[market], MIN_PRICE[market])
        if c and c["price"] <= MAX_PRICE[market]:
            cands.append(c)
        for e in pending.get(t, []):
            evaluate(e, f)

        liquid = ((f["value20"] >= MIN_VALUE[market]) & (f["close"] >= MIN_PRICE[market])
                  & (f["close"] <= MAX_PRICE[market]))
        valid = liquid & f["ma20"].notna() & (f["box63"].notna() if market == "us" else f["box60"].notna())
        rows = np.flatnonzero((valid & f["signal"]).to_numpy())
        if len(rows):
            sim = S.simulate(f, rows)
            if len(sim):
                cols = ["score", "mkt_up", "box63", "box126", "box252", "close", "quiet_ratio", "accum_days"]
                info = f.iloc[sim["i"].to_numpy()][cols].reset_index(drop=True)
                bt_parts.append(pd.concat([sim.drop(columns="i"), info], axis=1))
        if market == "us":           # 비교용: 횡보 조건 없이 5/20 돌파만
            xr = np.flatnonzero((valid & f["cross"] & (f["chg"] < S.MAX_SIGNAL_JUMP)).to_numpy())
            if len(xr):
                xs = S.simulate(f, xr)
                if len(xs):
                    cross_parts.append(xs.drop(columns="i"))
        b = S.base_stats(f, valid)
        for k in base:
            base[k] += b[k]
        if ok % 500 == 0:
            print(f"  분석 {ok}/{len(tickers)}  후보 {len(cands)}")

    rows = pd.concat(bt_parts, ignore_index=True) if bt_parts else pd.DataFrame(
        columns=["max_up", "hold", "rule", "score", "mkt_up", "box63", "box126", "box252"])
    if cross_parts:
        rows.attrs["all_cross"] = pd.concat(cross_parts, ignore_index=True)
    data_date = last_date.strftime("%Y-%m-%d") if last_date else None

    # 성적표: 오늘 돌파형 중 기본 조건을 통과한 종목 기록
    seen = {(e["ticker"], e["date"]) for e in history}
    for c in cands:
        good = c["type"] == "돌파" and c["days_ago"] == 0 and c["score"] >= 50
        if good and (c["ticker"], c["signal_date"]) not in seen:
            history.append({"date": c["signal_date"], "ticker": c["ticker"], "name": c["name"],
                            "score": c["score"], "close": c["price"], "stop": c["stop"], "done": False})
    cut = (datetime.now() - timedelta(days=HISTORY_KEEP_DAYS)).strftime("%Y-%m-%d")
    history = sorted([e for e in history if e["date"] >= cut], key=lambda e: e["date"], reverse=True)

    regime = {}
    for n, s in indexes.items():
        if len(s) > 20:
            regime[INDEX_NAME[n]] = {"close": round(float(s.iloc[-1]), 2),
                                     "chg": round(float((s.iloc[-1] / s.iloc[-2] - 1) * 100), 2),
                                     "above20": bool(s.iloc[-1] > s.iloc[-20:].mean())}

    breakout = sorted([c for c in cands if c["type"] == "돌파"], key=lambda r: -r["score"])[:MAX_BREAKOUT]
    near = sorted([c for c in cands if c["type"] == "임박"], key=lambda r: -r["score"])[:MAX_NEAR]
    cands = breakout + near

    RESULTS.mkdir(exist_ok=True)
    meta = {"market": market, "strategy": S.STRATEGY_NAME[market],
            "updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "data_date": data_date,
            "scanned": ok, "failed": fail, "seconds": int(time.time() - t0), "regime": regime}
    (RESULTS / f"{market}_candidates.json").write_text(
        json.dumps({**meta, "candidates": cands}, ensure_ascii=False), encoding="utf-8")
    (RESULTS / f"{market}_backtest.json").write_text(
        json.dumps({**meta, **S.summarize(rows, base, market)}, ensure_ascii=False, indent=1), encoding="utf-8")
    hist_path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{market}] 완료: 돌파 {len(breakout)} · 임박 {len(cands) - len(breakout)} · {meta['seconds']}초")
    notify(market, meta, breakout)


def notify(market: str, meta: dict, cands: list[dict]) -> None:
    """텔레그램 알림 (TELEGRAM_TOKEN, TELEGRAM_CHAT_ID 가 있을 때만)."""
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    good = [c for c in cands if c["score"] >= 50][:10]
    title = "🇰🇷 국내" if market == "kr" else "🇺🇸 미국"
    lines = [f"{title} 급등 후보 ({meta['data_date']} 기준)", meta["strategy"]]
    for name, r in meta.get("regime", {}).items():
        lines.append(f"{name} {r['chg']:+.2f}% · {'20일선 위 ✅' if r['above20'] else '20일선 아래 ⚠️'}")
    lines.append("")
    for i, c in enumerate(good, 1):
        fmt = (lambda v: f"{v:,.0f}원") if market == "kr" else (lambda v: f"${v:,.2f}")
        lines.append(f"{i}. {c['name']} {fmt(c['price'])} ({c['day_chg']:+.1f}%) · {c['score']:.0f}점"
                     f"\n   손절 {fmt(c['stop'])} / 목표 {fmt(c['target'])}")
    if not good:
        lines.append("오늘은 조건에 맞는 종목이 없어요.")
    try:
        import requests
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": "\n".join(lines)}, timeout=30)
    except Exception as e:
        print("텔레그램 전송 실패:", e)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["kr", "us"], required=True)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    run(a.market, a.limit)
