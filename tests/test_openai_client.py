from types import SimpleNamespace

import pytest

import ai.clients.openai_client as openai_module
import ai.clients.groq_client as groq_module
import ai.config as config_module
from ai import AIAnalysis
from ai.clients import GroqCompletionClient, OpenAICompletionClient
from ai.config import AISettings


class FakeResponses:
    def __init__(self, parsed_response):
        self.parsed_response = parsed_response
        self.kwargs = None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(output_parsed=self.parsed_response)


class FakeOpenAI:
    def __init__(self, *, api_key, timeout):
        self.api_key = api_key
        self.timeout = timeout
        self.responses = FakeResponses(
            AIAnalysis(summary="OpenAI analysis result.")
        )


def test_openai_adapter_uses_structured_responses_api(monkeypatch):
    instances = []

    def fake_openai(*, api_key, timeout):
        instance = FakeOpenAI(api_key=api_key, timeout=timeout)
        instances.append(instance)
        return instance

    monkeypatch.setattr(openai_module, "OpenAI", fake_openai)
    adapter = OpenAICompletionClient(
        api_key="test-key",
        model="test-model",
    )

    result = adapter.complete(
        system_prompt="Follow the system instructions.",
        user_prompt='{"safe": true}',
    )

    request = instances[0].responses.kwargs
    assert result["summary"] == "OpenAI analysis result."
    assert instances[0].timeout == 60.0
    assert request["model"] == "test-model"
    assert request["text_format"] is AIAnalysis
    assert request["store"] is False
    assert request["input"] == [
        {
            "role": "system",
            "content": "Follow the system instructions.",
        },
        {
            "role": "user",
            "content": '{"safe": true}',
        },
    ]


def test_openai_adapter_rejects_missing_credentials():
    with pytest.raises(ValueError, match="API key is required"):
        OpenAICompletionClient(api_key=" ", model="test-model")


def test_groq_adapter_uses_openai_compatible_chat_completions(monkeypatch):
    instances = []

    class FakeChatCompletions:
        def create(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content='{"summary":"Groq result."}')
                    )
                ]
            )

    class FakeGroqOpenAI:
        def __init__(self, *, api_key, base_url, timeout):
            self.api_key = api_key
            self.base_url = base_url
            self.timeout = timeout
            self.chat = SimpleNamespace(
                completions=FakeChatCompletions()
            )
            instances.append(self)

    monkeypatch.setattr(groq_module, "OpenAI", FakeGroqOpenAI)
    adapter = GroqCompletionClient(api_key="groq-test-key", model="groq-model")

    result = adapter.complete(system_prompt="system", user_prompt="user")

    assert result == '{"summary":"Groq result."}'
    assert instances[0].api_key == "groq-test-key"
    assert instances[0].base_url == "https://api.groq.com/openai/v1"
    assert instances[0].timeout == 60.0
    assert instances[0].chat.completions.kwargs == {
        "model": "groq-model",
        "messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "user"},
        ],
        "response_format": {"type": "json_object"},
    }


def test_groq_adapter_rejects_missing_credentials():
    with pytest.raises(ValueError, match="Groq API key is required"):
        GroqCompletionClient(api_key=" ", model="groq-model")


def test_groq_adapter_rejects_empty_response_content(monkeypatch):
    class EmptyGroqOpenAI:
        def __init__(self, *, api_key, base_url, timeout):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: SimpleNamespace(
                        choices=[
                            SimpleNamespace(
                                message=SimpleNamespace(content=None)
                            )
                        ]
                    )
                )
            )

    monkeypatch.setattr(groq_module, "OpenAI", EmptyGroqOpenAI)
    adapter = GroqCompletionClient(api_key="groq-test-key", model="groq-model")

    with pytest.raises(ValueError, match="did not contain analysis content"):
        adapter.complete(system_prompt="system", user_prompt="user")


def test_openai_adapter_surfaces_response_without_parsed_content(monkeypatch):
    class EmptyOpenAI:
        def __init__(self, *, api_key, timeout):
            self.responses = FakeResponses(None)

    monkeypatch.setattr(openai_module, "OpenAI", EmptyOpenAI)
    adapter = OpenAICompletionClient(
        api_key="test-key",
        model="test-model",
    )

    with pytest.raises(ValueError, match="did not contain a parsed"):
        adapter.complete(system_prompt="system", user_prompt="user")


def test_settings_disable_ai_when_provider_or_key_is_missing():
    settings = AISettings.from_env(
        {
            "AI_PROVIDER": "openai",
            "AI_MODEL": "test-model",
        }
    )

    assert settings.create_analyzer() is None


def test_settings_read_openai_environment_without_exposing_key():
    settings = AISettings.from_env(
        {
            "AI_PROVIDER": " OPENAI ",
            "AI_MODEL": " ",
            "OPENAI_MODEL": " test-model ",
            "OPENAI_API_KEY": " sensitive-test-key ",
        }
    )

    assert settings.provider == "openai"
    assert settings.model == "test-model"
    assert "sensitive-test-key" not in repr(settings)


def test_settings_read_groq_environment_without_exposing_key():
    settings = AISettings.from_env(
        {
            "AI_PROVIDER": " GROQ ",
            "GROQ_MODEL": " groq-model ",
            "GROQ_API_KEY": " sensitive-groq-key ",
        }
    )

    assert settings.provider == "groq"
    assert settings.model == "groq-model"
    assert settings.api_key == "sensitive-groq-key"
    assert "sensitive-groq-key" not in repr(settings)


def test_ai_model_overrides_provider_specific_model_for_groq():
    settings = AISettings.from_env(
        {
            "AI_PROVIDER": "groq",
            "AI_MODEL": "shared-model",
            "GROQ_MODEL": "provider-model",
            "GROQ_API_KEY": "test-key",
        }
    )

    assert settings.model == "shared-model"


def test_settings_create_analyzer_using_configured_adapter(monkeypatch):
    constructed = {}

    class FakeAdapter:
        def __init__(self, *, api_key, model):
            constructed["api_key"] = api_key
            constructed["model"] = model

        def complete(self, *, system_prompt, user_prompt):
            return {"summary": "mocked"}

    monkeypatch.setattr(
        config_module,
        "OpenAICompletionClient",
        FakeAdapter,
    )
    settings = AISettings(
        provider="openai",
        model="test-model",
        api_key="test-key",
    )

    analyzer = settings.create_analyzer()

    assert analyzer is not None
    assert constructed == {
        "api_key": "test-key",
        "model": "test-model",
    }


def test_settings_create_analyzer_using_groq_adapter(monkeypatch):
    constructed = {}

    class FakeGroqAdapter:
        def __init__(self, *, api_key, model):
            constructed["api_key"] = api_key
            constructed["model"] = model

        def complete(self, *, system_prompt, user_prompt):
            return '{"summary":"mocked"}'

    monkeypatch.setattr(
        config_module,
        "GroqCompletionClient",
        FakeGroqAdapter,
    )
    settings = AISettings(
        provider="groq",
        model="groq-model",
        api_key="groq-test-key",
    )

    analyzer = settings.create_analyzer()

    assert analyzer is not None
    assert constructed == {
        "api_key": "groq-test-key",
        "model": "groq-model",
    }


def test_settings_reject_unsupported_provider():
    settings = AISettings(
        provider="other",
        model="test-model",
        api_key="test-key",
    )

    with pytest.raises(ValueError, match="Unsupported AI provider"):
        settings.create_analyzer()


def test_settings_require_model_only_when_openai_is_configured():
    settings = AISettings(
        provider="openai",
        model=None,
        api_key="test-key",
    )

    with pytest.raises(ValueError, match="AI_MODEL or OPENAI_MODEL"):
        settings.create_analyzer()


def test_settings_require_model_only_when_groq_is_configured():
    settings = AISettings(
        provider="groq",
        model=None,
        api_key="groq-test-key",
    )

    with pytest.raises(ValueError, match="AI_MODEL or GROQ_MODEL"):
        settings.create_analyzer()
