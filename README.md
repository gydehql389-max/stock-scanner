# 🚀 급등 스캐너 — 국내·미국 급등 후보 + 실시간 감시

폰 홈 화면에 추가해서 앱처럼 쓰는 주식 스캐너예요.

- **매일 장 마감 후** 국내(코스피·코스닥)와 미국 전체 상장주를 자동으로 훑어서 급등 후보를 점수 순으로 골라요.
- **장중에는** 후보 종목들의 현재가를 30초마다 받아서 "지금 막 돌파 중"인 종목을 맨 위에 띄워요.
- **매일 고른 종목이 실제로 올랐는지** 성적표로 자동 기록해요.

---

## 시장별 전략

### 🇰🇷 국내 — 복합 신호 전략
| 구분 | 내용 |
|---|---|
| 신호 | **60일 박스 상단 돌파** (종가가 직전 60거래일 최고가를 처음 넘은 날) |
| 임박 | 박스 상단 5% 이내 + 변동성 수축 상태 |
| 점수 | 변동성 수축 20 · 박스 폭 8 · 52주 신고가 근처 7 · 5/20/60일선 밀집 10 · 정배열 5 · 돌파 전 거래량 마름 8 · 돌파일 거래량 급증 12 · OBV 매집 15 · 지수 대비 상대강도 10 · 신선도 5 |
| 손절가 | 박스 상단의 −5% (박스 안으로 되밀리면 실패한 돌파) |
| 목표가 | 박스 상단 + 박스 높이 |

### 🇺🇸 미국 — 소형주 매집 + 횡보 돌파 전략
| 구분 | 내용 |
|---|---|
| 대상 | 주가 **$0.1 ~ $10** 종목만 (20일 평균 거래대금 50만 달러 이상) |
| 신호 | **5일선이 20일선을 상향 돌파** |
| 조건 | **조용한 횡보** — 최근 3개월 변동 폭이 그 종목 평소(최근 2년 중앙값)의 80% 이하 |
| 임박 | 5일선이 20일선 2% 이내 아래에서 상승 중 + 조용한 횡보 |
| 점수 | **매집 45** (OBV 상승 15 · 자금유입 CMF 15 · 횡보 중 거래량 실린 양봉 15) · 조용함 20 · 돌파일 거래량 15 · 112/224/448일선 15 · 양봉 5 |
| 손절가 | 20일선 −2% |
| 목표가 | 박스 상단 + 박스 높이 |

**공통 제외:** 신호일에 이미 15% 넘게 오른 종목, 우선주·스팩·리츠·ETF·워런트, 20일 평균 거래대금 5억원(미국 100만달러) 미만, 1,000원(1달러) 미만

### 백테스트
최근 약 3년 동안 같은 신호가 뜬 날 **다음 날 시가에 샀다고 가정**하고 계산해요.
- **5일 보유:** 5거래일 뒤 종가에 매도
- **손절·익절 규칙:** 손절가에 닿으면 손절, +10%에 닿으면 익절, 둘 다 아니면 5일 뒤 매도

두 방식 모두 "아무 날이나 샀을 때"와 비교하고, 지수가 20일선 위(상승장)일 때와 아래(하락장)일 때도 나눠서 보여줘요.

---

## 배포하기 (처음 한 번, 약 30분)

### 1단계. GitHub 저장소 만들기
1. https://github.com 가입 후 로그인
2. 오른쪽 위 **＋ → New repository**
3. 이름 `stock-scanner`, **Public** 선택 → **Create repository**
   - Public이면 자동 스캔 시간이 무제한 무료예요. 코드와 스캔 결과만 공개되고, 앱은 비밀번호로 잠가요.
   - 포트폴리오는 별도 `data` 브랜치에 저장돼요. Public 저장소라면 이것도 공개된다는 점은 참고하세요.

### 2단계. 파일 올리기
1. 저장소 화면에서 **uploading an existing file** 클릭
2. 압축 푼 `stock-scanner` 폴더 **안의 파일·폴더 전부**를 끌어다 놓기 → **Commit changes**

> **맥:** `.github` 폴더가 Finder에서 숨겨져 있으면 `Command + Shift + .` 을 누르세요.
> 그래도 안 되면 **Actions 탭 → set up a workflow yourself** 에서 이름을 `daily-scan.yml`로 하고
> `.github/workflows/daily-scan.yml` 내용을 붙여 넣으세요.

### 3단계. 자동 스캔 권한 켜기
**Settings → Actions → General** 맨 아래 **Workflow permissions → Read and write permissions** → Save

### 4단계. 첫 스캔 직접 돌리기
1. **Actions** 탭 → (처음이면 활성화 버튼)
2. 왼쪽 **매일 급등 후보 스캔** → **Run workflow** → `kr` → 실행
3. 처음에는 5년 치를 받느라 국내 20~40분, 미국(`us`) 1~2시간 걸려요.
   다음 날부터는 하루치만 받아서 훨씬 빨라요.

이후 평일 **16:40(국내)**, **다음 날 06:40(미국)** 에 자동으로 돌아가요.

### 5단계. 웹앱 배포
1. https://share.streamlit.io → **Continue with GitHub**
2. **Create app → Deploy a public app from GitHub**
3. Repository `내아이디/stock-scanner`, Branch `main`, Main file `app.py`
4. **Advanced settings → Secrets** 에 아래 내용 입력 (7·8단계 항목은 나중에 추가해도 돼요):
   ```toml
   APP_PASSWORD = "원하는비밀번호"

   # 7단계: 포트폴리오 저장
   GITHUB_TOKEN = "github_pat_..."
   GITHUB_REPO = "내아이디/stock-scanner"

   # 8단계: 한국투자증권 실시간 시세
   KIS_APP_KEY = "..."
   KIS_APP_SECRET = "..."
   ```
5. **Deploy** → 2~3분 뒤 앱이 열려요.
   (Secrets는 나중에 앱 화면 오른쪽 아래 **Manage app → ⋮ → Settings → Secrets** 에서 고칠 수 있어요)

### 6단계. 폰 홈 화면에 추가
- **아이폰(Safari):** 앱 주소 열기 → 공유 버튼 → **홈 화면에 추가**
- **안드로이드(Chrome):** 앱 주소 열기 → ⋮ → **홈 화면에 추가**

### 7단계. 포트폴리오가 지워지지 않게 (권장)
1. GitHub 오른쪽 위 프로필 → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**
2. Repository access: **Only select repositories → stock-scanner**
3. Permissions → Repository permissions → **Contents: Read and write**
4. 생성된 토큰(`github_pat_...`)을 5단계 Secrets의 `GITHUB_TOKEN`에, `GITHUB_REPO`에는 `내아이디/stock-scanner` 입력

### 8단계. 한국투자증권 실시간 시세 (권장)
키가 없으면 국내는 네이버(비공식, 거의 실시간), 미국은 야후(지연 가능)로 자동 대체돼요.
1. 한국투자증권 계좌 개설 (앱으로 비대면 개설 가능)
2. **KIS Developers** (https://apiportal.koreainvestment.com) 로그인 → **API 신청** → 실전투자 계좌 선택
3. 발급된 **App Key / App Secret** 을 5단계 Secrets에 입력
4. 미국 실시간 시세가 필요하면 한국투자증권 앱에서 **해외주식 실시간 시세 신청** (거래소별 조건·요금은 증권사 안내 확인)
- 앱키는 계좌와 연결된 열쇠예요. 다른 사람과 공유하지 말고, GitHub 파일에는 절대 적지 마세요 (Streamlit Secrets에만).

### (선택) 9단계. 텔레그램 알림
1. 텔레그램 **@BotFather** → `/newbot` → **토큰** 복사
2. 만든 봇에게 아무 메시지나 한 번 보내기
3. **@userinfobot** → 내 **Id** 숫자 복사
4. GitHub 저장소 **Settings → Secrets and variables → Actions → New repository secret**
   - `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`

---

## 앱 화면
| 탭 | 내용 |
|---|---|
| 🚀 급등 후보 | 오늘 후보 목록, 조건 조절, 종목 차트(박스·손절가·목표가), 백테스트 |
| ⚡ 실시간 감시 | 후보·임박 종목의 현재가로 실시간 재계산, 🔥 지금 돌파 중인 종목 표시, 장중 거래량 속도 |
| 📒 성적표 | 매일 고른 종목의 실제 5일 성과 |
| 🔍 종목 분석 | 아무 종목 차트·지표·재무 |
| 📊 비교 · 💼 포트폴리오 · 👀 시세판 | 종목 비교, 보유 종목 손익, 관심종목 시세 |

## 조건을 바꾸고 싶을 때
`strategies.py` 맨 위 숫자(`HORIZON`, `TARGET`, `MAX_SIGNAL_JUMP` 등)와 점수 함수(`score_kr`, `score_us`)를 고치면 돼요.
GitHub 웹에서 파일 → 연필 아이콘으로 바로 고칠 수 있어요.

## 알아둘 점
- 하루치 스캔은 종가 기준이에요. 장중 신호는 **⚡ 실시간 감시** 탭에서 확인하세요.
- 야후가 가끔 GitHub 서버 접속을 막으면 일부 종목이 빠질 수 있어요 (국내는 네이버로 재시도).
- 무료 서버라 한동안 안 쓰면 앱이 잠들어요. 다시 열 때 30초쯤 걸려요.
- 모든 신호·점수는 참고용이며 투자 권유가 아니에요.
