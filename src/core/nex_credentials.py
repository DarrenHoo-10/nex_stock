"""System data credentials fetched once by the service, never by a user request."""

import json
import os
import subprocess


_PROVIDERS = {"TUSHARE_TOKEN": "tushare", "BIYING_LICENCE": "biying"}
managed_credentials: dict[str, str] = {}


def load_nex_credentials() -> None:
    """Use the service account's nex login. Publish only a complete, validated pair."""
    pending = {}
    for key, provider in _PROVIDERS.items():
        try:
            result = subprocess.run(
                ["nex", "call", "nex-stock__credential_get", "--arg", f"provider={provider}", "--compact"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=15,
            )
            data = json.loads(result.stdout)
            if not isinstance(data, dict) or data.get("provider") != provider:
                raise ValueError
            value = data.get("credential")
            if not isinstance(value, str) or not value.strip() or not value.isprintable():
                raise ValueError
            pending[key] = value.strip()
        except (OSError, subprocess.SubprocessError, ValueError):
            # The CLI response and exception may contain secrets.
            raise SystemExit(f"Nex 无法加载 {provider} 凭据，请检查服务账号的 nex 登录和网关状态") from None
    managed_credentials.update(pending)


def screening_tushare_token() -> str:
    """Screening also supports the legacy environment alias outside managed deployments."""
    return (
        managed_credentials.get("TUSHARE_TOKEN")
        or os.getenv("TUSHARE_TOKEN", "").strip()
        or os.getenv("TUSHARE_API_TOKEN", "").strip()
    )
