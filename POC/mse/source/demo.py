"""僅在 SQL Server 目前工作階段建立測試資料。"""
import logging
from contextlib import closing
from pathlib import Path


# 只關閉初始化游標，後續查詢仍需沿用同一連線存取暫存表。
def create(db):
    stmt = Path(__file__).with_name("demo.sql").read_text(encoding="utf8")
    with closing(db.cursor()) as cursor:
        cursor.execute(stmt)
    logging.info("SQL Server demo tables ready")
