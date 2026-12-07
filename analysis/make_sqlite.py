"""MySQL 이 없을 때 시뮬레이션용 SQLite 파일을 만든다 (backend/mock_data/*.json = 설치 SQL 과 같은 엑셀 데이터).

    python analysis/make_sqlite.py              -> analysis/restroom_bus_db.sqlite
    python analysis/simulation.py --sqlite analysis/restroom_bus_db.sqlite
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "backend" / "mock_data"
TABLES = ["bus_route", "bus_stop", "route_stop", "restroom", "restroom_hours", "restroom_facility", "restroom_fixture"]


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "restroom_bus_db.sqlite"
    out.unlink(missing_ok=True)
    con = sqlite3.connect(out)
    for t in TABLES:
        rows = json.loads((DATA / f"{t}.json").read_text(encoding="utf-8"))
        cols = list(dict.fromkeys(k for r in rows for k in r))
        con.execute(f"CREATE TABLE {t} ({', '.join(cols)})")
        con.executemany(f"INSERT INTO {t} VALUES ({', '.join('?' * len(cols))})",
                        [[(int(v) if isinstance(v, bool) else v) for v in (r.get(c) for c in cols)] for r in rows])
        print(f"  {t:18s} {len(rows):>7,d}행")
    con.execute("CREATE INDEX idx_rs ON route_stop (route_id, stop_sequence)")
    con.execute("CREATE INDEX idx_loc ON restroom (latitude, longitude)")
    con.commit()
    print("완료 ->", out)


if __name__ == "__main__":
    main()
