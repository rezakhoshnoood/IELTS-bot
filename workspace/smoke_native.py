"""CI-only real n8n install verification: import workflows, migrate SQLite and await HTTP readiness."""
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    from .native import ROOT, RUNTIME, export_workflows, native_env
except ImportError:
    from native import ROOT, RUNTIME, export_workflows, native_env


def report_ci_log(log):
    log.seek(0)
    text = log.read()
    # Drop repeated TypeScript stack frames so the actual final cause fits GitHub's annotation limit.
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("at ")]
    tail = "\n".join(lines)[-3500:]
    print(tail)
    if os.getenv("GITHUB_ACTIONS") == "true":
        escaped = tail.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title=n8n runtime diagnostic::{escaped}")


def main():
    binary = RUNTIME / "npm/node_modules/.bin/n8n"
    with tempfile.TemporaryDirectory(prefix="n8n-smoke-") as tmp:
        folder = Path(tmp)
        folder.chmod(0o700)
        values = {"WORKSPACE_URL": "http://localhost:5678", "N8N_ENCRYPTION_KEY": os.urandom(32).hex()}
        env = native_env(values, folder)
        env["N8N_SECURE_COOKIE"] = "false"
        # Avoid optional Python task runner warnings: only HTTP nodes are needed by these workflows.
        workflows = export_workflows(folder)
        shutil.copyfile(ROOT / "workspace/templates/IELTS_Content_Studio.json",
                        workflows / "IELTS_Content_Studio.json")
        with (folder / "runtime.log").open("w+") as log:
            imported = subprocess.run([str(binary), "import:workflow", "--separate", f"--input={workflows}"],
                                      cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180)
            if imported.returncode:
                report_ci_log(log)  # CI contains random test credentials only, never real keys.
                raise RuntimeError("n8n could not import the supplied workflows")
            process = subprocess.Popen([str(binary), "start"], cwd=ROOT, env=env,
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 150
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        with urllib.request.urlopen("http://127.0.0.1:5678/healthz/readiness", timeout=3) as response:
                            if response.status == 200:
                                print("PASS: real n8n workflow import, SQLite migrations and HTTP readiness")
                                return
                    except (urllib.error.URLError, TimeoutError):
                        pass
                    time.sleep(1)
                report_ci_log(log)
                raise RuntimeError("n8n did not become ready")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    main()
