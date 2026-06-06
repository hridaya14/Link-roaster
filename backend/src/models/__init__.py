# src/models/__init__.py
# Importing all models here ensures SQLAlchemy's metadata sees every table
# when postgresql.py does `import src.models` during startup (so that
# Base.metadata.create_all() can build the schema).

from src.models.roast import Roast

__all__ = ["Roast"]
