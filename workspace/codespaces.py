"""Start the private n8n editor in Codespaces without requiring bot credentials."""
import argparse
import os
import re
import shutil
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


class WorkspaceError(RuntimeError):
    """Only explicitly safe diagnostic messages belong here."""


def preflight():
    if shutil.which("docker") is None:
        raise WorkspaceError(
            "Docker command was not found. In Codespaces press Ctrl+Shift+P (Mac: Cmd+Shift+P), "
            "choose 'Codespaces: Rebuild Container', and use this repository's devcontainer. "
            "If it failed to build, inspect the creation log. Do not delete .env or secrets.")
    checks = [(["docker", "compose", "version"],
               "Docker Compose v2 is unavailable. Rebuild using this repository's devcontainer."),
              (["docker", "info"],
               "Docker is installed but its engine is not reachable. Wait for startup, then retry. "
               "If it persists, inspect the Codespaces creation log and Docker permissions; do not delete volumes.")]
    for command, message in checks:
        try:
            result = subprocess.run(command, capture_output=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise WorkspaceError(message) from None
        if result.returncode != 0:
            raise WorkspaceError(message)
    for name in ("compose.yaml", "compose.codespaces.yaml"):
        if not (WORKSPACE / name).is_file():
            raise WorkspaceError(f"Missing workspace/{name}. Update the repository before starting the panel.")


def doctor():
    print("Checking Docker, Compose, engine and workspace files; credentials are not printed.")
    preflight()
    if not os.getenv("CODESPACE_NAME"):
        raise WorkspaceError("This helper must run inside GitHub Codespaces, not a local terminal or Actions runner.")
    env_exists = (WORKSPACE / ".env").is_file()
    token_exists = (WORKSPACE / "secrets/bridge_token").is_file()
    if env_exists != token_exists:
        raise WorkspaceError("Private configuration is incomplete. Restore the missing configuration file "
                             "from backup; do not overwrite the existing encryption key.")
    print("PASS: Docker, Compose, engine and repository files are available.")
    print("Private configuration: " + ("present (values not inspected)" if env_exists else "not created yet; start will create it"))
    print("Next: python3 workspace/codespaces.py start")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "connect", "stop", "status", "doctor"])
    args = parser.parse_args(argv)
    if args.action == "doctor":
        doctor()
        return
    preflight()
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
    except WorkspaceError as error:
        print(f"Workspace diagnostic: {error}")
        raise SystemExit(1) from None
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        # Do not print subprocess environments or secret file contents.
        print(f"Workspace could not complete this action ({type(error).__name__}). "
              "Run: python3 workspace/codespaces.py doctor . "
              "No credentials were printed. See workspace/CODESPACES.md.")
        raise SystemExit(1) from None
