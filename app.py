"""주식 분석기 — 급등 후보 스캐너 + 실시간 감시 (모바일 웹앱)"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

import core

st.set_page_config(page_title="급등 스캐너", page_icon="🚀", layout="wide")

UP, DOWN = "#e5484d", "#3e63dd"   # 한국식: 상승 빨강, 하락 파랑
PERIODS = {"3개월": 92, "6개월": 183, "1년": 365, "3년": 1095, "5년": 1825}
BADGE = {"긍정": "🟢", "중립": "⚪", "주의": "🔴"}
MA_COLORS = {"MA5": "#f5a623", "MA20": "#2a9d8f", "MA60": "#95a5a6",
             "MA112": "#8e44ad", "MA224": "#2c3e50", "MA448": "#c0392b"}
CHART_MAS = {"kr": ("MA5", "MA20", "MA60"), "us": ("MA5", "MA20", "MA112", "MA224", "MA448")}
BOX_N = {"3개월": 63, "6개월": 126, "12개월": 252}
NOCHART = {"displayModeBar": False}


def kr_color(v):
    """한국식 등락 색: 상승 빨강, 하락 파랑"""
    return "red" if v and v > 0 else "blue" if v and v < 0 else "gray"


# ---------------------------------------------------------------- 비밀번호
def password_gate():
    pw = core.secret("APP_PASSWORD")
    if not pw or st.session_state.get("authed"):
        return
    st.title("🚀 급등 스캐너")
    typed = st.text_input("비밀번호", type="password")
    if typed == pw:
        st.session_state["authed"] = True
        st.rerun()
    elif typed:
        st.error("비밀번호가 달라요.")
    st.stop()


password_gate()

# ---------------------------------------------------------------- 사이드바
with st.sidebar:
    st.title("🚀 급등 스캐너")
    period_label = st.radio("분석·비교 기간", list(PERIODS), index=2, horizontal=True)
    days = PERIODS[period_label]
    if st.button("🔄 데이터 새로 받기", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    st.divider()
    st.caption(f"실시간 시세: 국내 {core.live_source('kr')} / 미국 {core.live_source('us')}")
    st.caption("모든 신호·점수는 참고용이며 투자 권유가 아니에요. 투자 판단과 책임은 본인에게 있어요.")

mk_label = st.segmented_control("시장", ["🇰🇷 국내", "🇺🇸 미국"], default="🇰🇷 국내",
                                label_visibility="collapsed") or "🇰🇷 국내"
MK = "kr" if "국내" in mk_label else "us"
CUR = "KRW" if MK == "kr" else "USD"
SCAN = core.load_scan(MK, "candidates")


def regime_line(data):
    if not data or not data.get("regime"):
        return
    parts = [f"**{n}** {r['chg']:+.2f}% {'🟢 20일선 위' if r['above20'] else '🔴 20일선 아래'}"
             for n, r in data["regime"].items()]
    st.markdown("  ·  ".join(parts))
    if not all(r["above20"] for r in data["regime"].values()):
        st.caption("⚠️ 지수가 20일선 아래예요. 하락장에서는 돌파가 실패하는 경우가 많아요 (백테스트의 하락장 성과 참고).")


regime_line(SCAN)

tab_scan, tab_live, tab_rec, tab_one, tab_cmp, tab_pf, tab_watch = st.tabs(
    ["🚀 급등 후보", "⚡ 실시간 감시", "📒 성적표", "🔍 종목 분석", "📊 비교", "💼 포트폴리오", "👀 시세판"])


def chips(items):
    """모바일에서도 한 줄에 여러 개 보이는 작은 숫자 상자. items: [(라벨, 값, 색 또는 None)]"""
    box = ("flex:1 1 28%;min-width:96px;border:1px solid rgba(128,128,128,.25);"
           "border-radius:10px;padding:6px 9px")
    html = "".join(
        f"<div style='{box}'><div style='font-size:.72rem;color:gray'>{l}</div>"
        f"<div style='font-size:1.05rem;font-weight:600;color:{c or 'inherit'}'>{v}</div></div>"
        for l, v, c in items)
    st.markdown(f"<div style='display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 8px'>{html}</div>",
                unsafe_allow_html=True)


def tone(v):
    return UP if v and v > 0 else DOWN if v and v < 0 else None


def pct_text(v):
    return "-" if v is None else f"{v:+.1f}%"


def candidate_chart(c, box_days):
    raw = core.load_prices(c["ticker"], c.get("code"), 365)
    if raw.empty:
        st.warning("차트 시세를 받아오지 못했어요.")
        return
    full = core.add_indicators(raw)
    df = full[full.index >= full.index[-1] - pd.Timedelta(days=300)]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.75, 0.25])
    fig.add_trace(go.Candlestick(
        x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
        increasing_line_color=UP, increasing_fillcolor=UP,
        decreasing_line_color=DOWN, decreasing_fillcolor=DOWN, name="주가", showlegend=False), 1, 1)
    for ma in CHART_MAS[MK]:
        fig.add_trace(go.Scatter(x=df.index, y=df[ma], name=ma.replace("MA", "") + "일",
                                 line=dict(color=MA_COLORS[ma], width=1.4)), 1, 1)
    sig = pd.Timestamp(c["signal_date"])
    before = full[full.index < sig].tail(box_days)
    if len(before) and c.get("boxhi") and c.get("boxlo"):
        fig.add_shape(type="rect", x0=before.index[0], x1=before.index[-1], y0=c["boxlo"], y1=c["boxhi"],
                      line=dict(color="rgba(120,120,120,0.7)", dash="dot"),
                      fillcolor="rgba(150,150,150,0.10)", row=1, col=1)
    for y, label, col in ((c.get("stop"), "손절", DOWN), (c.get("target"), "목표", UP)):
        if y:
            fig.add_hline(y=y, line=dict(color=col, dash="dash", width=1), row=1, col=1,
                          annotation_text=f"{label} {core.fmt_price(y, CUR)}", annotation_position="top left",
                          annotation_font_size=11, annotation_font_color=col)
    if c["type"] == "돌파" and sig in df.index:
        fig.add_trace(go.Scatter(x=[sig], y=[df.loc[sig, "Low"] * 0.97], mode="markers",
                                 marker=dict(symbol="triangle-up", size=14, color=UP),
                                 name="돌파", showlegend=False), 1, 1)
    vcol = [UP if cl >= op else DOWN for op, cl in zip(df["Open"], df["Close"])]
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], marker_color=vcol, showlegend=False), 2, 1)
    fig.update_layout(height=520, xaxis_rangeslider_visible=False, hovermode="x unified",
                      margin=dict(l=5, r=5, t=10, b=5), legend=dict(orientation="h", y=1.06, x=0))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    st.plotly_chart(fig, width="stretch", config=NOCHART)
    st.caption("점선 상자 = 돌파 전 박스권,  ▲ = 신호가 뜬 날,  파란 점선 = 손절가,  빨간 점선 = 1차 목표가 (박스 높이만큼 위)")


def stats_table(items):
    rows = []
    for g in items:
        s = g["stats"]
        if not s or not s.get("n"):
            rows.append({"조건": g["label"], "신호 수": 0})
            continue
        rows.append({"조건": g["label"], "신호 수": s["n"],
                     "5일 내 +10% 도달": s.get("hit10"), "5일 내 +20% 도달": s.get("hit20"),
                     "평균 최고상승": s.get("avg_max"),
                     "5일 보유 승률": s.get("win"), "5일 보유 평균": s.get("avg_hold"),
                     "손절·익절 규칙 평균": s.get("rule_avg"), "규칙 승률": s.get("rule_win")})
    cfg = {k: st.column_config.NumberColumn(format="%.1f%%") for k in
           ("5일 내 +10% 도달", "5일 내 +20% 도달", "5일 보유 승률", "규칙 승률")}
    cfg |= {k: st.column_config.NumberColumn(format="%+.2f%%") for k in
            ("평균 최고상승", "5일 보유 평균", "손절·익절 규칙 평균")}
    cfg["조건"] = st.column_config.TextColumn(pinned=True)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config=cfg)


# ================================================================ 0. 급등 후보
with tab_scan:
    if not SCAN:
        st.info("아직 스캔 결과가 없어요. GitHub의 Actions 탭에서 첫 스캔을 실행하면 여기에 나타나요 "
                "(README 4단계 참고).")
    else:
        st.caption(f"전략: **{SCAN['strategy']}**")
        with st.expander("⚙️ 조건 설정", expanded=False):
            kind = st.segmented_control("유형", ["돌파", "임박", "전체"], default="돌파",
                                        help="돌파: 최근 3거래일 안에 신호 발생 / 임박: 신호 직전") or "돌파"
            if MK == "us":
                period = st.radio("횡보 기간 (돌파 이전)", list(BOX_N), horizontal=True)
                width = st.slider("박스 폭 최대(%) — 기간 중 최고가÷최저가 (100이면 제한 없음)", 10, 100, 100, 5,
                                  help="스캐너가 이미 '평소보다 조용한 횡보'인 종목만 골라요. 더 좁히고 싶을 때만 줄이세요.")
                min_score = st.slider("최소 점수 (매집 중심)", 0, 100, 50, 5)
            else:
                period, width = "3개월", None
                min_score = st.slider("최소 점수", 0, 100, 50, 5,
                                      help="국내 전략은 점수가 핵심이에요. 50점 이상을 기본으로 추천해요.")
            min_vol = st.slider("거래량 (평소 대비 최소 배수)", 1.0, 5.0, 1.0, 0.5)
            fresh = st.radio("돌파 시점", ["최근 3일", "오늘만"], horizontal=True)
        n = BOX_N[period]
        cands = [c for c in SCAN["candidates"]
                 if (kind == "전체" or c["type"] == kind)
                 and c["score"] >= min_score and (c.get("vol_ratio") or 0) >= min_vol
                 and (fresh == "최근 3일" or c["days_ago"] == 0)
                 and (width is None or width >= 100 or (c.get(f"box{n}") is not None and c[f"box{n}"] <= width))]
        cond = (f"$0.1~$10 · 조용한 횡보{'' if width >= 100 else f'(폭 ≤{width}%)'} · " if MK == "us" else "")
        st.caption(f"{SCAN['data_date']} 종가 기준 · {SCAN['scanned']:,}종목 스캔 · {cond}"
                   f"점수 ≥{min_score} → **{len(cands)}종목**")
        if not cands:
            st.write("조건에 맞는 종목이 없어요. ⚙️ 조건 설정에서 기준을 낮춰 보세요.")
        else:
            money = "%,.0f" if MK == "kr" else "$%.2f"
            tbl = pd.DataFrame([{
                "종목": c["name"], "점수": c["score"], "현재가": c["price"], "등락": c["day_chg"],
                "신호": ("오늘" if c["days_ago"] == 0 else f"{c['days_ago']}일 전") if c["type"] == "돌파"
                else f"임박 {c['to_trigger']:.1f}%",
                "손절가": c.get("stop"), "목표가": c.get("target")} for c in cands])
            ev = st.dataframe(
                tbl, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                key=f"cand_{MK}",
                column_config={"종목": st.column_config.TextColumn(pinned=True),
                               "점수": st.column_config.NumberColumn(format="%.0f", width="small"),
                               "현재가": st.column_config.NumberColumn(format=money),
                               "등락": st.column_config.NumberColumn(format="%+.1f%%"),
                               "손절가": st.column_config.NumberColumn(format=money),
                               "목표가": st.column_config.NumberColumn(format=money)})
            sel = ev.selection.rows if ev and ev.selection else []
            c = cands[sel[0]] if sel else cands[0]
            st.markdown(f"### {c['name']}  <span style='font-size:0.65em;color:gray'>{c['ticker']}</span>",
                        unsafe_allow_html=True)
            if not sel:
                st.caption("표에서 종목을 누르면 그 종목으로 바뀌어요.")
            q = core.live_quote(c["ticker"], c.get("code"), c.get("exch"))
            price = q.get("price") or c["price"]
            pct = q.get("pct", c["day_chg"])
            sig_close = c["price"] / (1 + (c.get("since_signal") or 0) / 100)
            since = (price / sig_close - 1) * 100
            items = [(f"현재가 · {q.get('source', '종가')}", f"{core.fmt_price(price, CUR)} {pct_text(pct)}", tone(pct)),
                     ("점수", f"{c['score']:.0f}점", None),
                     ("신호 후 수익", pct_text(since), tone(since))]
            if c.get("stop"):
                items.append(("손절가", f"{core.fmt_price(c['stop'], CUR)} ({pct_text((c['stop'] / price - 1) * 100)})", DOWN))
            if c.get("target"):
                items.append(("1차 목표가", f"{core.fmt_price(c['target'], CUR)} ({pct_text((c['target'] / price - 1) * 100)})", UP))
            chips(items)
            for r in c["reasons"]:
                st.markdown(f"✅ {r}")
            candidate_chart(c, 60 if MK == "kr" else n)

        bt = core.load_scan(MK, "backtest")
        if bt:
            with st.expander("📊 이 전략, 과거에 실제로 통했을까? (백테스트)", expanded=False):
                st.caption(bt["note"])
                st.markdown("**조건별 성과**")
                stats_table([g for g in bt["groups"] if "period" not in g or g["period"] == period])
                st.markdown("**시장 국면별 성과**")
                stats_table(bt["regime"])
                st.markdown("**점수 구간별 성과**")
                stats_table(bt["score_buckets"])
                st.caption("맨 위 ‘아무 날이나 매수’보다 도달률·평균이 확실히 높아야 의미 있는 전략이에요. "
                           "과거 성과가 미래를 보장하진 않아요.")


# ================================================================ 실시간 감시
STATUS_ORDER = {"🔥": 0, "✅": 1, "⏳": 2, "↩": 3, "⚠": 4, "🚀": 5}


def live_status(c, q, progress):
    p = q.get("price")
    if not p:
        return "—", None, None
    lv = c["live"]
    closes = lv["closes19"]
    ma5 = (sum(closes[-4:]) + p) / 5
    ma20 = (sum(closes) + p) / 20
    pace = (q["volume"] / (lv["avgv20"] * progress)) if q.get("volume") and lv.get("avgv20") and progress else None
    pct = q.get("pct") or 0
    if pct >= 15:
        return f"🚀 급등 {pct:+.0f}%", ma5, pace
    if c.get("stop") and c["type"] == "돌파" and p < c["stop"]:
        return "⚠️ 손절 이탈", ma5, pace
    if MK == "us":
        above = ma5 > ma20
        if c["type"] == "임박":
            return ("🔥 지금 돌파" if above else f"⏳ 대기 {(ma20 / ma5 - 1) * 100:.1f}%"), ma5, pace
        return ("✅ 돌파 유지" if above else "↩️ 되밀림"), ma5, pace
    hi = lv.get("boxhi")
    if hi and p > hi:
        return ("🔥 지금 돌파" if c["type"] == "임박" else "✅ 돌파 유지"), ma5, pace
    if c["type"] == "임박":
        return f"⏳ 대기 {(hi / p - 1) * 100:.1f}%" if hi else "⏳ 대기", ma5, pace
    return "↩️ 되밀림", ma5, pace


with tab_live:
    if not SCAN:
        st.info("스캔 결과가 생기면 여기서 실시간 감시를 할 수 있어요.")
    else:
        pool_all = SCAN["candidates"]
        st.caption("🔥 지금 돌파: 임박 종목이 장중에 신호를 넘음 · ✅ 돌파 유지 · ⏳ 대기(신호까지 남은 %) · "
                   "↩️ 되밀림 · ⚠️ 손절 이탈 · 🚀 이미 15% 넘게 급등")
        st.caption(f"어젯밤 스캔에서 고른 **돌파·임박 종목 {len(pool_all)}개**의 현재가를 받아 "
                   "5일선·20일선·박스 상단을 실시간으로 다시 계산해요.")
        c1, c2 = st.columns(2)
        top_n = c1.select_slider("감시 종목 수 (점수 순)", [30, 50, 100, 200, 400],
                                 value=50 if not core.kis_conf() else 100)
        auto = c2.toggle("30초마다 자동 갱신", value=True)
        pool = sorted(pool_all, key=lambda c: -c["score"])[:top_n]

        @st.fragment(run_every="30s" if auto else None)
        def live_board():
            in_session, progress = core.session_progress(MK)
            items = tuple((c["ticker"], c.get("code"), c.get("exch")) for c in pool)
            with st.spinner("현재가 받는 중..."):
                quotes = core.live_quotes(items)
            rows = []
            for c in pool:
                q = quotes.get(c["ticker"]) or {}
                status, _, pace = live_status(c, q, progress)
                rows.append({"상태": status, "종목": c["name"], "현재가": q.get("price"), "등락": q.get("pct"),
                             "거래량 속도": pace, "점수": c["score"], "_c": c, "_src": q.get("source")})
            rows.sort(key=lambda r: (STATUS_ORDER.get(r["상태"][0], 9), -r["점수"]))
            cnt = lambda ch: sum(r["상태"].startswith(ch) for r in rows)
            chips([("🔥 지금 돌파 중", f"{cnt('🔥')}종목", UP), ("✅ 돌파 유지", f"{cnt('✅')}종목", None),
                   ("⚠️ 손절가 이탈", f"{cnt('⚠')}종목", DOWN)])
            srcs = {r["_src"] for r in rows if r["_src"]}
            state = f"장중 (정규장 {progress * 100:.0f}% 경과)" if in_session else "장 마감·장 시작 전 — 마지막 시세 기준"
            st.caption(f"{state} · 시세: {', '.join(sorted(srcs)) or '-'} · "
                       f"갱신 {pd.Timestamp.now(tz='Asia/Seoul'):%H:%M:%S}")
            df = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows])
            ev = st.dataframe(
                df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                key=f"live_{MK}",
                column_config={"상태": st.column_config.TextColumn(pinned=True),
                               "현재가": st.column_config.NumberColumn(format="%,.0f" if MK == "kr" else "$%.2f"),
                               "등락": st.column_config.NumberColumn(format="%+.2f%%"),
                               "종목": st.column_config.TextColumn(width="small"),
                               "거래량 속도": st.column_config.NumberColumn(
                                   format="%.1f배", help="지금까지 거래량을 장 경과시간 기준으로 환산해 평소(20일 평균)와 비교"),
                               "점수": st.column_config.NumberColumn(format="%.0f", width="small")})
            sel = ev.selection.rows if ev and ev.selection else []
            if sel:
                c = rows[sel[0]]["_c"]
                st.markdown(f"**{c['name']}** — " + " · ".join(c["reasons"][:4]))
                if c.get("stop"):
                    st.caption(f"손절가 {core.fmt_price(c['stop'], CUR)} / 1차 목표가 {core.fmt_price(c['target'], CUR)}")

        live_board()
        if not core.kis_conf():
            st.caption("💡 한국투자증권 Open API 키를 등록하면 증권사 실시간 시세로 바뀌고 더 많은 종목을 감시할 수 있어요 (README 8단계).")


# ================================================================ 성적표
with tab_rec:
    hist = core.load_scan(MK, "history") or []
    done = [e for e in hist if e.get("done")]
    pend = [e for e in hist if not e.get("done")]
    st.caption("매일 스캔에서 기본 조건을 통과한 **돌파 종목**을 자동으로 기록하고, "
               "다음 날 시가에 샀다면 5거래일 동안 어땠는지 실제 결과를 채워 넣어요.")
    if not hist:
        st.info("아직 기록이 없어요. 스캔이 며칠 쌓이면 여기에 실전 성적이 나타나요.")
    else:
        if done:
            d = pd.DataFrame(done)
            chips([("완료된 기록", f"{len(d)}건", None),
                   ("5일 내 +10% 도달", f"{(d['max_up'] >= 10).mean() * 100:.0f}%", None),
                   ("5일 보유 승률", f"{(d['hold'] > 0).mean() * 100:.0f}%", None),
                   ("5일 보유 평균", f"{d['hold'].mean():+.2f}%", tone(d['hold'].mean())),
                   ("손절·익절 규칙 평균", f"{d['rule'].mean():+.2f}%", tone(d['rule'].mean()))])
            st.dataframe(d[["date", "name", "score", "max_up", "hold", "rule"]].rename(columns={
                "date": "신호일", "name": "종목", "score": "점수", "max_up": "5일 최고상승",
                "hold": "5일 보유", "rule": "규칙 매매"}), hide_index=True, width="stretch",
                column_config={"종목": st.column_config.TextColumn(pinned=True),
                               "점수": st.column_config.NumberColumn(format="%.0f"),
                               **{k: st.column_config.NumberColumn(format="%+.1f%%")
                                  for k in ("5일 최고상승", "5일 보유", "규칙 매매")}})
        if pend:
            st.markdown(f"**결과 기다리는 중 ({len(pend)}건)**")
            st.dataframe(pd.DataFrame(pend)[["date", "name", "score", "close"]].rename(columns={
                "date": "신호일", "name": "종목", "score": "점수", "close": "신호일 종가"}),
                hide_index=True, width="stretch")


# ================================================================ 1. 종목 분석
with tab_one:
    query = st.text_input("종목 검색", value="삼성전자", key="q_one")
    if query.strip():
        s = core.resolve(query)
        with st.spinner(f"{s['name']} 시세 받는 중..."):
            raw = core.load_prices(s["ticker"], s["code"], days)
            info = core.load_info(s["ticker"])
        if raw.empty:
            st.error(f"'{query}' 시세를 찾지 못했어요. 종목명·코드를 확인하거나 인터넷 연결을 확인해 주세요.")
        else:
            cur = s["currency"] or core.guess_currency(s["ticker"], info)
            full = core.add_indicators(raw)
            df = full[full.index >= full.index[-1] - pd.Timedelta(days=days)]
            last, prev = df["Close"].iloc[-1], df["Close"].iloc[-2]
            chg = last - prev

            name = info.get("longName") or info.get("shortName") or s["name"]
            st.subheader(f"{s['name']}  ·  {s['ticker']}")
            if name != s["name"]:
                st.caption(name)

            stats = core.risk_stats(df["Close"])
            m = st.columns(5)
            m[0].metric("현재가", core.fmt_price(last, cur),
                        f"{chg:+,.0f} ({chg/prev*100:+.2f}%)" if cur == "KRW" else f"{chg:+,.2f} ({chg/prev*100:+.2f}%)",
                        delta_color=kr_color(chg))
            m[1].metric(f"{period_label} 수익률", f"{stats['수익률']:+.1f}%")
            m[2].metric("기간 최고가", core.fmt_price(df["High"].max(), cur))
            m[3].metric("기간 최저가", core.fmt_price(df["Low"].min(), cur))
            m[4].metric("최대낙폭", f"{stats['최대낙폭']:.1f}%")
            lq = core.live_quote(s["ticker"], s["code"])
            if lq.get("price"):
                st.caption(f"⚡ 실시간 {core.fmt_price(lq['price'], cur)} ({lq.get('pct', 0):+.2f}%) · "
                           f"{lq.get('source')} {lq.get('time')}")
            st.caption(f"차트 기준일 {df.index[-1]:%Y-%m-%d}  ·  빨강=상승, 파랑=하락")

            # ---- 차트
            opts = st.multiselect("차트에 표시", list(MA_COLORS) + ["볼린저밴드"],
                                  default=["MA5", "MA20", "MA112", "MA224", "MA448"])
            fig = make_subplots(rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.03,
                                row_heights=[0.52, 0.14, 0.17, 0.17],
                                subplot_titles=("", "거래량", "RSI (14)", "MACD"))
            fig.add_trace(go.Candlestick(
                x=df.index, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"],
                increasing_line_color=UP, increasing_fillcolor=UP,
                decreasing_line_color=DOWN, decreasing_fillcolor=DOWN, name="주가"), 1, 1)
            for ma, col in MA_COLORS.items():
                if ma in opts:
                    fig.add_trace(go.Scatter(x=df.index, y=df[ma], name=ma,
                                             line=dict(color=col, width=1.3)), 1, 1)
            if "볼린저밴드" in opts:
                fig.add_trace(go.Scatter(x=df.index, y=df["BB_up"], name="밴드 상단",
                                         line=dict(color="#aaa", width=1, dash="dot")), 1, 1)
                fig.add_trace(go.Scatter(x=df.index, y=df["BB_dn"], name="밴드 하단",
                                         line=dict(color="#aaa", width=1, dash="dot"),
                                         fill="tonexty", fillcolor="rgba(170,170,170,0.08)"), 1, 1)
            vcol = [UP if c >= o else DOWN for o, c in zip(df["Open"], df["Close"])]
            fig.add_trace(go.Bar(x=df.index, y=df["Volume"], marker_color=vcol,
                                 name="거래량", showlegend=False), 2, 1)
            fig.add_trace(go.Scatter(x=df.index, y=df["RSI"], name="RSI",
                                     line=dict(color="#8e44ad", width=1.3), showlegend=False), 3, 1)
            for lv in (30, 70):
                fig.add_hline(y=lv, line=dict(color="#bbb", dash="dash", width=1), row=3, col=1)
            fig.add_trace(go.Bar(x=df.index, y=df["Hist"], showlegend=False,
                                 marker_color=[UP if h >= 0 else DOWN for h in df["Hist"]]), 4, 1)
            fig.add_trace(go.Scatter(x=df.index, y=df["MACD"], name="MACD",
                                     line=dict(color="#222", width=1.2), showlegend=False), 4, 1)
            fig.add_trace(go.Scatter(x=df.index, y=df["Signal"], name="시그널",
                                     line=dict(color="#f5a623", width=1.2), showlegend=False), 4, 1)
            fig.update_layout(height=820, xaxis_rangeslider_visible=False, hovermode="x unified",
                              margin=dict(l=10, r=10, t=30, b=10),
                              legend=dict(orientation="h", y=1.02, x=0))
            fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

            left, right = st.columns([1, 1])
            # ---- 기술적 신호
            with left:
                st.markdown("#### 기술적 신호 요약")
                sig = core.signals(full)
                score = sum({"긍정": 1, "주의": -1}.get(j, 0) for _, j, _ in sig)
                mood = "우호적" if score >= 2 else "부담스러움" if score <= -2 else "혼조"
                st.info(f"종합: **{mood}** (긍정 {sum(j=='긍정' for _,j,_ in sig)} · "
                        f"주의 {sum(j=='주의' for _,j,_ in sig)})")
                for k, j, desc in sig:
                    st.markdown(f"{BADGE[j]} **{k}** — {desc}")

            # ---- 가치 지표
            with right:
                st.markdown("#### 가치·재무 지표")
                roe = info.get("returnOnEquity")
                dy = info.get("dividendYield")
                if dy is not None and dy > 1:   # yfinance 버전에 따라 %로 오기도 함
                    dy = dy / 100
                rows = [
                    ("시가총액", core.fmt_big(info.get("marketCap"), cur)),
                    ("PER (주가수익비율)", core.fmt_num(info.get("trailingPE"), 1, "배")),
                    ("예상 PER", core.fmt_num(info.get("forwardPE"), 1, "배")),
                    ("PBR (주가순자산비율)", core.fmt_num(info.get("priceToBook"), 2, "배")),
                    ("ROE (자기자본이익률)", core.fmt_num(roe * 100 if roe is not None else None, 1, "%")),
                    ("배당수익률", core.fmt_num(dy * 100 if dy is not None else None, 2, "%")),
                    ("52주 최고 / 최저", f"{core.fmt_price(info.get('fiftyTwoWeekHigh'), cur)} / "
                                       f"{core.fmt_price(info.get('fiftyTwoWeekLow'), cur)}"),
                    ("업종", info.get("industry") or info.get("sector") or "-"),
                ]
                st.dataframe(pd.DataFrame(rows, columns=["항목", "값"]),
                             hide_index=True, width="stretch")
                st.caption("PER·PBR이 낮을수록 이익·자산 대비 싸게 거래되는 편이에요. "
                           "‘-’는 데이터 제공처에 값이 없는 경우예요.")

            fin = core.load_financials(s["ticker"])
            if not fin.empty:
                st.markdown("#### 연간 실적 추이")
                unit, div = ("억원", 1e8) if cur == "KRW" else ("백만 달러", 1e6)
                ffig = go.Figure()
                for col, c in zip(fin.columns, ["#2a9d8f", "#f5a623", "#8e44ad"]):
                    ffig.add_trace(go.Bar(x=fin.index, y=fin[col] / div, name=col, marker_color=c))
                ffig.update_layout(barmode="group", height=340, yaxis_title=unit,
                                   margin=dict(l=10, r=10, t=10, b=10),
                                   legend=dict(orientation="h", y=1.1))
                st.plotly_chart(ffig, width="stretch", config={"displayModeBar": False})


# ================================================================ 2. 종목 비교
with tab_cmp:
    st.caption("쉼표로 구분해 최대 6개까지 입력하세요. 시작일을 100으로 맞춰 수익률을 비교해요.")
    cmp_text = st.text_input("비교할 종목", value="삼성전자, SK하이닉스, 에이피알", key="q_cmp")
    items = [t.strip() for t in cmp_text.split(",") if t.strip()][:6]
    if items:
        lines, table = go.Figure(), []
        with st.spinner("시세 받는 중..."):
            for it in items:
                s = core.resolve(it)
                raw = core.load_prices(s["ticker"], s["code"], days)
                if raw.empty:
                    st.warning(f"'{it}' 시세를 찾지 못해 제외했어요.")
                    continue
                c = raw["Close"][raw.index >= raw.index[-1] - pd.Timedelta(days=days)]
                lines.add_trace(go.Scatter(x=c.index, y=c / c.iloc[0] * 100, name=s["name"]))
                info = core.load_info(s["ticker"])
                st_ = core.risk_stats(c)
                roe = info.get("returnOnEquity")
                table.append({"종목": s["name"],
                              f"{period_label} 수익률(%)": round(st_["수익률"], 1),
                              "연 변동성(%)": round(st_["변동성"], 1),
                              "최대낙폭(%)": round(st_["최대낙폭"], 1),
                              "PER": info.get("trailingPE"), "PBR": info.get("priceToBook"),
                              "ROE(%)": round(roe * 100, 1) if roe is not None else None})
        if table:
            lines.add_hline(y=100, line=dict(color="#bbb", dash="dash", width=1))
            lines.update_layout(height=460, hovermode="x unified", yaxis_title="시작일 = 100",
                                margin=dict(l=10, r=10, t=10, b=10),
                                legend=dict(orientation="h", y=1.08))
            st.plotly_chart(lines, width="stretch", config={"displayModeBar": False})
            st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch",
                         column_config={"PER": st.column_config.NumberColumn(format="%.1f"),
                                        "PBR": st.column_config.NumberColumn(format="%.2f")})
            st.caption("변동성이 클수록 주가 등락이 심하고, 최대낙폭은 기간 중 고점 대비 가장 크게 떨어진 폭이에요.")


# ================================================================ 3. 포트폴리오
with tab_pf:
    st.caption("보유 종목을 입력하고 **저장**을 누르면 기록돼요. "
               + ("GitHub에 저장돼서 서버가 재시작돼도 유지돼요." if core._gh() else
                  "⚠️ GitHub 저장 설정 전이라 서버가 재시작되면 지워질 수 있어요 (README 7단계)."))
    if "pf_saved" not in st.session_state:
        st.session_state["pf_saved"] = core.store_load("portfolio", [])
    saved = st.session_state["pf_saved"]
    base = pd.DataFrame(saved or [{"종목": "삼성전자", "매수가": 70000.0, "수량": 10}],
                        columns=["종목", "매수가", "수량"])
    edited = st.data_editor(
        base, num_rows="dynamic", width="stretch", key="pf_editor",
        column_config={"종목": st.column_config.TextColumn(help="종목명·코드·티커"),
                       "매수가": st.column_config.NumberColumn(help="1주당 평균 매수가 (해외는 달러)", min_value=0),
                       "수량": st.column_config.NumberColumn(min_value=0, step=1)})
    if st.button("💾 저장"):
        clean = edited.dropna(subset=["종목"])
        recs = clean.to_dict("records")
        where = core.store_save("portfolio", recs)
        st.session_state["pf_saved"] = recs
        st.success(f"저장했어요 ({where}).")

    rows = edited.dropna(subset=["종목", "매수가", "수량"])
    if len(rows):
        fx = core.usd_krw()
        out = []
        with st.spinner("현재가 조회 중..."):
            resolved = [core.resolve(str(r["종목"])) for _, r in rows.iterrows()]
            pq = core.live_quotes(tuple((x["ticker"], x["code"], None) for x in resolved))
            for (_, r), s in zip(rows.iterrows(), resolved):
                q = pq.get(s["ticker"]) or {}
                cur = s["currency"] or ("KRW" if s["ticker"].endswith((".KS", ".KQ")) else "USD")
                if not q:
                    out.append({"종목": s["name"], "통화": cur, "현재가": None})
                    continue
                cost, value = r["매수가"] * r["수량"], q["price"] * r["수량"]
                rate = 1.0 if cur == "KRW" else (fx or float("nan"))
                out.append({"종목": s["name"], "통화": cur, "수량": r["수량"],
                            "매수가": r["매수가"], "현재가": q["price"],
                            "평가손익": value - cost,
                            "수익률(%)": (value / cost - 1) * 100 if cost else None,
                            "평가금액(원)": value * rate, "매수금액(원)": cost * rate})
        res = pd.DataFrame(out)
        ok = res.dropna(subset=["현재가"]) if "현재가" in res else res
        if len(ok) and ok["평가금액(원)"].notna().any():
            tv, tc = ok["평가금액(원)"].sum(), ok["매수금액(원)"].sum()
            k = st.columns(3)
            k[0].metric("총 평가금액", f"{tv:,.0f}원")
            k[1].metric("총 평가손익", f"{tv - tc:+,.0f}원")
            k[2].metric("총 수익률", f"{(tv / tc - 1) * 100:+.2f}%" if tc else "-")
            if fx and (ok["통화"] != "KRW").any():
                st.caption(f"해외 종목은 환율 {fx:,.1f}원/달러로 환산했어요.")
        c1, c2 = st.columns([3, 2])
        with c1:
            st.dataframe(res, hide_index=True, width="stretch",
                         column_config={c: st.column_config.NumberColumn(format="%,.0f")
                                        for c in ["평가손익", "평가금액(원)", "매수금액(원)"]}
                         | {"수익률(%)": st.column_config.NumberColumn(format="%+.2f"),
                            "현재가": st.column_config.NumberColumn(format="%,.2f"),
                            "매수가": st.column_config.NumberColumn(format="%,.2f")})
        with c2:
            if len(ok) and ok["평가금액(원)"].notna().any():
                pie = go.Figure(go.Pie(labels=ok["종목"], values=ok["평가금액(원)"], hole=0.5))
                pie.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10),
                                  title=dict(text="종목 비중", x=0.5, y=0.5, xanchor="center"))
                st.plotly_chart(pie, width="stretch", config={"displayModeBar": False})
        bad = res[res["현재가"].isna()]["종목"].tolist() if "현재가" in res else []
        if bad:
            st.warning("현재가를 못 받아온 종목: " + ", ".join(bad))


# ================================================================ 4. 관심종목 시세판
with tab_watch:
    if "wl_saved" not in st.session_state:
        st.session_state["wl_saved"] = core.store_load("watchlist", ["삼성전자", "SK하이닉스", "에이피알", "AAPL", "NVDA"])
    wl_saved = st.session_state["wl_saved"]
    wl_text = st.text_input("관심종목 (쉼표로 구분)", value=", ".join(wl_saved), key="q_watch")
    wl = [t.strip() for t in wl_text.split(",") if t.strip()]
    if wl != wl_saved:
        core.store_save("watchlist", wl)
        st.session_state["wl_saved"] = wl
    auto_w = st.toggle("30초마다 자동 새로고침", value=True, key="watch_auto")

    @st.fragment(run_every="30s" if auto_w else None)
    def board():
        cols = st.columns(4)
        res = [core.resolve(it) for it in wl]
        quotes = core.live_quotes(tuple((s["ticker"], s["code"], None) for s in res))
        for i, s in enumerate(res):
            q = quotes.get(s["ticker"]) or {}
            cur = s["currency"] or ("KRW" if s["ticker"].endswith((".KS", ".KQ")) else "USD")
            with cols[i % 4].container(border=True):
                if not q:
                    st.markdown(f"**{s['name']}**")
                    st.caption("시세 없음")
                    continue
                st.metric(s["name"], core.fmt_price(q["price"], cur),
                          f"{q['pct']:+.2f}%", delta_color=kr_color(q["pct"]))
                st.caption(f"{q.get('source', '')} · {q.get('time', '')}")
        st.caption(f"마지막 갱신: {pd.Timestamp.now(tz='Asia/Seoul'):%H:%M:%S}")

    board()
