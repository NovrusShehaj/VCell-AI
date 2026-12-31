"""Read-only Docker Compose expansion tests; never start or pull a service."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"
QDRANT_KEY = "fixture-qdrant-" + "a" * 32
MASTER_KEY = "sk-fixture-litellm-" + "b" * 32


class ComposeSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="vcell-compose-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copyfile(COMPOSE, self.root / "docker-compose.yml")
        for directory in ("backend", "frontend"):
            (self.root / directory).mkdir()
            (self.root / directory / ".env").write_text("FIXTURE=synthetic\n")
        (self.root / "litellm.env").write_text("FIXTURE=synthetic\n")
        (self.root / "litellm_config.yaml").touch()
        # No inherited provider keys, Compose override variables, Docker daemon
        # context or service addresses. Only config rendering is allowed.
        self.env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}

    def render(self, root_env):
        (self.root / ".env").write_text(root_env)
        return subprocess.run(
            [
                "docker",
                "compose",
                "--project-directory",
                str(self.root),
                "--env-file",
                str(self.root / ".env"),
                "-f",
                str(self.root / "docker-compose.yml"),
                "config",
                "--format",
                "json",
            ],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_config_refuses_each_missing_or_empty_key(self):
        for dotenv, missing in (
            (f"LITELLM_MASTER_KEY={MASTER_KEY}\n", "QDRANT_API_KEY"),
            (f"QDRANT_API_KEY={QDRANT_KEY}\n", "LITELLM_MASTER_KEY"),
            (f"QDRANT_API_KEY=\nLITELLM_MASTER_KEY={MASTER_KEY}\n", "QDRANT_API_KEY"),
            (
                f"QDRANT_API_KEY={QDRANT_KEY}\nLITELLM_MASTER_KEY=\n",
                "LITELLM_MASTER_KEY",
            ),
        ):
            with self.subTest(missing=missing, empty="=\n" in dotenv):
                result = self.render(dotenv)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(missing, result.stderr)
                self.assertNotIn(QDRANT_KEY, result.stderr)
                self.assertNotIn(MASTER_KEY, result.stderr)

    def test_only_loopback_web_ports_and_authenticated_private_services(self):
        result = self.render(
            f"QDRANT_API_KEY={QDRANT_KEY}\nLITELLM_MASTER_KEY={MASTER_KEY}\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(result.stdout)
        services = config["services"]
        for name in ("qdrant", "litellm"):
            self.assertFalse(services[name].get("ports"), name)
            self.assertRegex(services[name]["image"], r"@sha256:[0-9a-f]{64}$")
        for name, port in (("backend", 8000), ("frontend", 3000)):
            ports = services[name]["ports"]
            self.assertEqual(len(ports), 1)
            self.assertEqual(ports[0]["host_ip"], "127.0.0.1")
            self.assertEqual(ports[0]["target"], port)
        self.assertEqual(set(services["qdrant"]["networks"]), {"vector"})
        self.assertEqual(set(services["litellm"]["networks"]), {"proxy"})
        self.assertEqual(set(services["frontend"]["networks"]), {"web"})
        self.assertEqual(
            set(services["backend"]["networks"]), {"web", "vector", "proxy"}
        )
        self.assertTrue(config["networks"]["vector"]["internal"])
        self.assertEqual(
            services["qdrant"]["environment"]["QDRANT__SERVICE__API_KEY"], QDRANT_KEY
        )
        self.assertEqual(
            services["backend"]["environment"]["QDRANT_API_KEY"], QDRANT_KEY
        )
        self.assertEqual(
            services["litellm"]["environment"]["LITELLM_MASTER_KEY"], MASTER_KEY
        )
        self.assertEqual(
            services["backend"]["environment"]["LITELLM_MASTER_KEY"], MASTER_KEY
        )
        self.assertEqual(
            services["backend"]["environment"]["LOCAL_COMPOSE_SECURITY"], "true"
        )
        self.assertEqual(
            services["backend"]["environment"]["QDRANT_URL"], "http://qdrant:6333"
        )
        self.assertEqual(
            services["backend"]["environment"]["LITELLM_URL"], "http://litellm:4000"
        )
        self.assertEqual(
            services["frontend"]["build"]["args"]["NEXT_PUBLIC_API_URL"],
            "http://localhost:8000",
        )


if __name__ == "__main__":
    unittest.main()
