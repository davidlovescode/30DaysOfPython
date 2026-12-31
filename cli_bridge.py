import asyncio
import json
import os
from pathlib import Path
import shutil

WORKSPACE = Path("/home/imbuvia/imbuvia/workspace")
CLI_LOCK = asyncio.Semaphore(1)
DEFAULT_TIMEOUT = 90
SAFE_PATH = f"{Path.home() / '.local' / 'bin'}:/usr/local/bin:/usr/bin:/bin"


def _resolve_bin(name: str) -> str:
    env_path = os.environ.get("PATH", SAFE_PATH)
    if str(Path.home() / ".local" / "bin") not in env_path:
        env_path = f"{SAFE_PATH}:{env_path}"
    binary = shutil.which(name, path=env_path)
    if not binary:
        raise FileNotFoundError(f"CLI binary not found: {name}")
    return binary


def _build_cmd(provider: str, prompt: str) -> list[str]:
    if provider == "claude":
        return [_resolve_bin("claude"), "-p", prompt, "--output-format", "json"]
    if provider == "codex":
        return [_resolve_bin("codex"), "exec", "-s", "read-only", prompt]
    if provider == "agy":
        return [
            _resolve_bin("agy"),
            "-p",
            prompt,
            "--output-format",
            "json",
            "--mode=plan",
        ]
    raise ValueError(f"Unsupported provider: {provider}")


async def run_cli(
    provider: str,
    prompt: str,
    timeout: int = DEFAULT_TIMEOUT,
    cwd: Path = WORKSPACE,
) -> dict[str, object]:
    cmd = _build_cmd(provider, prompt)
    env = os.environ.copy()
    env["PATH"] = f"{SAFE_PATH}:{env.get('PATH', '')}"

    async with CLI_LOCK:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd),
            env=env,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except TimeoutError:
            proc.kill()
            await proc.communicate()
            raise TimeoutError(f"{provider} timed out after {timeout}s")

    out = stdout.decode("utf-8", errors="replace").strip()
    err = stderr.decode("utf-8", errors="replace").strip()

    if proc.returncode != 0:
        raise RuntimeError(f"{provider} exited {proc.returncode}: {err or out}")

    if provider == "claude":
        payload = json.loads(out)
        if payload.get("is_error"):
            raise RuntimeError(f"claude error: {payload.get('result', err)}")
        return {"provider": provider, "text": payload.get("result", ""), "raw": payload}

    if provider == "agy":
        payload = json.loads(out)
        return {"provider": provider, "text": payload.get("response", ""), "raw": payload}

    return {"provider": provider, "text": out, "raw": None}
