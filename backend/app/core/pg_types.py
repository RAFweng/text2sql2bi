"""PostgreSQL 类型 OID 到逻辑类型的映射。

在 execute_sql 阶段直接读取 cursor.description 的列类型 OID，
映射为 number / date / text，避免在结果集上做启发式值推断。
未知类型返回 None，交由 chart 层回退到值推断。
"""

# 数值类型 OID
NUMERIC_OIDS = frozenset({
    20,     # int8 / bigint
    21,     # int2 / smallint
    23,     # int4 / integer
    26,     # oid
    700,    # float4 / real
    701,    # float8 / double precision
    1700,   # numeric
    790,    # money
})

# 日期 / 时间类型 OID
DATE_OIDS = frozenset({
    1082,   # date
    1083,   # time
    1114,   # timestamp
    1184,   # timestamptz
    1266,   # timetz
    1186,   # interval
})

# 文本及其他标量类型 OID（统一归为 text，不作为数值度量）
TEXT_OIDS = frozenset({
    16,     # bool
    18,     # char
    19,     # name
    25,     # text
    114,    # json
    142,    # xml
    1042,   # bpchar
    1043,   # varchar
    1560,   # bit
    1562,   # varbit
    2950,   # uuid
    3802,   # jsonb
})


def pg_oid_to_kind(oid: int) -> str | None:
    """把 PostgreSQL 类型 OID 映射为 number / date / text；未知类型返回 None。"""
    if oid in NUMERIC_OIDS:
        return "number"
    if oid in DATE_OIDS:
        return "date"
    if oid in TEXT_OIDS:
        return "text"
    return None
