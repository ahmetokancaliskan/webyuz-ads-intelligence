"""Repository layer.

Services talk to repositories, never to SQL directly. Repositories use only
portable SQLAlchemy constructs so the store can move from SQLite to
PostgreSQL (SaaS) by swapping the engine URL and running the same migrations.
"""
