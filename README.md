# 급할 때 하차 추천 — 버스 정류장 화장실 서비스

버스를 타고 가다 화장실이 급할 때, **어느 정류장에서 내려야 화장실에 가장 빨리 도착하는지** 추천하는 서비스입니다.
(엔지니어링 DB 기말 프로젝트)

> 다음 정류장에서 내리면 도보 10분, 두 정거장 뒤에서 내리면 도보 2분 → 무조건 가까운 정류장이 답이 아니다.
> **총 예상 소요시간 = 버스 이동시간 + 하차 후 도보시간** 이 가장 짧은 정류장–화장실 조합을 추천한다.

**설계 원칙: 모든 사용자는 급하다.** 앱을 열면 아무것도 누르지 않아도
위치 확인 → 타고 있는 버스·방금 지난 정류장 자동 추측 → 하차 추천까지 진행된다.
추측이 틀렸을 때만 버스 번호를 한 번 누른다.

## 화면 구성

| 탭 | 역할 |
|---|---|
| **🚻 급할지도** (메인) | 실시간 위치로 버스·정류장 자동 추측 → 바로 추천. 버스가 움직이면 계속 갱신 |
| 버스 직접 선택 | 위치를 못 쓸 때: 노선 검색 → 현재 정류장 선택 → 조건(반경·정류장 수·필수 시설·기준 시각) → 추천 |
| 정류장 주변 | 보조 기능: 정류장(검색/내 위치) 반경 300m·500m·1km 화장실, 거리순, 시설 필터 |

## 폴더 구조

```
엔지니어링 DB 기말 플젝/
├─ backend/                       Python Flask — REST API (+ 빌드된 React 화면 제공)
│  ├─ app.py                      API 라우트, CORS
│  ├─ recommend.py                ★ 최적 하차 정류장 추천 알고리즘 (추정 모델 상수 포함)
│  ├─ trip_guess.py               ★ 실시간 위치 → 타고 있는 노선·지난 정류장 추측
│  ├─ formatters.py               DB 행 → JSON 규칙 (NULL·운영시간 보완값·자정 넘김)
│  ├─ repositories/
│  │  ├─ mock_repository.py       엑셀 변환 JSON 조회 (DB 없이 시연)
│  │  └─ mysql_repository.py      팀원 MySQL 조회 (ST_Distance_Sphere, JOIN)
│  └─ mock_data/                  엑셀 → JSON (scripts/excel_to_json.py 가 생성)
├─ web/                           React + Vite + Capacitor (웹·PWA·안드로이드·iOS 공용 코드)
│  ├─ src/pages/QuickPage.jsx     🚻 급할지도 (메인)
│  ├─ src/pages/RecommendPage.jsx 버스 직접 선택
│  ├─ src/pages/NearbyPage.jsx    정류장 주변
│  ├─ src/components/             추천 결과 카드·지도 표시, 화장실 상세 등
│  ├─ src/lib/                    카카오맵 로더, 위치(GPS·시연), 표시 규칙
│  ├─ android/  ios/              Capacitor 네이티브 프로젝트
│  └─ capacitor.config.json
├─ sql/
│  ├─ restroom_bus_db_full.sql    팀원 DB (스키마 + 데이터)
│  ├─ api_queries.sql             API가 쓰는 SQL (DB에서 직접 검증용, 7번 = 추천)
│  └─ schema_reference.sql        참고용 스키마
├─ scripts/excel_to_json.py       엑셀 → mock JSON (컬럼 검증 포함)
└─ data/                          최종 전처리 엑셀
```

## 1. 처음 준비 (1회)

필요한 것: Python 3.10+, Node.js 20+

```bash
pip install -r requirements.txt
```

```bash
cd web && npm install
```

- 루트 `.env` (서버용): `DATA_SOURCE=mock` 그대로 두면 DB 없이 동작. MySQL 비밀번호도 여기에만 둔다.
- `web/.env` (화면용): `VITE_KAKAO_JS_KEY=카카오 JavaScript 키`

### 카카오 개발자 콘솔 — 등록할 주소 (앱 > 플랫폼 키 > JavaScript 키 > JavaScript SDK 도메인)

| 주소 | 언제 필요 |
|---|---|
| `http://localhost:5000` | Flask가 화면까지 제공할 때 (등록 완료) |
| `http://localhost:5173` | 화면 개발 서버(`npm run dev`) 쓸 때 |
| `https://localhost` | **안드로이드 앱** (Capacitor WebView 주소) |

iOS 앱(`capacitor://localhost`)은 아래 7번 참고.

## 2. 실행

**가장 간단 (시연용)** — 화면을 빌드해서 Flask 하나로 실행:

```bash
cd web && npm run build
```

```bash
python -m backend.app
```

→ http://localhost:5000

**화면 개발할 때** — Flask를 켠 상태에서 다른 터미널로:

```bash
cd web && npm run dev
```

→ http://localhost:5173 (코드 저장하면 바로 반영, `/api`는 Flask로 자동 전달)

## 3. 시연 순서

1. 접속 → **🚻 급할지도** 탭이 바로 열리고 위치 확인 시작
2. 교실에서는 버스를 탈 수 없으므로 아래 **"시연 모드 (241번 버스 탑승 가정)"** 클릭
   - 241번 노선 정류장을 따라 1.5초마다 가짜 위치를 보냄
   - 처음엔 "같은 길을 지나는 노선이 여러 개" → 이동할수록 **241번 확신 높음**으로 바뀜
   - '방금 지난 정류장'이 학동역 → 논현동고개 → 언주역 → 삼정호텔로 자동 갱신
3. 추천 카드: **"여기서 내리세요: 신논현역3번출구"** — 버스 약 3분 + 도보 약 2분 = 약 5분,
   "다음 정류장(삼정호텔, 도보 약 10분)에서 내릴 때보다 약 6분 빠름"
4. 아래 **정류장별 비교** 막대(파랑=버스, 주황=도보)로 왜 그 정류장인지 설명
5. 지도: 현재 정류장 → 추천 정류장 버스 경로(진한 파랑), 도보 직선(주황 점선), 추천 화장실(큰 주황 WC)
6. 화장실 누르기 → 상세정보 (운영시간·시설·변기 개수, NULL은 "미확인")
7. **버스 직접 선택** 탭에서 기준 시각을 23:30으로 바꾸면 운영 종료 화장실이 빠지는 것도 보여줄 수 있음

## 4. 추천 알고리즘 (backend/recommend.py)

1. `route_stop.stop_sequence` 로 현재 정류장 **이후** 정류장 N개 추출 (= 진행 방향)
   - 같은 정류장을 두 번 지나는 노선도 순번 기준이라 순서대로 처리
   - 순환 노선(첫·끝 정류장이 같은 곳)은 끝 다음에 처음 정류장들을 이어 붙임
2. 후보 정류장마다 반경 500m 화장실 (`ST_Distance_Sphere`) + 필수 시설 필터
3. 시간 추정
   - 버스: 정류장 간 **실제 도로 거리**(`route_stop.road_dist_m`, 서울시 노선정보조회 API) ÷ **실측 운행 속도 13.5km/h**
     (서울시 실시간 버스 위치로 잰 정차·신호 포함 속도. 도로 거리가 없는 구간만 직선거리 × 1.25)
   - 도보: 직선거리 × **1.44**(T map 보행 경로 300쌍으로 잰 우회 계수) ÷ 4km/h
   - 웹·SQL(Q8, `sp_recommend_stop`)·분석(`analysis/simulation.py`)이 모두 같은 식
4. 운영시간 판정: 운영 중 / 운영 종료(제외) / 확인 필요(보완값일 수 있음) / 미확인
5. **총 예상시간 최소** 조합 추천 + "운영시간이 확인된 곳 중 최적"도 따로 제시

> ⚠ 실시간 버스 위치·도보 경로 API를 연동하지 않았으므로 **추정 소요시간 기반 추천**이며 실제 최단 도착시간을 보장하지 않는다. 화면에도 항상 표시한다.
> 상수는 `recommend.py` 상단에서 조정.

## 5. 버스·정류장 자동 추측 (backend/trip_guess.py)

1. 마지막 위치 반경 300m 정류장을 지나는 노선이 후보 (`bus_stop` → `route_stop`)
2. 노선별로 정류장을 순서대로 이은 선에 위치를 투영 → 가장 가까운 구간 = 지금 지나는 구간 → 구간 시작 정류장 = **방금 지난 정류장**
3. 이전 위치들이 그 구간 **뒤쪽**에 있으면 방향 일치, **앞쪽**이면 반대 방향(벌점)
4. 점수 순으로 노선 후보 정렬. 정지 상태(이동 40m 미만)면 방향을 모르므로 "방향 바꾸기" 버튼 제공
5. 같은 도로를 달리는 노선은 구분 불가 → 후보 버튼 한 번으로 선택 (갈림길을 지나면 자동으로 확신 높아짐)

새 테이블 없이 기존 7개 테이블만 사용. 정류장–화장실은 FK 없이 좌표 반경으로만 연결.

## 6. REST API

| 메서드·경로 | 설명 |
|---|---|
| `POST /api/trip/guess` body `{"points":[{"lat","lng"},...]}` | 위치 → 노선 후보·지난 정류장 |
| `GET /api/routes?keyword=241` | 노선 검색 |
| `GET /api/routes/{routeId}/stops` | 노선 경유 정류장 (순번순) |
| `GET /api/routes/{routeId}/recommendation?from_seq=62&max_stops=10&radius=500&filters=accessible&include_current=1&at=23:30` | ★ 하차 추천 |
| `GET /api/bus-stops?keyword=` / `GET /api/bus-stops/nearby?lat=&lng=` | 정류장 검색 / 내 위치 주변 정류장 |
| `GET /api/bus-stops/{stopId}/nearby-restrooms?radius=500&filters=` | 정류장 주변 화장실 (보조) |
| `GET /api/restrooms/{id}?stopId=` | 화장실 상세 |

## 7. PWA · 안드로이드 · iOS

### PWA (홈 화면에 설치)
`npm run build` 결과물에 manifest·서비스워커가 포함된다. https(또는 localhost)로 열면 크롬 주소창의 설치 버튼 / 사파리 "홈 화면에 추가"로 설치. API와 지도는 항상 인터넷으로 받는다(실시간 데이터).

### 안드로이드
필요: **Android Studio** (JDK 포함). 이 PC에는 아직 없음.

1. 휴대폰이 PC 서버에 접속할 수 있게 `web/.env` 에 `VITE_API_BASE=http://<PC 내부 IP>:5000` (같은 와이파이). 루트 `.env` 에 `FLASK_HOST=0.0.0.0` 추가 후 서버 재시작 (휴대폰에서 접속 허용)
2. 카카오 콘솔에 `https://localhost` 등록
3. 빌드 → Android Studio 열기 → ▶ 실행

```bash
cd web && npm run cap:android
```

설정해 둔 것: 위치 권한(`ACCESS_FINE/COARSE_LOCATION`), http 서버 접속 허용(`cleartext`), 네이티브 HTTP(`CapacitorHttp`, CORS 우회)

### iOS
필요: **맥(Mac) + Xcode** — 윈도우에서는 빌드 불가.

```bash
cd web && npm run cap:ios
```

설정해 둔 것: 위치 권한 문구(`NSLocationWhenInUseUsageDescription`), 내부망 http 허용(`NSAllowsLocalNetworking`)

### 카카오맵이 앱(WebView)에서 되는지 — 확인 결과
카카오 SDK 서버에 앱이 보내는 주소를 흉내 내 요청해 봄:

| 앱 주소 | 결과 | 조치 |
|---|---|---|
| `http://localhost:5000` (웹) | ✅ 통과 | — |
| `https://localhost` (안드로이드) | ❌ 도메인 미등록 | 콘솔에 `https://localhost` 등록하면 해결 |
| 주소 없음 (iOS가 보통 이렇게 보냄) | ✅ 통과 | — |
| `capacitor://localhost` (iOS가 주소를 보낼 경우) | ❌ | 콘솔은 http/https만 등록 가능 → 실제 아이폰에서 확인 필요 |

실기기에서 지도가 안 뜨면 앱 화면에 **카카오에 등록해야 할 주소**가 그대로 표시되도록 해 두었다.
iOS에서 막히면 대안: 화면을 https 서버에 배포하고 `capacitor.config.json` 의 `server.url` 로 그 주소를 불러오기.

## 8. MySQL 연동 (팀원 DB)

팀원 스키마(`sql/restroom_bus_db_full.sql`)는 테이블·컬럼명이 엑셀과 **동일**해서 코드 수정 없이 연결된다.

1. MySQL Workbench → File → Run SQL Script → `sql/restroom_bus_db_full.sql` 실행
2. 루트 `.env`:
   ```
   DATA_SOURCE=mysql
   MYSQL_USER=root
   MYSQL_PASSWORD=(본인 비밀번호)
   MYSQL_DATABASE=restroom_bus_db
   ```
3. 서버 재시작 → 상단 배지가 "MySQL 연동"
4. 검증: `sql/api_queries.sql` 7번 쿼리 결과와 화면 추천 결과 비교

팀원 DB 차이점 처리: `open_time/close_time` 이 TIME이고 자정을 넘기면 `25:00` 으로 저장 → 화면에서는 "05:00~01:00(익일)" 로 통일.

## 9. 엑셀이 바뀌었을 때 (Mock 데이터 갱신)

```bash
python scripts/excel_to_json.py "새 엑셀 경로.xlsx"
```

컬럼을 이름으로 읽고, 필요한 컬럼이 빠지면 오류로 알려준다. 변환 후 서버 재시작.
데이터 값 규칙(상시/미기재/09:00~18:00 보완값)은 `backend/formatters.py` 상단 상수에서 수정.

MySQL 설치 파일도 같은 엑셀로 다시 만든다 (테이블 7개 + CHECK 제약조건 + 뷰 3개 + 데이터):

```bash
python scripts/excel_to_sql.py "새 엑셀 경로.xlsx"     # -> sql/restroom_bus_db_full.sql
```

| 뷰 | 용도 |
|---|---|
| `v_restroom_detail` | 화장실 기본정보 + 운영시간 + 편의시설 + 변기 수 |
| `v_route_stop_detail` | 노선별 경유 정류장 (노선명·정류장명·좌표) |
| `v_restroom_open_status` | 지금 운영 중 / 운영 종료 / 미확인 |

## 10. 데이터 표시 원칙

- 거리: 직선거리(`ST_Distance_Sphere`)이며 실제 도보거리와 다름을 표시, 실제 경로는 카카오맵 길찾기 링크
- NULL: "미확인/정보 없음" — 설비 개수 NULL을 0개로 표시하지 않음, 정보가 없어도 화장실을 빼지 않음
- 운영시간 `미기재`(임시 보완값) → "운영시간 미확인", 그 외 09:00~18:00 → "확인 권장"
- 장애인 화장실 `없음` → 원본 미기재가 FALSE로 보완됐을 수 있어 `없음*` + 각주

## 다음 단계 (아직 안 한 것)

- 실시간 버스 위치 API(서울시 버스위치정보) 연동 → 버스 이동시간을 추정치 대신 실측으로, 탑승 버스 판별도 정확하게
- 도보 경로 API 연동 → 직선거리 대신 실제 도보시간
- 실제 휴대폰(안드로이드·아이폰)에서 지도·위치 권한 테스트

## 실시간 버스 확인 (서울시 버스 API)

"내가 타고 있는 버스"를 **차량 단위로 확정**하는 기능입니다.

1. 공공데이터포털(data.go.kr)에서 `서울특별시_버스위치정보조회 서비스`, `서울특별시_버스도착정보조회 서비스` 활용신청
2. 루트 `.env` 에 `SEOUL_BUS_API_KEY=일반인증키` 추가 (값을 `demo` 로 두면 가상 차량 사용) → Flask 재시작
3. `/api/info` 의 `realtime_bus_api` 가 `true` 면 켜진 것

동작 방식: 위치로 뽑은 노선 후보(최대 3개)의 운행 차량 위치를 받아, 차량 데이터 시각의 내 위치와 비교 → 연속 2번 겹치는 차량이 하나면 "확인됨".
확인된 차량의 도착예정시간(실시간)이 추천의 버스 시간으로 쓰입니다.

실제 API로 확인한 사실 (2026-12-02, 241번):
- 응답은 `resultType=json` 으로 JSON이 옴
- 도착정보 `staOrd` = 우리 DB `route_stop.stop_sequence` (124개 전부 일치)
- 위치정보 `sectOrd` = 방금 지난 정류장 순번, `lastStnId` = 그 정류장 `stop_id`
- 도착정보의 빈 칸은 `vehId = "0"` 으로 옴 (코드에서 걸러냄)
- 개발계정은 일일 호출 한도가 있음 → 노선별로 위치 12초 / 도착 20초 캐시

## 실제 도보 경로 (T map 보행자 경로 API)

카카오는 도보 길찾기 API를 공개하지 않아 T map을 씁니다 (`backend/walk_route.py`).

1. https://openapi.sk.com 가입 → 앱 만들기 → **TMAP API** 사용 신청 → 앱 키 복사
2. `.env`에 `TMAP_APP_KEY=발급받은키` 추가 후 Flask 재시작
3. 추천할 때 추정 총시간이 짧은 정류장 4곳 × 가까운 화장실 2곳만 실제 경로로 다시 계산해 고릅니다.
   지도에는 실제 걷는 길이 실선으로, 추정치는 직선 점선으로 표시됩니다.

- 키가 없거나 호출이 실패하면 기존처럼 `직선거리 × 1.3 ÷ 4km/h` 추정치를 씁니다.
- GitHub Pages(서버 없는 버전)는 `web/.env` 의 `VITE_TMAP_APP_KEY` 로 브라우저에서 직접 T map을 부릅니다. 이 키는 빌드 결과에 포함되어 공개되므로 사용량 제한에 유의하세요. 비워 두면 추정치로 동작합니다.

## 버스 실제 도로 경로 (서울시 노선정보조회 API)

지도에 버스가 다니는 실제 길을 그리고, 버스 이동거리도 정류장 간 실제 도로 거리로 계산합니다 (`backend/route_geometry.py`).

1. 공공데이터포털에서 **서울특별시_노선정보조회 서비스** 활용 신청 (실시간 버스와 같은 `SEOUL_BUS_API_KEY` 사용)
2. 노선 경로 받기 (노선이 바뀌었을 때만 다시 실행)
   ```
   python scripts/fetch_route_paths.py            # 없는 노선만 받기
   python scripts/fetch_route_paths.py --force    # 전부 다시 받기
   ```
   → `backend/route_paths/<노선ID>.json` 저장 (경로 좌표 + 정류장별 도로 거리)
3. `python scripts/excel_to_json.py` / `python scripts/excel_to_sql.py` 를 다시 실행하면
   정류장 간 도로 거리가 `route_stop.road_dist_m` 열로 들어갑니다 (노선ID·순번·정류장ID가 API와 같은 구간만, 약 98.7%).
4. GitHub Pages 빌드(`npm run build:pages`)가 경로 파일을 `data/route_paths/`로 함께 넣습니다 (지도 그리기용).

- 맞지 않는 구간(공항·경기 경유 노선 일부)은 NULL → 직선거리 × 1.25로 대신합니다.

## 실측값 (버스 운행 속도 · 도보 우회 계수)

가정값 대신 실제로 잰 값을 씁니다. 다시 재려면:

```
python scripts/measure_bus_speed.py --routes 50 --interval 180 --minutes 30   # 서울시 실시간 버스 위치 (data/bus_speed/)
python scripts/measure_walk_detour.py --pairs 300                             # T map 보행 경로 (data/walk_detour/)
```

- 버스: 같은 버스의 두 위치 사이 도로 거리 ÷ 걸린 시간 = 정차·신호 대기 포함 운행 속도 (2026-12-07 19:21~19:38, 노선 44개, 1,178회 관측 → 13.5km/h)
- 도보: T map 보행 경로 거리 ÷ 직선거리 (정류장-반경 500m 화장실 300쌍 → 1.44)
- 값을 바꾸면 `backend/recommend.py`, `web/src/local/engine.js`, `analysis/simulation.py`, `sql/03_queries.sql`, `sql/04_tests.sql` 의 상수를 함께 바꿉니다.

## 앱 아이콘

`python scripts/make_icons.py` 한 번으로 PWA(`web/public/icons`), iOS(AppIcon), Android(mipmap 전체 + 적응형 아이콘 배경색) 아이콘을 모두 다시 만듭니다.
디자인은 `web/public/icons/favicon.svg` 와 같습니다 (검정 바탕 + 주황 WC + 흰 화살표). 바꾼 뒤 `npm --prefix web run build` → `npx cap sync`.

## 웹 배포 (GitHub Pages)

주소: **https://suming030.github.io/-_/** (서버 없이 브라우저에서 계산하는 시연판)

- `web/src/local/engine.js` 가 Flask 로직(추천·버스 추측·시연 차량 매칭)을 브라우저에서 그대로 계산한다. 결과는 서버와 같다.
- 데이터는 빌드할 때 `backend/mock_data/*.json` 을 함께 넣는다 (엑셀이 바뀌면 `excel_to_json.py` → 다시 빌드).
- 서울시 실시간 버스 API는 서버 버전에서만 동작한다 (키를 브라우저에 넣을 수 없음). 웹판의 '실시간 확인'은 시연 모드 가상 차량.
- 카카오 콘솔 > JavaScript SDK 도메인에 `https://suming030.github.io` 등록 필요.

다시 배포하기:
1. `npm --prefix web run build:pages` → `web/dist-pages` 생성
2. `web/dist-pages` 안의 파일을 `gh-pages` 브랜치에 올린다 (GitHub가 1분 안에 반영)
