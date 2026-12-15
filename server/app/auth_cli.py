"""Interactive CLI for ComicBox authentication foundation and recovery."""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from .config import settings
from .auth_foundation import (
    create_initial_administrator,
    get_auth_status,
    migrate_auth_schema,
    reset_user_password,
)


def _database_path(value: str | None) -> Path:
    return Path(value).expanduser() if value else settings.database_path


def _read_new_password() -> str:
    first = getpass.getpass("新密码（输入不回显）: ")
    second = getpass.getpass("再次输入新密码: ")
    if first != second:
        raise ValueError("两次输入的密码不一致")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.auth_cli",
                                     description="ComicBox 账号初始化与恢复工具")
    parser.add_argument("--database", help="可选数据库路径；默认使用 COMICBOX_DATABASE_PATH")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="查看认证数据库和管理员初始化状态")
    sub.add_parser("migrate", help="执行认证数据库迁移")
    create = sub.add_parser("create-admin", help="交互式创建首个管理员")
    create.add_argument("--username", required=True)
    reset = sub.add_parser("reset-password", help="交互式重置账号密码并撤销所有会话")
    reset.add_argument("--username", required=True)
    args = parser.parse_args(argv)
    db_path = _database_path(args.database)

    try:
        if args.command == "status":
            print(json.dumps(get_auth_status(db_path), ensure_ascii=False, indent=2))
        elif args.command == "migrate":
            result = migrate_auth_schema(db_path)
            print(f"认证数据库迁移完成：version={result['version']} ({result['name']})")
        elif args.command == "create-admin":
            migrate_auth_schema(db_path)
            password = _read_new_password()
            user_id = create_initial_administrator(db_path, args.username, password)
            print(f"管理员创建成功：username={args.username}, user_id={user_id}")
        elif args.command == "reset-password":
            status = get_auth_status(db_path)
            if not status.get("schema_ready"):
                raise RuntimeError("认证数据库尚未迁移，请先执行 migrate")
            password = _read_new_password()
            user_id = reset_user_password(db_path, args.username, password)
            print(f"密码重置成功：username={args.username}, user_id={user_id}；该账号的所有会话已撤销")
        return 0
    except (ValueError, RuntimeError, LookupError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
