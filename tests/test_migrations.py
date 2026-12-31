"""Migration graph checks so parallel branches never leave two heads."""

from alembic.config import Config
from alembic.script import ScriptDirectory

from research_bridge_server.database.upgrade import MIGRATIONS


def test_migrations_have_a_single_head():
    """Refuse forked migrations so databases always upgrade in one clear order."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, (
        f"Multiple migration heads found ({', '.join(heads)}). "
        "Put yours after the newest migration on main by updating down_revision."
    )
