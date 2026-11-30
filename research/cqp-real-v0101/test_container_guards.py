"""Static negative controls over the disposable source script's isolation."""
from pathlib import Path
import unittest

class TestContainerGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script=Path(__file__).with_name('run-real.sh').read_text()

    def test_postgres_entrypoint_may_switch_uid(self):
        self.assertIn('docker run -d --name "$PG" --network "$NETWORK" \\',''.join(self.script.splitlines(keepends=True)))
        self.assertNotIn('docker run -d --name "$PG" --network "$NETWORK" --cap-drop ALL',self.script)

    def test_other_app_capabilities_remain_restricted(self):
        self.assertIn('docker run -d --name "$BM" --network "$NETWORK" --cap-drop ALL',self.script)
        self.assertIn('docker run -d --name "$BCE" --network "$NETWORK" --read-only \\',self.script)

    def test_no_host_published_ports_or_dht_workers(self):
        self.assertIn('docker network create --internal "$NETWORK"',self.script)
        self.assertNotIn(' -p 127.0.0.1:',self.script)
        self.assertIn('worker run --keys=http_server --keys=queue_server',self.script)
        self.assertNotIn('--keys=dht_crawler',self.script)

    def test_database_readiness_before_expensive_go_build(self):
        self.assertLess(self.script.index('pg_isready -U postgres'),self.script.index('docker build -f Containerfile'))

if __name__ == '__main__': unittest.main()
