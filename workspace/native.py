"""Codespaces/Linux n8n runner without Docker; foreground services and private local SQLite data."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

try:
    from .codespaces import ROOT, WORKSPACE, prepare
except ImportError:
    from codespaces import ROOT, WORKSPACE, prepare

RUNTIME = ROOT / "data" / "n8n-native"
N8N_VERSION = "2.0.0"


class NativeError(RuntimeError):
    pass


def check_node():
    if not shutil.which("node") or not shutil.which("npm"):
        raise NativeError("Node.js/npm are missing. Select a Codespaces image with Node.js 22, "
                          "or rebuild with this repository's updated devcontainer.")
    result = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=15, check=True)
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)\s*", result.stdout)
    if not match:
        raise NativeError("Could not determine Node.js version")
    major, minor, _ = map(int, match.groups())
    if not (20 <= major <= 24) or (major == 20 and minor < 19):
        raise NativeError("n8n needs Node.js 20.19 through 24.x. Use Node.js 22 in Codespaces.")


def install(runtime):
    check_node()
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Installing in a separate prefix avoids changing this repository's Python app or global npm packages.
    subprocess.run(["npm", "install", "--prefix", str(runtime / "npm"), "--no-audit", "--no-fund",
                    f"n8n@{N8N_VERSION}"], check=True, cwd=ROOT)
    print("n8n installed privately. Next: python3 workspace/native.py start")


def native_env(values, runtime):
    env = dict(os.environ)
    # Do not give the web editor bot/AI credentials or unrelated inherited secrets.
    env = {k: v for k, v in env.items() if not any(s in k.upper() for s in
           ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "ENCRYPTION_KEY"))}
    env.update({
        "N8N_USER_FOLDER": str(runtime), "DB_TYPE": "sqlite",
        "N8N_ENCRYPTION_KEY": values["N8N_ENCRYPTION_KEY"],
        "N8N_LISTEN_ADDRESS": "0.0.0.0", "N8N_PORT": "5678",
        "N8N_EDITOR_BASE_URL": values["WORKSPACE_URL"], "WEBHOOK_URL": values["WORKSPACE_URL"] + "/",
        "N8N_SECURE_COOKIE": "true", "N8N_PROXY_HOPS": "1",
        "GENERIC_TIMEZONE": "Asia/Tehran", "TZ": "Asia/Tehran",
        "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true", "N8N_BLOCK_ENV_ACCESS_IN_NODE": "true",
        "N8N_BLOCK_FILE_ACCESS_TO_N8N_FILES": "true", "N8N_DIAGNOSTICS_ENABLED": "false",
        "N8N_PERSONALIZATION_ENABLED": "false", "N8N_RUNNERS_ENABLED": "true",
        "NODES_EXCLUDE": json.dumps(["n8n-nodes-base.executeCommand", "n8n-nodes-base.localFileTrigger",
                                     "n8n-nodes-base.readWriteFile"]),
        "EXECUTIONS_DATA_SAVE_ON_ERROR": "all", "EXECUTIONS_DATA_SAVE_ON_SUCCESS": "none",
        "EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS": "false", "EXECUTIONS_DATA_PRUNE": "true",
        "EXECUTIONS_DATA_MAX_AGE": "168",
    })
    return env


def export_workflows(directory):
    output = directory / "workflows"
    output.mkdir(parents=True, exist_ok=True)
    for path in (WORKSPACE / "workflows").glob("*.json"):
        workflow = json.loads(path.read_text())
        for node in workflow["nodes"]:
            params = node.get("parameters", {})
            if isinstance(params.get("url"), str):
                params["url"] = params["url"].replace("http://bot-api:8080/", "http://127.0.0.1:8080/")
        (output / path.name).write_text(json.dumps(workflow, ensure_ascii=False, indent=2) + "\n")
    return output


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "start", "bridge", "doctor"])
    args = parser.parse_args(argv)
    if args.action == "doctor":
        check_node()
        print("PASS: Node.js and npm available. Docker is not required by native mode.")
        print("n8n installed: " + str((RUNTIME / "npm/node_modules/.bin/n8n").exists()))
        return
    if args.action == "install":
        install(RUNTIME)
        return
    values, url = prepare(WORKSPACE, os.environ)
    RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
    RUNTIME.chmod(0o700)
    if args.action == "bridge":
        if not values.get("BOT_TOKEN") or not values.get("CHAT_ID"):
            raise NativeError("Fill BOT_TOKEN and CHAT_ID in workspace/.env before starting the bridge")
        child = {**os.environ, **values, "DATA_DIR": str(RUNTIME / "bot"),
                 "WORKSPACE_API_TOKEN_FILE": str(WORKSPACE / "secrets/bridge_token"),
                 "WORKSPACE_API_HOST": "127.0.0.1", "DAILY_DELIVERY_MODE": "actions"}
        print("Starting bot bridge on loopback only. Do NOT forward port 8080. Ctrl+C stops it.", flush=True)
        subprocess.run([sys.executable, "-m", "ielts_daily.workspace_api"], cwd=ROOT, env=child, check=True)
        return
    check_node()
    binary = RUNTIME / "npm/node_modules/.bin/n8n"
    package = RUNTIME / "npm/node_modules/n8n/package.json"
    if not binary.exists() or not package.exists():
        raise NativeError("Run python3 workspace/native.py install first")
    if json.loads(package.read_text()).get("version") != N8N_VERSION:
        raise NativeError("Unexpected n8n version. Re-run the native install command")
    output = export_workflows(RUNTIME)
    print(f"Open PRIVATE port 5678: {url}", flush=True)
    print(f"Import native workflows from {output}. Create your own owner email/password.", flush=True)
    print("Foreground service: keep this terminal running. Ctrl+C stops n8n. No bot or schedule started automatically.",
          flush=True)
    subprocess.run([str(binary), "start"], cwd=ROOT, env=native_env(values, RUNTIME), check=True)


if __name__ == "__main__":
    try:
        main()
    except NativeError as error:
        print(f"Native workspace: {error}")
        raise SystemExit(1) from None
    except KeyboardInterrupt:
        print("Workspace stopped.")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"Native startup failed ({type(error).__name__}). Check the preceding installation/startup output. "
              "Do not publish private configuration. See workspace/NATIVE.md.")
        raise SystemExit(1) from None
