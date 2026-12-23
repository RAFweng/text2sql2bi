"""快速检查 BIRD mini-dev 的 SQLite 数据库。

功能：
1. 扫描 dev_databases/ 下的 11 个库
2. 列出每个库的表名 + 行数
3. 抽样展示一个库的一张表的前几行数据

只读打开，不会改动评测数据。
"""
import sqlite3

from app.core.config import PROJECT_ROOT

# 数据统一从 tmp/bird 下取（官方仓库快照）
DATA_DIR = PROJECT_ROOT / "tmp" / "bird" / "minidev" / "minidev" / "dev_databases"


def open_db(db_id: str) -> sqlite3.Connection:
    """按 db_id 只读打开对应库。文件名约定为 {db_id}/{db_id}.sqlite"""
    path = DATA_DIR / db_id / f"{db_id}.sqlite"
    if not path.exists():
        raise FileNotFoundError(f"找不到数据库文件: {path}")
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def list_tables(db_id: str) -> list[tuple[str, int]]:
    """返回 [(表名, 行数), ...]"""
    conn = open_db(db_id)
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        tables = [r[0] for r in cur.fetchall()]
        result = []
        for t in tables:
            cnt = cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            result.append((t, cnt))
        return result
    finally:
        conn.close()


def sample_rows(db_id: str, table: str, limit: int = 3) -> None:
    """打印某张表的前 limit 行。"""
    conn = open_db(db_id)
    try:
        cur = conn.cursor()
        cur.execute(f'SELECT * FROM "{table}" LIMIT {limit}')
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        print(f"抽样 [{db_id}.{table}] 前 {limit} 行:")
        print("  列: " + " | ".join(cols))
        for row in rows:
            print("  " + " | ".join(str(v) for v in row))
    finally:
        conn.close()


def main() -> None:
    if not DATA_DIR.exists():
        raise SystemExit(f"数据目录不存在: {DATA_DIR}")

    db_ids = sorted(
        p.name for p in DATA_DIR.iterdir()
        if (p / f"{p.name}.sqlite").exists()
    )
    print(f"项目根: {PROJECT_ROOT}")
    print(f"数据目录: {DATA_DIR}")
    print(f"发现 {len(db_ids)} 个库:\n")

    total_tables = 0
    for db_id in db_ids:
        tables = list_tables(db_id)
        total_tables += len(tables)
        total_rows = sum(c for _, c in tables)
        print(f"[{db_id}]  {len(tables)} 张表, 共 {total_rows} 行")
        for t, c in tables:
            print(f"    {t:32s} {c}")
        print()

    print("=" * 60)
    print(f"合计: {len(db_ids)} 库 / {total_tables} 表")
    print("=" * 60)
    print()

    # 抽样展示第一个库的第一张表
    first_db = db_ids[0]
    first_table = list_tables(first_db)[0][0]
    sample_rows(first_db, first_table)


if __name__ == "__main__":
    main()
