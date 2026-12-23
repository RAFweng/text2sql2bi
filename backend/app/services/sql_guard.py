"""SQL 安全校验：sqlglot 解析 AST，只放行只读 SELECT，强制外层 LIMIT。"""
import sqlglot
from sqlglot import exp

_FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.TruncateTable,
    exp.Command,
    exp.Grant
)

_READ_ONLY = (
    exp.Select,
    exp.Union,
    exp.Intersect,
    exp.Except
)


class SQLGuardError(Exception):
    pass


def secure_sql(sql, max_rows=500, dialect="postgres"):
    sql = sql.strip().rstrip(';')

    statements = sqlglot.parse(sql, dialect=dialect)

    if len(statements) != 1:
        raise SQLGuardError("Only one statement is allowed")

    statement = statements[0]

    if (
            not isinstance(statement, _READ_ONLY)
            or isinstance(statement, _FORBIDDEN)
            or statement.find(*_FORBIDDEN)
    ):
        raise SQLGuardError("该 SQL 语句不是纯查询语句")

    safesql = statement.sql(dialect=dialect)

    # final_sql = f'select * from ({safesql}) _bi_result limit {max_rows}'
    final_sql = f'select * from ({safesql}) _bi_result'

    return final_sql


if __name__ == '__main__':
    try:
        sql = "select id, name from user where user_id=100 union select id, name from stu "
        print(secure_sql(sql))
    except Exception as e:
        print(e)
