"""Domain logic: the query layer (`repository`), Topics indicators, forecasting, change requests
(`changes`, `requests`, `publishing`), reading and matching new tables, and the table guide.
"""
from .repository import AnalyticsRepository

__all__ = ["AnalyticsRepository"]
