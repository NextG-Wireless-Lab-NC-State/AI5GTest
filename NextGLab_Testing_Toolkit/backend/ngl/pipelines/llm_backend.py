#!/usr/bin/env python3
"""LiteLLM backend. Model strings follow LiteLLM: provider/model."""

import os
from typing import Any, List, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def _use_litellm(config: dict) -> bool:
    if os.environ.get("AI5G_LLM_BACKEND", "").lower() == "litellm":
        return True
    llm_cfg = config.get("llm") or {}
    return bool(llm_cfg.get("model") or llm_cfg.get("provider"))


def _resolve_model(config: dict, default_model_id: str) -> tuple:
    llm_cfg = dict(config.get("llm") or {})
    aws_cfg = dict(config.get("aws") or {})
    model = (llm_cfg.get("model") or "").strip()
    provider = (llm_cfg.get("provider") or "").strip().lower()
    if model and provider and "/" not in model:
        model = f"{provider}/{model}"
    if not model:
        model_id = (aws_cfg.get("model_id") or default_model_id).strip()
        model = model_id if model_id.startswith("bedrock/") else f"bedrock/{model_id}"
    merged = {**aws_cfg, **llm_cfg}
    return model, merged


def _first(cfg: dict, *keys):
    for key in keys:
        if key in cfg and cfg[key] is not None and cfg[key] != "":
            return cfg[key]
    return None


class LiteLLMChat(BaseChatModel):
    """Chat model that sends every call through litellm.completion."""

    model_name: str
    api_key: Optional[str] = None
    api_base: Optional[str] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    max_tokens: Optional[int] = None

    @property
    def _llm_type(self) -> str:
        return "litellm"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import litellm

        litellm.drop_params = True
        payload = []
        for message in messages:
            role = {"human": "user", "ai": "assistant", "system": "system"}.get(message.type, "user")
            content = message.content
            if not isinstance(content, str):
                content = str(content)
            payload.append({"role": role, "content": content})

        request = {"model": self.model_name, "messages": payload}
        if self.api_key:
            request["api_key"] = self.api_key
        if self.api_base:
            request["api_base"] = self.api_base
        if self.temperature is not None:
            request["temperature"] = self.temperature
        if self.top_p is not None:
            request["top_p"] = self.top_p
        if self.max_tokens is not None:
            request["max_tokens"] = self.max_tokens
        if stop:
            request["stop"] = stop

        response = litellm.completion(**request)
        text = response.choices[0].message.content or ""
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


def setup_llm(
    config: dict,
    bedrock_setup,
    default_model_id: str,
    default_temperature: float,
    default_top_p: float,
    default_max_tokens: int,
):
    """Use LiteLLM when configured. Otherwise keep the existing Bedrock client."""
    if not _use_litellm(config):
        return bedrock_setup(config)

    model, cfg = _resolve_model(config, default_model_id)
    region = _first(cfg, "aws_region", "region")
    if region:
        os.environ.setdefault("AWS_REGION_NAME", str(region))
        os.environ.setdefault("AWS_DEFAULT_REGION", str(region))
    profile = _first(cfg, "aws_profile", "credentials_profile")
    if profile:
        os.environ.setdefault("AWS_PROFILE", str(profile))

    api_key = _first(cfg, "api_key")
    api_base = _first(cfg, "api_base")
    temperature = _first(cfg, "temperature")
    top_p = _first(cfg, "top_p")
    max_tokens = _first(cfg, "max_tokens")

    print(f"Setting up LiteLLM model: {model}")
    return LiteLLMChat(
        model_name=model,
        api_key=str(api_key) if api_key else None,
        api_base=str(api_base) if api_base else None,
        temperature=float(temperature) if temperature is not None else default_temperature,
        top_p=float(top_p) if top_p is not None else default_top_p,
        max_tokens=int(max_tokens) if max_tokens is not None else default_max_tokens,
    )
