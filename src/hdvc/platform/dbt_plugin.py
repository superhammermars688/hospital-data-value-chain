"""dbt-duckdb plugin: registers the pseudonymisation function on every connection.

Configured in dbt/profiles.yml. The key comes from the environment variable named in
the plugin configuration (`key_env`); the runner sets it to the documented demo key
when it is not set, so that runs of the synthetic model are reproducible.
"""

from __future__ import annotations

from dbt.adapters.duckdb.plugins import BasePlugin

from .pseudonym import LENGTH, key_from_env, register


class Plugin(BasePlugin):
    def initialize(self, plugin_config: dict) -> None:
        self.key, _ = key_from_env(plugin_config.get("key_env", "HDVC_PSEUDONYM_KEY"))
        self.length = int(plugin_config.get("length", LENGTH))

    def configure_connection(self, conn) -> None:
        register(conn, self.key, self.length)
