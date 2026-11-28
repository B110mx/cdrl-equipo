import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import src.db as db_module


class TestDatabaseConfiguration(unittest.TestCase):
    def test_loads_dotenv_and_preserves_process_environment_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                "POSTGRES_HOST=synthetic-host\n"
                "POSTGRES_PORT=5544\n"
                "POSTGRES_DB=synthetic_db\n"
                "POSTGRES_USER=synthetic_user\n",
                encoding="utf-8",
            )
            with patch.object(db_module, "ENV_FILE", env_file):
                with patch.dict(os.environ, {"POSTGRES_PORT": "5545"}, clear=True):
                    config = db_module.DatabaseConnection()

            self.assertEqual(config.host, "synthetic-host")
            self.assertEqual(config.port, 5545)
            self.assertEqual(config.dbname, "synthetic_db")
            self.assertEqual(config.user, "synthetic_user")


if __name__ == "__main__":
    unittest.main()
