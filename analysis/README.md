# 실용성 검증 시뮬레이션 (데이터 분석·시각화)

기존 방식(다음 정류장에서 바로 하차)과 추천 방식(웹 서비스 `backend/recommend.py`와 같은 계산식)의
화장실 도착 소요시간을 실제 노선 데이터로 비교한다. DB 조회는 파이썬 코드 안의 SQL(삽입 SQL)로 수행한다.

## 실행

```bash
pip install pymysql pandas matplotlib scikit-learn openpyxl
```

MySQL(restroom_bus_db)에서 실행:

```bash
python simulation.py --user root --password 비밀번호
```

MySQL이 없으면 같은 데이터를 담은 SQLite 파일로 실행:

```bash
python make_sqlite.py                       # backend/mock_data(설치 SQL과 같은 데이터) -> restroom_bus_db.sqlite
python simulation.py --sqlite restroom_bus_db.sqlite
python simulation.py --sqlite restroom_bus_db.sqlite --legacy --out out_legacy   # 이전 가정값으로 계산
python verify_recommend.py                  # 웹 recommend.py 와 추천 결과 비교 (무작위 114건)
```

결과는 `out/` 폴더에 저장된다 (민감도 분석 포함 약 5분).

## 결과 파일

| 파일 | 내용 |
|---|---|
| simulation_results.xlsx | 요약, 상황별 효과, 사각지대, 결정트리, 가정, 시뮬레이션 전체(7,993건), 개선안, 결정트리_평가(무작위/노선 단위 분할), 민감도, 버스거리_근거 |
| fig1_평균소요시간_비교.png | 시각별 평균 소요시간: 기존 vs 추천 |
| fig2_단축시간_분포.png | 시간이 줄어든 경우의 단축 시간 분포 |
| fig3_상황별_단축효과.png | 다음 정류장 주변 화장실 거리별 단축 효과 |
| fig4_결정트리.png | 추천이 1분 이상 시간을 줄이는 조건 (결정트리 분류) |
| fig5_사각지대_지도.png | 반경 500m 안에 이용 가능한 화장실이 없는 정류장 (14:00 vs 23:30) |

## 가정

- 버스: 정류장 간 **실제 도로 거리**(`route_stop.road_dist_m`, 서울시 노선정보조회 API) ÷ **실측 운행 속도 13.5km/h**
  - 속도는 서울시 실시간 버스 위치(getBusPosByRtid)로 잰 정차·신호 포함 속도 (`scripts/measure_bus_speed.py`, `data/bus_speed/`)
  - 도로 거리가 없는 구간(1.3%)만 직선거리 × 1.25
- 도보: 직선거리 × **1.44**(T map 보행 경로 300쌍으로 잰 우회 계수, `scripts/measure_walk_detour.py`, `data/walk_detour/`) ÷ 4km/h
- 웹 서비스(`backend/recommend.py`), SQL(Q8·`sp_recommend_stop`)과 같은 계산식
- 추천 방식: 앞으로 10개 정류장, 반경 500m 안 화장실 중 총 예상시간 최소
- 기존 방식: 다음 정류장 하차 후 가장 가까운 이용 가능 화장실 (500m 안에 없으면 2km까지), 화장실 검색 시간 0분(보수적 가정)
- 운영 종료 화장실 제외, '미기재'는 이용 가능(미확인), 수요일 08:00 / 14:00 / 23:30
- 노선 718개 × 현재 정류장 4곳 무작위(seed=2026) × 시각 3개
- 검증: `verify_recommend.py` — 무작위 114건에서 웹 서비스 recommend.py와 추천 정류장·총 예상시간 비교
