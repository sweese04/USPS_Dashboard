"""Infrastructure: DuckDB access and caching, data versions, background jobs, PDF printing and mock data."""
from .db import DuckDBManager, QueryCache

__all__ = ["DuckDBManager", "QueryCache"]
