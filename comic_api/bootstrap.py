"""Run versioned migrations before opening any application storage."""

from alembic import command
from alembic.config import Config

from comic_api import database as db


def initialize():
    if db.enabled():
        command.upgrade(Config("alembic.ini"), "head")
        from comic_api.auth import bootstrap

        bootstrap()
        from comic_api import system_settings

        system_settings.initialize()
    from comic_api import state_store

    state_store.migrate()
