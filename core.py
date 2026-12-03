"""주식 분석기 - 데이터 조회와 지표 계산 (화면과 분리된 로직)"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
PORTFOLIO_FILE = APP_DIR / "my_portfolio.json"
WATCHLIST_FILE = APP_DIR / "my_watchlist.json"
RESULTS_DIR = APP_DIR / "results"

# KRX 종목 목록을 못 받아올 때를 대비한 기본 목록
FALLBACK_KRX = [
    ("005930", "삼성전자", "KOSPI"), ("000660", "SK하이닉스", "KOSPI"),
    ("373220", "LG에너지솔루션", "KOSPI"), ("207940", "삼성바이오로직스", "KOSPI"),
    ("005380", "현대차", "KOSPI"), ("000270", "기아", "KOSPI"),
    ("068270", "셀트리온", "KOSPI"), ("035420", "NAVER", "KOSPI"),
    ("035720", "카카오", "KOSPI"), ("005490", "POSCO홀딩스", "KOSPI"),
    ("105560", "KB금융", "KOSPI"), ("055550", "신한지주", "KOSPI"),
    ("012330", "현대모비스", "KOSPI"), ("051910", "LG화학", "KOSPI"),
    ("006400", "삼성SDI", "KOSPI"), ("028260", "삼성물산", "KOSPI"),
    ("278470", "에이피알", "KOSPI"), ("247540", "에코프로비엠", "KOSDAQ"),
    ("086520", "에코프로", "KOSDAQ"), ("196170", "알테오젠", "KOSDAQ"),
]


# ---------------------------------------------------------------- 종목 찾기
@st.cache_data(ttl=86400, show_spinner=False)
def krx_listing() -> pd.DataFrame:
    try:
        import FinanceDataReader as fdr
        df = fdr.StockListing("KRX")
        df = df.rename(columns={"Symbol": "Code"})[["Code", "Name", "Market"]]
        if len(df) > 100:
            return df.astype(str)
    except Exception:
        pass
    return pd.DataFrame(FALLBACK_KRX, columns=["Code", "Name", "Market"])


def resolve(query: str) -> dict:
    """'삼성전자', '005930', 'AAPL' 등 입력을 조회용 티커로 바꿈."""
    q = query.strip()
    listing = krx_listing()

    def krx_result(row):
        suffix = ".KQ" if "KOSDAQ" in str(row["Market"]).upper() else ".KS"
        return {"ticker": row["Code"] + suffix, "name": row["Name"],
                "code": row["Code"], "currency": "KRW"}

    if q.isdigit() and len(q) == 6:
        hit = listing[listing["Code"] == q]
        if len(hit):
            return krx_result(hit.iloc[0])
        return {"ticker": q + ".KS", "name": q, "code": q, "currency": "KRW"}

    if q.upper().endswith((".KS", ".KQ")):
        code = q[:6]
        hit = listing[listing["Code"] == code]
        name = hit.iloc[0]["Name"] if len(hit) else code
        return {"ticker": q.upper(), "name": name, "code": code, "currency": "KRW"}

    names = listing["Name"].str.upper()
    hit = listing[names == q.upper()]
    if not len(hit):
        hit = listing[names.str.contains(q.upper(), regex=False, na=False)]
    if len(hit) and not q.isascii():
        return krx_result(hit.iloc[0])
    if len(hit) and listing[names == q.upper()].shape[0]:
        return krx_result(hit.iloc[0])

    # 그 외는 해외(미국 등) 티커로 간주
    return {"ticker": q.upper(), "name": q.upper(), "code": None, "currency": None}


# ---------------------------------------------------------------- 시세
@st.cache_data(ttl=300, show_spinner=False)
def load_prices(ticker: str, code: str | None, days: int) -> pd.DataFrame:
    """일봉 시세(5분 캐시). 448일선 계산용으로 700일 더 받아옴."""
    return fetch_prices(ticker, code, days + 700)


def fetch_prices(ticker: str, code: str | None, days: int) -> pd.DataFrame:
    start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    df = pd.DataFrame()
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).history(start=start, auto_adjust=False)
    except Exception:
        df = pd.DataFrame()
    if (df is None or df.empty) and code:
        try:
            import FinanceDataReader as fdr
            df = fdr.DataReader(code, start)
        except Exception:
            df = pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df[[c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]].copy()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    return df.dropna(subset=["Close"])


@st.cache_data(ttl=3600, show_spinner=False)
def load_info(ticker: str) -> dict:
    try:
        import yfinance as yf
        return dict(yf.Ticker(ticker).info or {})
    except Exception:
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def load_financials(ticker: str) -> pd.DataFrame:
    """연간 매출·영업이익·순이익 (단위: 원 또는 달러)."""
    try:
        import yfinance as yf
        inc = yf.Ticker(ticker).income_stmt
        if inc is None or inc.empty:
            return pd.DataFrame()
        rows = {"매출액": ["Total Revenue"], "영업이익": ["Operating Income"],
                "순이익": ["Net Income", "Net Income Common Stockholders"]}
        out = {}
        for label, keys in rows.items():
            for k in keys:
                if k in inc.index:
                    out[label] = inc.loc[k]
                    break
        df = pd.DataFrame(out)
        df.index = [str(pd.to_datetime(i).year) for i in df.index]
        return df.sort_index().dropna(how="all")
    except Exception:
        return pd.DataFrame()


def quick_quote(ticker: str, code: str | None, exch: str | None = None) -> dict:
    """현재가 (실시간 출처 우선). 앱 전체에서 공통으로 사용."""
    return live_quote(ticker, code, exch)


@st.cache_data(ttl=600, show_spinner=False)
def usd_krw() -> float | None:
    df = load_prices("KRW=X", None, 10)
    return float(df["Close"].iloc[-1]) if not df.empty else None


def guess_currency(ticker: str, info: dict) -> str:
    if info.get("currency"):
        return info["currency"]
    return "KRW" if ticker.endswith((".KS", ".KQ")) else "USD"


# ---------------------------------------------------------------- 지표
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    c = df["Close"]
    for n in (5, 20, 60, 112, 224, 448):
        df[f"MA{n}"] = c.rolling(n).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["RSI"] = (100 - 100 / (1 + rs)).fillna(100)
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["Hist"] = df["MACD"] - df["Signal"]
    std = c.rolling(20).std()
    df["BB_up"], df["BB_dn"] = df["MA20"] + 2 * std, df["MA20"] - 2 * std
    return df


def _recent_cross(a: pd.Series, b: pd.Series, lookback: int = 10):
    diff = (a - b).dropna().tail(lookback + 1)
    sign = np.sign(diff)
    for i in range(len(sign) - 1, 0, -1):
        if sign.iloc[i] > 0 >= sign.iloc[i - 1]:
            return "up", len(sign) - 1 - i
        if sign.iloc[i] < 0 <= sign.iloc[i - 1]:
            return "down", len(sign) - 1 - i
    return None, None


def signals(df: pd.DataFrame) -> list[tuple[str, str, str]]:
    """(지표, 판단, 설명) 목록. 판단: 긍정/중립/주의"""
    out = []
    last = df.iloc[-1]
    p = last["Close"]

    if pd.notna(last["MA20"]) and pd.notna(last["MA60"]):
        if p > last["MA20"] > last["MA60"]:
            out.append(("추세", "긍정", "주가 > 20일선 > 60일선, 정배열 상승 추세예요."))
        elif p < last["MA20"] < last["MA60"]:
            out.append(("추세", "주의", "주가 < 20일선 < 60일선, 역배열 하락 추세예요."))
        else:
            out.append(("추세", "중립", "이동평균선이 엇갈려 방향성이 뚜렷하지 않아요."))

        kind, ago = _recent_cross(df["MA20"], df["MA60"])
        if kind == "up":
            out.append(("골든크로스", "긍정", f"{ago}거래일 전 20일선이 60일선을 위로 뚫었어요."))
        elif kind == "down":
            out.append(("데드크로스", "주의", f"{ago}거래일 전 20일선이 60일선 아래로 내려갔어요."))

    rsi = last["RSI"]
    if pd.notna(rsi):
        if rsi >= 70:
            out.append(("RSI", "주의", f"RSI {rsi:.0f} — 과매수 구간, 단기 조정 가능성에 유의."))
        elif rsi <= 30:
            out.append(("RSI", "긍정", f"RSI {rsi:.0f} — 과매도 구간, 반등이 나올 수 있는 자리."))
        else:
            out.append(("RSI", "중립", f"RSI {rsi:.0f} — 보통 범위(30~70)예요."))

    kind, ago = _recent_cross(df["MACD"], df["Signal"], 5)
    if kind == "up":
        out.append(("MACD", "긍정", f"{ago}거래일 전 MACD가 시그널선을 상향 돌파(매수 신호)."))
    elif kind == "down":
        out.append(("MACD", "주의", f"{ago}거래일 전 MACD가 시그널선을 하향 돌파(매도 신호)."))
    else:
        state = "위" if last["MACD"] > last["Signal"] else "아래"
        out.append(("MACD", "중립", f"MACD가 시그널선 {state}에 머물러 있어요."))

    if pd.notna(last["BB_up"]):
        if p >= last["BB_up"]:
            out.append(("볼린저밴드", "주의", "주가가 상단 밴드 이상, 단기 과열."))
        elif p <= last["BB_dn"]:
            out.append(("볼린저밴드", "긍정", "주가가 하단 밴드 이하, 단기 과매도."))

    vol20 = df["Volume"].tail(20).mean()
    if vol20 and last["Volume"] > vol20 * 2:
        out.append(("거래량", "중립", f"오늘 거래량이 20일 평균의 {last['Volume']/vol20:.1f}배로 급증했어요."))
    return out


def risk_stats(close: pd.Series) -> dict:
    ret = close.pct_change().dropna()
    peak = close.cummax()
    return {"수익률": (close.iloc[-1] / close.iloc[0] - 1) * 100,
            "변동성": ret.std() * np.sqrt(252) * 100 if len(ret) > 1 else np.nan,
            "최대낙폭": ((close / peak - 1).min()) * 100}


# ---------------------------------------------------------------- 표시 형식
def fmt_price(v, cur: str) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{v:,.0f}원" if cur == "KRW" else f"${v:,.2f}"


def fmt_big(v, cur: str) -> str:
    if not v or (isinstance(v, float) and np.isnan(v)):
        return "-"
    if cur == "KRW":
        if abs(v) >= 1e12:
            return f"{v/1e12:,.1f}조원"
        return f"{v/1e8:,.0f}억원"
    if abs(v) >= 1e9:
        return f"${v/1e9:,.1f}B"
    return f"${v/1e6:,.0f}M"


def fmt_num(v, digits=2, suffix="") -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{v:,.{digits}f}{suffix}"


# ---------------------------------------------------------------- 저장
def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- 스캔 결과
def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data(show_spinner=False)
def _read_json(path: str, mtime: float):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_scan(market: str, kind: str):
    """kind: candidates | backtest. 파일이 바뀌면 자동으로 다시 읽음."""
    p = RESULTS_DIR / f"{market}_{kind}.json"
    return _read_json(str(p), _mtime(p)) if p.exists() else None


# ================================================================ 실시간 시세
# 우선순위: 한국투자증권 Open API (키가 있을 때) → 국내: 네이버 / 미국: 야후
import time as _time
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

UA = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}


def secret(name: str, default=None):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


def kis_conf():
    key, sec = secret("KIS_APP_KEY"), secret("KIS_APP_SECRET")
    if not key or not sec:
        return None
    mock = str(secret("KIS_MOCK", "false")).lower() in ("1", "true", "yes")
    base = ("https://openapivts.koreainvestment.com:29443" if mock
            else "https://openapi.koreainvestment.com:9443")
    return {"key": key, "secret": sec, "base": base}


import threading as _threading
_TOKENS: dict = {}
_TOKEN_LOCK = _threading.Lock()


def _kis_token(c: dict) -> str:
    """접근토큰 (약 24시간 유효, 1분에 1번만 발급 가능하므로 20시간 동안 재사용)."""
    import requests
    with _TOKEN_LOCK:
        tok, exp = _TOKENS.get(c["key"], (None, 0))
        if tok and _time.time() < exp:
            return tok
        r = requests.post(f"{c['base']}/oauth2/tokenP", timeout=10,
                          json={"grant_type": "client_credentials", "appkey": c["key"], "appsecret": c["secret"]})
        r.raise_for_status()
        tok = r.json()["access_token"]
        _TOKENS[c["key"]] = (tok, _time.time() + 20 * 3600)
        return tok


def _kis_get(c: dict, path: str, tr_id: str, params: dict) -> dict:
    import requests
    tok = _kis_token(c)
    h = {"content-type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}",
         "appkey": c["key"], "appsecret": c["secret"], "tr_id": tr_id, "custtype": "P"}
    for attempt in range(3):
        r = requests.get(f"{c['base']}{path}", headers=h, params=params, timeout=8)
        j = r.json()
        if j.get("rt_cd") == "0":
            return j.get("output") or {}
        if "초당" in str(j.get("msg1", "")):          # 초당 호출 한도 → 잠깐 쉬고 재시도
            _time.sleep(0.3 * (attempt + 1))
            continue
        raise RuntimeError(j.get("msg1", "KIS 오류"))
    raise RuntimeError("KIS 호출 한도 초과")


def _f(x):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return None


def _kis_kr(c: dict, code: str) -> dict:
    o = _kis_get(c, "/uapi/domestic-stock/v1/quotations/inquire-price", "FHKST01010100",
                 {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
    p = _f(o.get("stck_prpr"))
    if not p:
        return {}
    return {"price": p, "pct": _f(o.get("prdy_ctrt")), "volume": _f(o.get("acml_vol")),
            "open": _f(o.get("stck_oprc")), "high": _f(o.get("stck_hgpr")), "low": _f(o.get("stck_lwpr")),
            "source": "한국투자증권"}


def _kis_us(c: dict, symbol: str, exch: str | None) -> dict:
    for ex in [exch] + [e for e in ("NAS", "NYS", "AMS") if e != exch]:
        if not ex:
            continue
        o = _kis_get(c, "/uapi/overseas-price/v1/quotations/price", "HHDFS00000300",
                     {"AUTH": "", "EXCD": ex, "SYMB": symbol.replace("-", "/")})
        p = _f(o.get("last"))
        if p:
            return {"price": p, "pct": _f(o.get("rate")), "volume": _f(o.get("tvol")),
                    "source": "한국투자증권"}
    return {}


def _naver_kr(code: str) -> dict:
    import requests
    j = requests.get(f"https://polling.finance.naver.com/api/realtime/domestic/stock/{code}",
                     headers=UA, timeout=6).json()
    d = (j.get("datas") or [{}])[0]
    p = _f(d.get("closePrice"))
    if not p:
        return {}
    pct = _f(d.get("fluctuationsRatio")) or 0.0
    direction = str((d.get("compareToPreviousPrice") or {}).get("name", "")).upper()
    if direction in ("FALLING", "LOWER_LIMIT") and pct > 0:
        pct = -pct
    return {"price": p, "pct": pct, "volume": _f(d.get("accumulatedTradingVolume")),
            "open": _f(d.get("openPrice")), "high": _f(d.get("highPrice")), "low": _f(d.get("lowPrice")),
            "source": "네이버"}


def _yahoo(ticker: str) -> dict:
    import yfinance as yf
    fi = yf.Ticker(ticker).fast_info
    p, prev = _f(fi.get("lastPrice")), _f(fi.get("previousClose"))
    if not p:
        return {}
    return {"price": p, "pct": (p / prev - 1) * 100 if prev else None,
            "volume": _f(fi.get("lastVolume")), "source": "야후(지연 가능)"}


def _live(ticker: str, code: str | None, exch: str | None, conf: dict | None) -> dict:
    is_kr = bool(code) or ticker.endswith((".KS", ".KQ"))
    code = code or (ticker[:6] if is_kr else None)
    tries = []
    if conf:
        tries.append(lambda: _kis_kr(conf, code) if is_kr else _kis_us(conf, ticker, exch))
    if is_kr:
        tries.append(lambda: _naver_kr(code))
    tries.append(lambda: _yahoo(ticker))
    for fn in tries:
        try:
            q = fn()
            if q and q.get("price"):
                q["time"] = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%H:%M:%S")
                if q.get("pct") is None:
                    q["pct"] = 0.0
                return q
        except Exception:
            continue
    # 마지막 수단: 일봉 종가
    df = fetch_prices(ticker, code, 14)
    if df.empty:
        return {}
    last, prev = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2]) if len(df) > 1 else float(df["Close"].iloc[-1])
    return {"price": last, "pct": (last / prev - 1) * 100 if prev else 0.0,
            "volume": float(df["Volume"].iloc[-1]), "source": "일봉 종가", "time": df.index[-1].strftime("%m/%d")}


@st.cache_data(ttl=15, show_spinner=False)
def live_quote(ticker: str, code: str | None, exch: str | None = None) -> dict:
    return _live(ticker, code, exch, kis_conf())


@st.cache_data(ttl=15, show_spinner=False)
def live_quotes(items: tuple) -> dict[str, dict]:
    """여러 종목 동시 조회 (15초 캐시). items: ((ticker, code, exch), ...)"""
    conf = kis_conf()
    workers = 4 if conf else 8
    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(ex.map(lambda it: _live(it[0], it[1], it[2], conf), items))
    return {it[0]: r for it, r in zip(items, res)}


def live_source(market: str) -> str:
    if kis_conf():
        return "한국투자증권 실시간"
    return "네이버 (비공식, 거의 실시간)" if market == "kr" else "야후 파이낸스 (지연 가능)"


def session_progress(market: str) -> tuple[bool, float]:
    """(장중 여부, 정규장 경과 비율 0~1)"""
    if market == "kr":
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        o, c = now.replace(hour=9, minute=0, second=0), now.replace(hour=15, minute=30, second=0)
    else:
        now = datetime.now(ZoneInfo("America/New_York"))
        o, c = now.replace(hour=9, minute=30, second=0), now.replace(hour=16, minute=0, second=0)
    if now.weekday() >= 5:
        return False, 1.0
    if now < o:
        return False, 0.0
    if now > c:
        return False, 1.0
    return True, max(0.03, (now - o) / (c - o))


# ================================================================ 저장소 (포트폴리오 등)
# GitHub 저장소의 'data' 브랜치에 저장 → 서버가 재시작돼도 유지, 앱 재배포도 일으키지 않음
def _gh():
    tok, repo = secret("GITHUB_TOKEN"), secret("GITHUB_REPO")
    return (tok, repo) if tok and repo else None


def _gh_req(method: str, url: str, **kw):
    import requests
    tok, _ = _gh()
    h = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    return requests.request(method, f"https://api.github.com{url}", headers=h, timeout=15, **kw)


def _gh_ensure_branch(repo: str) -> None:
    if _gh_req("GET", f"/repos/{repo}/branches/data").status_code == 200:
        return
    info = _gh_req("GET", f"/repos/{repo}").json()
    sha = _gh_req("GET", f"/repos/{repo}/git/ref/heads/{info['default_branch']}").json()["object"]["sha"]
    _gh_req("POST", f"/repos/{repo}/git/refs", json={"ref": "refs/heads/data", "sha": sha})


def store_load(name: str, default):
    """name: 'portfolio' | 'watchlist'"""
    if _gh():
        try:
            import base64
            _, repo = _gh()
            r = _gh_req("GET", f"/repos/{repo}/contents/userdata/{name}.json", params={"ref": "data"})
            if r.status_code == 200:
                return json.loads(base64.b64decode(r.json()["content"]).decode("utf-8"))
            return default
        except Exception:
            pass
    return load_json(APP_DIR / f"my_{name}.json", default)


def store_save(name: str, data) -> str:
    """저장 후 어디에 저장했는지 돌려줌."""
    if _gh():
        try:
            import base64
            _, repo = _gh()
            _gh_ensure_branch(repo)
            path = f"/repos/{repo}/contents/userdata/{name}.json"
            cur = _gh_req("GET", path, params={"ref": "data"})
            body = {"message": f"update {name}", "branch": "data",
                    "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1)
                                                .encode("utf-8")).decode()}
            if cur.status_code == 200:
                body["sha"] = cur.json()["sha"]
            r = _gh_req("PUT", path, json=body)
            if r.status_code in (200, 201):
                return "GitHub"
        except Exception:
            pass
    save_json(APP_DIR / f"my_{name}.json", data)
    return "서버 임시 파일"
