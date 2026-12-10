"""Generate local secrets once. Never print credentials or overwrite an existing workspace."""
import os
import secrets
from pathlib import Path


def setup(directory):
    directory = Path(directory)
    env = directory / ".env"
    secret = directory / "secrets" / "bridge_token"
    if env.exists() or secret.exists():
        raise FileExistsError("Workspace secrets already exist; refusing to overwrite. Back them up before changes.")
    directory.mkdir(parents=True, exist_ok=True)
    secret.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Compose file-backed secrets must be readable by the non-root bot inside the container.
    # Parent directory on the host remains mode 0700.
    with secret.open("x") as out:
        out.write(secrets.token_urlsafe(48) + "\n")
    secret.chmod(0o444)
    text = (f"POSTGRES_PASSWORD={secrets.token_urlsafe(36)}\n"
            f"N8N_ENCRYPTION_KEY={secrets.token_hex(32)}\n"
            "BOT_TOKEN=\nCHAT_ID=752950926\nCOARENA_API_KEY=\n"
            "COARENA_BASE_URL=https://coarena.ai/api/v1\nCOARENA_MODEL=deepseek-v4-1-flash-1017\n"
            "WORKSPACE_URL=http://localhost:5678\nWORKSPACE_DOMAIN=\nN8N_SECURE_COOKIE=false\n")
    fd = os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(text)
    print("Local configuration generated. Fill BOT_TOKEN and COARENA_API_KEY in workspace/.env privately.")
    print("Create your owner email/password on n8n's first-run screen through the SSH tunnel.")


if __name__ == "__main__":
    setup(Path(__file__).resolve().parent)
