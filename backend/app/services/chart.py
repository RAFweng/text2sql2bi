from numbers import Number
from typing import Any


def chart_spec(
        question: str,
        columns: list[str],
        rows: list[list[Any]],
):
    title = question.rstrip("？?")

    if not rows:
        return {
            "type": "table",
            "title": title,
            "option": {},
        }

    numeric_indexs = [
        i for i, value in enumerate(rows[0]) if isinstance(value, Number)
    ]

    if len(rows) == 1 and len(numeric_indexs) == 1:
        return {
            "type": "kpi",
            "title": title,
            "option": {
                "value": rows[0][numeric_indexs[0]],
            },
        }

    if len(columns) >= 2 and numeric_indexs:
        value_index = numeric_indexs[-1]
        dimension_index = 0 if value_index != 0 else 1

        labels = [str(row[dimension_index]) for row in rows]

        values = [row[value_index] for row in rows]

        dimension_name = columns[dimension_index].lower()

        if len(rows) <= 8 and any(
                key in dimension_name
                for key in ("region", "status", "category", "channel")
        ):
            return {
                "type": "pie",
                "title": title,
                "option": {
                    "tooltip": {"trigger": "item"},
                    "legend": {"bottom": 0},
                    "series": [
                        {
                            "type": "pie",
                            "radius": ["40%", "70%"],
                            "data": [
                                {"name": label, "value": value} for label, value in zip(labels, values, strict=True, )
                            ]
                        }
                    ]
                },
            }

        chart_type = (
            "line"
            if any(
                key in dimension_name
                for key in ("date", "month", "year", "week")
            )
            else "bar"
        )

        return {
            "type": chart_type,
            "title": title,
            "option": {
                "tooltip": {"trigger": "axis"},
                "grid": {
                    "left": "3%",
                    "right": "4%",
                    "top": "10%",
                    "bottom": "3%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "category",
                    "data": labels,
                    "axisLabel": {"rotate": 20},
                },
                "yAxis": {
                    "type": "value",
                    "splitLine": {"lineStyle": {"color": "#edf0f4"}},
                },
                "series": [
                    {
                        "name": columns[value_index],
                        "type": chart_type,
                        "smooth": True,
                        "data": values,
                    }
                ]
            },
        }
    return {
        "type": "table",
        "title": title,
        "option": {},
    }
