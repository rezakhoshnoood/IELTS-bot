"""Start the private n8n editor in Codespaces without requiring bot credentials."""
import argparse
import os
import re
import subprocess
from pathlib import Path

try:
    from .setup import setup
except ImportError:  # python workspace/codespaces.py
    from setup import setup

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "workspace"


def read_env(path):
    values = {}
    for line in path.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def prepare(directory, environment):
    env_path = directory / ".env"
    token_path = directory / "secrets/bridge_token"
    if not env_path.exists() and not token_path.exists():
        setup(directory)
    if not env_path.exists() or not token_path.exists():
        raise ValueError("Incomplete workspace secrets. Restore the missing file; existing secrets were not overwritten.")
    values = read_env(env_path)
    name = environment.get("CODESPACE_NAME", "")
    domain = environment.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
    if not re.fullmatch(r"[a-zA-Z0-9-]+", name) or not re.fullmatch(r"[a-zA-Z0-9.-]+", domain):
        raise ValueError("Run this helper inside GitHub Codespaces (missing or invalid Codespace hostname)")
    url = f"https://{name}-5678.{domain}"
    values.update({"WORKSPACE_URL": url, "N8N_SECURE_COOKIE": "true"})
    # Codespaces secrets may be provided through environment variables. Never print or commit them.
    for key in ("BOT_TOKEN", "CHAT_ID", "COARENA_API_KEY"):
        if environment.get(key, "").strip():
            values[key] = environment[key].strip()
    if any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError("Configuration values must be single-line")
    env_path.chmod(0o600)
    env_path.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    return values, url


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "connect", "stop", "status"])
    args = parser.parse_args(argv)
    values, url = prepare(WORKSPACE, os.environ)
    command = ["docker", "compose", "--env-file", str(WORKSPACE / ".env"),
               "-f", str(WORKSPACE / "compose.yaml"), "-f", str(WORKSPACE / "compose.codespaces.yaml")]
    # Compose interpolates inactive services too; this placeholder only permits editor-only startup.
    # The bridge/listener are NEVER started using it.
    child_env = {**os.environ, **values}
    if not values.get("BOT_TOKEN"):
        child_env["BOT_TOKEN"] = "editor-only-not-a-bot-token"
    if args.action == "start":
        subprocess.run([*command, "up", "-d", "postgres", "n8n"], env=child_env, cwd=ROOT, check=True)
        print(f"Open your PRIVATE forwarded port: {url}")
        print("First visit: create an owner email and password. No default password exists.")
        print("The bot and daily schedule have NOT been started. See workspace/CODESPACES.md.")
    elif args.action == "connect":
        if not values.get("BOT_TOKEN") or not values.get("CHAT_ID"):
            raise ValueError("Fill BOT_TOKEN and CHAT_ID in workspace/.env or Codespaces secrets first")
        subprocess.run([*command, "up", "-d", "--build", "bot-api"], env=child_env, cwd=ROOT, check=True)
        print("Private bot bridge started. Import workflows and attach the Header Auth credential in n8n.")
        print("The listener is NOT started and scheduled workflows remain inactive until you activate them.")
    elif args.action == "stop":
        subprocess.run([*command, "--profile", "chat", "stop"], env=child_env, cwd=ROOT, check=True)
    else:
        subprocess.run([*command, "--profile", "chat", "ps"], env=child_env, cwd=ROOT, check=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        # Do not print subprocess environments or secret file contents.
        print(f"Workspace could not complete this action ({type(error).__name__}). "
              "Check Docker, Codespaces environment and private configuration; see workspace/CODESPACES.md.")
        raise SystemExit(1) from None
