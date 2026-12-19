"""僅在 SQL Server 目前工作階段建立測試資料。"""
import logging
from contextlib import closing
from pathlib import Path


def create(db):
    stmt = Path(__file__).with_name("demo.sql").read_text(encoding="utf8")
    with closing(db.cursor()) as cursor:
        cursor.execute(stmt)
    logging.info("SQL Server demo tables ready")
