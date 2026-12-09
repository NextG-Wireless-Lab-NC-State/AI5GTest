"""NextGLab Testing Toolkit settings (env + toolkit.yaml)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from ngl.toolkit_config import load_toolkit, product_name, repo_root, resolve_path

_REPO_ROOT = repo_root()
_DEFAULT_DATA = _REPO_ROOT / "data"


def _tk_paths() -> dict[str, Any]:
    return dict(load_toolkit().get("paths") or {})


def _tk_llm() -> dict[str, Any]:
    return dict(load_toolkit().get("llm") or {})


def _tk_agent() -> dict[str, Any]:
    return dict(load_toolkit().get("agent") or {})


def _tk_gen() -> dict[str, Any]:
    return dict(load_toolkit().get("gen") or {})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    agent_backend: Literal["opencode", "legacy"] = "opencode"
    llm_backend: Literal["vllm", "ollama", "openai", "litellm"] = "litellm"
    llm_api_key: str = Field(default="", validation_alias=AliasChoices("LLM_API_KEY", "llm_api_key"))
    litellm_base_url: str = Field(default="", validation_alias=AliasChoices("LITELLM_BASE_URL"))
    litellm_api_key: str = Field(default="", validation_alias=AliasChoices("LITELLM_API_KEY"))
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    )
    deepseek_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("DEEPSEEK_API_KEY"),
    )
    ollama_url: str = "http://127.0.0.1:11434"
    openai_base_url: str = "https://api.openai.com/v1"

    opencode_base_url: str = Field(
        default="http://127.0.0.1:4096",
        validation_alias=AliasChoices("OPENCODE_BASE_URL", "AGENT_BASE_URL"),
    )
    opencode_agent: str = Field(
        default="",
        validation_alias=AliasChoices("OPENCODE_AGENT", "AGENT_NAME"),
    )
    opencode_model: str = Field(
        default="",
        validation_alias=AliasChoices("OPENCODE_MODEL", "AGENT_MODEL"),
    )
    opencode_password: str = Field(
        default="",
        validation_alias=AliasChoices("OPENCODE_PASSWORD", "AGENT_PASSWORD"),
    )
    opencode_directory: Path = Field(default=_REPO_ROOT)

    data_dir_env: Path | None = Field(default=None, validation_alias=AliasChoices("DATA_DIR"))
    ngl_db_path: Path | None = None
    genllm_data_dir: Path | None = None
    genllm_faiss_dir: Path | None = None
    genllm_export_dir: Path | None = None
    litellm_config_path: Path = Field(
        default=_REPO_ROOT / "config" / "litellm-config.json",
        validation_alias=AliasChoices("LITELLM_CONFIG_PATH", "NGL_LITELLM_CONFIG"),
    )

    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    default_llm_model: str = Field(
        default="",
        validation_alias=AliasChoices("DEFAULT_LLM_MODEL", "default_llm_model"),
    )

    @property
    def product(self) -> str:
        return product_name()

    @property
    def data_dir(self) -> Path:
        if self.data_dir_env is not None:
            return self.data_dir_env
        return resolve_path(_tk_paths().get("data_dir"), _DEFAULT_DATA)

    @property
    def db_path(self) -> Path:
        if self.ngl_db_path is not None:
            return self.ngl_db_path
        return self.data_dir / "nextglab.sqlite3"

    @property
    def faiss_dir(self) -> Path:
        if self.genllm_faiss_dir is not None:
            return self.genllm_faiss_dir
        return resolve_path(_tk_paths().get("faiss_dir"), self.data_dir / "faiss")

    @property
    def export_dir(self) -> Path:
        if self.genllm_export_dir is not None:
            return self.genllm_export_dir
        return resolve_path(_tk_paths().get("exports_dir"), self.data_dir / "exports")

    @property
    def logs_dir(self) -> Path:
        return resolve_path(_tk_paths().get("logs_dir"), self.data_dir / "logs")

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def testcases_dir(self) -> Path:
        return resolve_path(
            _tk_paths().get("testcases_dir"), self.data_dir / "testcases"
        )

    @property
    def runs_dir(self) -> Path:
        return resolve_path(_tk_paths().get("runs_dir"), self.data_dir / "runs")

    @property
    def uses_agent_engine(self) -> bool:
        return self.agent_backend == "opencode"

    @property
    def agent_name(self) -> str:
        if self.opencode_agent.strip():
            return self.opencode_agent.strip()
        return str(_tk_agent().get("name") or "nextglab-testing")

    @property
    def gen_defaults(self) -> dict[str, str | int]:
        g = _tk_gen()
        # litellm-config.json faiss block can override toolkit.yaml
        faiss_overlay: dict[str, Any] = {}
        try:
            cfg = self.llm_config_dict()
            faiss_overlay = dict(cfg.get("faiss") or {})
        except Exception:  # noqa: BLE001
            faiss_overlay = {}
        device = (
            str(faiss_overlay.get("device") or g.get("device") or "").strip()
            or str((_tk_llm().get("device") or "cpu"))
        )
        return {
            "hf_repo": str(faiss_overlay.get("hf_repo") or g.get("hf_repo") or "").strip(),
            "embedding_model": str(
                faiss_overlay.get("embedding_model") or g.get("embedding_model") or ""
            ).strip(),
            "reranker_model": str(
                faiss_overlay.get("reranker_model") or g.get("reranker_model") or ""
            ).strip(),
            "retrieve_k": int(
                faiss_overlay.get("retrieve_k") or g.get("retrieve_k") or 100
            ),
            "device": device,
        }

    def ensure_dirs(self) -> None:
        for p in (
            self.data_dir,
            self.faiss_dir,
            self.export_dir,
            self.logs_dir,
            self.uploads_dir,
            self.testcases_dir,
            self.runs_dir,
            self.db_path.parent,
        ):
            p.mkdir(parents=True, exist_ok=True)

    def llm_config_dict(self) -> dict:
        import json

        path = self.litellm_config_path
        cfg: dict[str, Any] = {}
        if path.is_file():
            cfg = json.loads(path.read_text(encoding="utf-8"))
        else:
            example = _REPO_ROOT / "config" / "litellm-config.example.json"
            if example.is_file():
                cfg = json.loads(example.read_text(encoding="utf-8"))

        tk = _tk_llm()
        llm = dict(cfg.get("llm") or {})
        # toolkit.yaml fills blanks; env / file win when set
        for key in ("model", "api_base", "temperature", "top_p", "max_tokens"):
            if (llm.get(key) in (None, "")) and tk.get(key) not in (None, ""):
                llm[key] = tk[key]
        if self.default_llm_model and not llm.get("model"):
            llm["model"] = self.default_llm_model
        if self.litellm_api_key and not llm.get("api_key"):
            llm["api_key"] = self.litellm_api_key
        if self.llm_api_key and not llm.get("api_key"):
            llm["api_key"] = self.llm_api_key
        # Google AI Studio / Gemini keys (testing preset uses gemini/… models).
        if self.deepseek_api_key and not llm.get("api_key"):
            llm["api_key"] = self.deepseek_api_key
        if self.gemini_api_key and not llm.get("api_key"):
            llm["api_key"] = self.gemini_api_key
        if self.litellm_base_url and not llm.get("api_base"):
            llm["api_base"] = self.litellm_base_url
        cfg["llm"] = llm
        if "device" not in cfg or not cfg.get("device"):
            cfg["device"] = tk.get("device") or "cpu"
        roles = dict(cfg.get("roles") or {})
        for role, val in (tk.get("roles") or {}).items():
            if role not in roles or not roles[role]:
                roles[role] = val or {}
        cfg["roles"] = roles
        return cfg

    def resolved_agent_model(self) -> str:
        """OpenCode / Agent model: env OPENCODE_MODEL → roles.agent → shared llm.model."""
        if self.opencode_model.strip():
            return self.opencode_model.strip()
        cfg = self.llm_config_dict()
        agent = dict((cfg.get("roles") or {}).get("agent") or {})
        if str(agent.get("model") or "").strip():
            return str(agent["model"]).strip()
        tk_agent = _tk_agent()
        if str(tk_agent.get("model") or "").strip():
            return str(tk_agent["model"]).strip()
        return str((cfg.get("llm") or {}).get("model") or self.default_llm_model or "").strip()

    def role_llm(self, role: str) -> dict[str, Any]:
        """Merge base llm with role overlay. Roles: generator|validator|agent|fixer.

        Empty role model inherits shared. fixer inherits validator then shared.
        agent inherits resolved_agent_model().
        """
        cfg = self.llm_config_dict()
        base = dict(cfg.get("llm") or {})
        roles = dict(cfg.get("roles") or {})
        overlay = dict(roles.get(role) or {})
        if role == "fixer" and not str(overlay.get("model") or "").strip():
            overlay = {**dict(roles.get("validator") or {}), **overlay}
        if role == "agent" and not str(overlay.get("model") or "").strip():
            am = self.resolved_agent_model()
            if am:
                overlay = {**overlay, "model": am}
        merged = {**base, **{k: v for k, v in overlay.items() if v not in (None, "")}}
        return {"llm": merged, "aws": cfg.get("aws") or {}, "device": cfg.get("device")}


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    # Apply agent name default from toolkit if env empty
    if not settings.opencode_agent:
        object.__setattr__(settings, "opencode_agent", settings.agent_name)
    settings.ensure_dirs()
    return settings
