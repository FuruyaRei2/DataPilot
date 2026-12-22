"""Provision the local Compose database reader. Never print credentials."""

import os
import re
import secrets
import subprocess
from pathlib import Path

from dotenv import dotenv_values, set_key

from datapilot.database.reader import DATABASE, READER, TABLES, reader_engine


def main():
    env = Path(__file__).resolve().parents[1] / ".env"
    config = dotenv_values(env)
    if config.get("MYSQL_DATABASE") != DATABASE or config.get("MYSQL_HOST") != "127.0.0.1":
        raise SystemExit("此脚本仅用于本机 Compose 的 datapilot 数据库")

    password = config.get("MYSQL_READER_PASSWORD")
    if not password:
        password = secrets.token_hex(24)
        set_key(env, "MYSQL_READER_PASSWORD", password, quote_mode="never")
    if not re.fullmatch("[a-f0-9]{48}", password):
        raise SystemExit("请使用脚本生成的只读密码（48 位十六进制）")

    # The root password stays in the container. Pass DDL only through stdin.
    cmd = ["docker", "compose", "exec", "-T", "mysql", "sh", "-c",
           'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -N -B']
    account = f"'{READER}'@'%'"
    exists = subprocess.check_output(
        cmd, text=True, input=f"SELECT COUNT(*) FROM mysql.user WHERE User='{READER}';"
    ).strip()
    if exists == "0":
        sql = f"CREATE USER {account} IDENTIFIED BY '{password}';\n"
        sql += "\n".join(
            f"GRANT SELECT ON {DATABASE}.{table} TO {account};" for table in TABLES
        )
        result = subprocess.run(cmd, input=sql, text=True, capture_output=True)
        if result.returncode:
            raise SystemExit("创建只读账号失败，请检查数据库初始化及授权状态")
    # Never alter the password or privileges of an existing account.
    os.environ["MYSQL_READER_PASSWORD"] = password
    with reader_engine().connect() as conn:
        print(conn.exec_driver_sql("SELECT CURRENT_USER(), @@transaction_read_only").one())
        print("已校验四张表的 SELECT 权限")


if __name__ == "__main__":
    main()
