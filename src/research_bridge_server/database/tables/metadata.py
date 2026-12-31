"""The one collection that holds every table. Alembic compares it with the migrations."""

from sqlalchemy import MetaData

metadata = MetaData()
