"""시뮬레이션 결과와 웹 서비스 backend/recommend.py 가 같은 추천을 내는지 무작위 표본으로 확인한다.

    python analysis/verify_recommend.py                       # out/simulation_results.xlsx, 114건
    python analysis/verify_recommend.py 경로/simulation_results.xlsx 114
(T map 실제 경로는 쓰지 않는다: 시뮬레이션과 같은 추정식끼리 비교)
"""
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend import config  # noqa: E402
from backend.recommend import recommend  # noqa: E402
from backend.repositories.mock_repository import MockRepository  # noqa: E402

SEED = 2026
SLOT_TIME = {"08:00 출근": (8, 0), "14:00 낮": (14, 0), "23:30 심야": (23, 30)}
WEDNESDAY = (2026, 12, 9)   # 시뮬레이션 기준 요일(수)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    xlsx = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "simulation_results.xlsx"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 114
    df = pd.read_excel(xlsx, sheet_name="시뮬레이션_전체")
    # 추천이 기존 방식과 다른 사례 절반 + 같은 사례 절반
    df = pd.concat([df[df["prop_restroom"] != df["base_restroom"]].sample(n // 2, random_state=SEED),
                    df[df["prop_restroom"] == df["base_restroom"]].sample(n - n // 2, random_state=SEED)])
    repo = MockRepository(config.MOCK_DATA_DIR)
    rid = {v: k for k, v in repo.route_name.items()}
    same = tie = 0
    for _, r in df.iterrows():
        hh, mm = SLOT_TIME[r["time_slot"]]
        res = recommend(repo, rid[str(r["route_name"])], int(r["from_seq"]), at=datetime(*WEDNESDAY, hh, mm))
        best = res["candidates"][res["best_index"]] if res.get("best_index") is not None else None
        ok = best is not None and best["stops_ahead"] == r["prop_stops_ahead"] \
            and abs(best["total_min"] - r["prop_total_min"]) <= 0.051
        if not ok and best is None and r["prop_stops_ahead"] == 1:      # 500m 안 후보 없음 -> 둘 다 '다음 정류장'
            ok = True
        same += ok
        # 총시간이 0.1분 단위로 같은 동점: 웹은 화면 표시 단위(0.1분)로 비교해 더 가까운 정류장을 고른다
        if not ok and best is not None and abs(best["total_min"] - r["prop_total_min"]) <= 0.051:
            tie += 1
            continue
        if not ok:
            print("불일치:", r["route_name"], r["from_seq"], r["time_slot"], r["prop_stops_ahead"], r["prop_total_min"],
                  best and (best["stops_ahead"], best["total_min"]))
    print(f"검증 {len(df)}건: 추천 정류장·총 예상시간 일치 {same}건, 총시간 동점(0.1분 단위)이라 더 가까운 정류장을 고른 경우 {tie}건, "
          f"불일치 {len(df) - same - tie}건")


if __name__ == "__main__":
    main()
