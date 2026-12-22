"""Reflect the reader-visible analytics schema, without sending sample rows."""

from dataclasses import dataclass

from sqlalchemy import inspect

from datapilot.database.reader import TABLES, reader_engine


@dataclass(frozen=True)
class Schema:
    columns: dict[str, dict[str, str]]
    primary_keys: dict[str, list[str]]
    foreign_keys: list[tuple[str, str]]

    def describe(self) -> str:
        lines = []
        for table, columns in self.columns.items():
            fields = ", ".join(f"{name} {kind}" for name, kind in columns.items())
            pk = ", ".join(self.primary_keys[table])
            lines.append(f"{table}({fields}) PK({pk})")
        lines.extend(f"{left} -> {right}" for left, right in self.foreign_keys)
        return "\n".join(lines)


def reflect_schema() -> Schema:
    columns, keys, relations = {}, {}, []
    with reader_engine().connect() as conn:
        inspector = inspect(conn)
        for table in TABLES:
            columns[table] = {
                c["name"]: str(c["type"])
                for c in inspector.get_columns(table)
                if (table, c["name"]) != ("users", "username")
            }
            keys[table] = inspector.get_pk_constraint(table)["constrained_columns"]
            for fk in inspector.get_foreign_keys(table):
                parent = fk["referred_table"]
                if parent not in TABLES:
                    continue
                for a, b in zip(fk["constrained_columns"], fk["referred_columns"], strict=True):
                    relations.append((f"{table}.{a}", f"{parent}.{b}"))
    return Schema(columns, keys, relations)


if __name__ == "__main__":
    print(reflect_schema().describe())
