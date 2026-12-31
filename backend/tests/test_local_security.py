"""Offline settings and authenticated client wiring; no SDK makes requests."""

import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from pydantic import ValidationError
import pytest


BACKEND = Path(__file__).resolve().parents[1]
QDRANT_KEY = "fixture-vector-" + "a" * 32
MASTER_KEY = "sk-fixture-proxy-" + "b" * 32


def load(module_name, file):
    spec = importlib.util.spec_from_file_location(module_name, BACKEND / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def settings_module(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    required = {
        "FRONTEND_URL": "http://localhost:3000",
        "PROVIDER": "azure",
        "AZURE_API_VERSION": "fixture-version",
        "AZURE_ENDPOINT": "https://azure.invalid",
        "AZURE_API_KEY": "fixture-not-a-key",
        "AZURE_DEPLOYMENT_NAME": "fixture-model",
        "AZURE_EMBEDDING_DEPLOYMENT_NAME": "fixture-embedding",
        "QDRANT_URL": "http://qdrant:6333",
        "QDRANT_COLLECTION_NAME": "fixture",
        "LANGFUSE_SECRET_KEY": "fixture-not-a-key",
        "LANGFUSE_PUBLIC_KEY": "fixture-not-a-key",
        "LANGFUSE_HOST": "https://langfuse.invalid",
        "LITELLM_URL": "http://litellm:4000",
        "LOCAL_COMPOSE_SECURITY": "false",
    }
    for name, value in required.items():
        monkeypatch.setenv(name, value)
    for name in ("QDRANT_API_KEY", "LITELLM_MASTER_KEY"):
        monkeypatch.delenv(name, raising=False)
    return load("fixture_config", "app/core/config.py")


@pytest.mark.parametrize(
    ("qdrant", "master"),
    [
        (None, MASTER_KEY),
        (QDRANT_KEY, None),
        ("", MASTER_KEY),
        (QDRANT_KEY, ""),
        ("short", MASTER_KEY),
        (QDRANT_KEY, "sk-litellm-change-me"),
        (QDRANT_KEY, "b" * 40),
        (QDRANT_KEY, "sk-" + "b" * 33 + " "),
        (MASTER_KEY, MASTER_KEY),
    ],
)
def test_local_mode_rejects_missing_weak_or_shared_credentials(
    settings_module, qdrant, master
):
    with pytest.raises(ValidationError) as exc:
        settings_module.Settings(
            LOCAL_COMPOSE_SECURITY=True,
            QDRANT_API_KEY=qdrant,
            LITELLM_MASTER_KEY=master,
        )
    # Validation errors must not print supplied keys.
    assert QDRANT_KEY not in str(exc.value)
    assert MASTER_KEY not in str(exc.value)


def test_qdrant_client_passes_configured_key(monkeypatch, settings_module):
    configured = settings_module.Settings(
        LOCAL_COMPOSE_SECURITY=True,
        QDRANT_API_KEY=QDRANT_KEY,
        LITELLM_MASTER_KEY=MASTER_KEY,
    )
    constructor = MagicMock()
    monkeypatch.setitem(
        sys.modules, "app.core.config", SimpleNamespace(settings=configured)
    )
    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(AzureOpenAI=MagicMock(), OpenAI=MagicMock()),
    )
    monkeypatch.setitem(
        sys.modules, "qdrant_client", SimpleNamespace(QdrantClient=constructor)
    )
    monkeypatch.setitem(
        sys.modules,
        "supabase",
        SimpleNamespace(Client=object, create_client=MagicMock()),
    )
    singleton = load("fixture_singleton", "app/core/singleton.py")
    assert singleton.connect_qdrant() is constructor.return_value
    assert singleton.connect_qdrant() is constructor.return_value
    constructor.assert_called_once_with(url="http://qdrant:6333", api_key=QDRANT_KEY)
    assert QDRANT_KEY not in repr(configured.QDRANT_API_KEY)


@pytest.mark.asyncio
async def test_proxy_admin_request_uses_key_or_fails_before_transport(
    monkeypatch, settings_module
):
    configured = settings_module.Settings(
        LOCAL_COMPOSE_SECURITY=True,
        QDRANT_API_KEY=QDRANT_KEY,
        LITELLM_MASTER_KEY=MASTER_KEY,
    )
    response = MagicMock()
    response.json.return_value = {"key": "fixture-virtual-key"}
    client = MagicMock()
    client.post = AsyncMock(return_value=response)
    ctor = MagicMock()
    ctor.return_value.__aenter__ = AsyncMock(return_value=client)
    ctor.return_value.__aexit__ = AsyncMock()
    monkeypatch.setitem(
        sys.modules, "app.core.config", SimpleNamespace(settings=configured)
    )
    monkeypatch.setitem(sys.modules, "httpx", SimpleNamespace(AsyncClient=ctor))
    monkeypatch.setitem(sys.modules, "supabase", SimpleNamespace(Client=object))
    monkeypatch.setitem(
        sys.modules, "app.core.logger", SimpleNamespace(get_logger=MagicMock())
    )
    service = load("fixture_service", "app/services/litellm_service.py")
    assert (
        await service.provision_user("fixture-sub", "fixture@example.invalid")
        == "fixture-virtual-key"
    )
    _, kwargs = client.post.call_args
    assert kwargs["headers"] == {"Authorization": f"Bearer {MASTER_KEY}"}
    assert MASTER_KEY not in repr(configured.LITELLM_MASTER_KEY)

    # Non-Compose deployments retain optional configuration for compatibility,
    # but cannot send a proxy admin request without its key.
    service.settings = settings_module.Settings()
    ctor.reset_mock()
    with pytest.raises(ValueError, match="master key is not configured"):
        await service.provision_user("fixture-sub", "fixture@example.invalid")
    ctor.assert_not_called()
