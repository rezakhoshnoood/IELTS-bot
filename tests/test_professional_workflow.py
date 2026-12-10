import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from ielts_daily.content import EPOCH, fallback_lesson
from ielts_daily.formatting import render_messages

PATH = Path("workspace/templates/IELTS_Content_Studio.json")
WORKFLOW = json.loads(PATH.read_text())
NODES = {node["name"]: node for node in WORKFLOW["nodes"]}


def execute(name, item, upstream=None):
    if not shutil.which("node"):
        pytest.skip("Node required for n8n Code node tests; installed in CI")
    script = """const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0,'utf8'));
const fn = new Function('$input', '$', input.code);
try {
 const output = fn({first:()=>({json:input.item})}, (name)=>({first:()=>({json:input.upstream[name]})}));
 process.stdout.write(JSON.stringify({output}));
} catch(error) { process.stdout.write(JSON.stringify({error:error.message})); }
"""
    payload = {"code": NODES[name]["parameters"]["jsCode"], "item": item, "upstream": upstream or {}}
    result = subprocess.run(["node", "-e", script], input=json.dumps(payload), text=True,
                            capture_output=True, timeout=10, check=True)
    return json.loads(result.stdout)


def draft_for(offset=0):
    lesson = fallback_lesson(EPOCH + timedelta(days=offset))
    sample, analysis = render_messages(lesson)
    return {"date": lesson["date"], "task": lesson["task"], "topic": lesson["topic"],
            "source": lesson["source"], "sample_html": sample, "analysis_html": analysis, "chart": lesson["chart"]}


def test_export_defaults_are_safe_and_no_credentials_embedded():
    assert WORKFLOW["active"] is False
    assert WORKFLOW["settings"]["timezone"] == "Asia/Tehran"
    assignments = NODES["Content settings"]["parameters"]["assignments"]["assignments"]
    defaults = {a["name"]: a["value"] for a in assignments}
    assert defaults == {"bridgeBaseUrl": "http://127.0.0.1:8080", "manualMode": "preview", "requireAI": True}
    requests = [n for n in WORKFLOW["nodes"] if n["type"] == "n8n-nodes-base.httpRequest"]
    assert len(requests) == 4
    for node in requests:
        assert "credentials" not in node
        assert node["parameters"]["genericAuthType"] == "httpHeaderAuth"
        assert "$('Content settings')" in node["parameters"]["url"]
    assert NODES["Send checkpointed lesson"]["retryOnFail"] is False
    assert NODES["Generate or load daily draft"]["retryOnFail"] is False


def test_graph_references_real_nodes_and_is_acyclic():
    graph = {name: [] for name in NODES}
    for source, outputs in WORKFLOW["connections"].items():
        assert source in NODES
        for branch in outputs["main"]:
            for edge in branch:
                assert edge["node"] in NODES
                graph[source].append(edge["node"])
    visited, pending = set(), set()
    def visit(name):
        assert name not in pending
        if name in visited:
            return
        pending.add(name)
        for target in graph[name]:
            visit(target)
        pending.remove(name)
        visited.add(name)
    for name in graph:
        visit(name)
    assert graph["Generate or load daily draft"] == ["Quality gate"]
    assert graph["Send checkpointed lesson"] == ["Delivery receipt"]


@pytest.mark.parametrize("source,mode,expected", [("manual", "preview", "preview"), ("manual", "send", "send"),
                                                ("schedule", "preview", "send")])
def test_mode_resolution(source, mode, expected):
    result = execute("Resolve execution mode", {"bridgeBaseUrl": "http://127.0.0.1:8080",
                                              "manualMode": mode, "triggerSource": source})
    assert result["output"][0]["json"]["operation"] == expected


def test_unapproved_bridge_url_rejected():
    result = execute("Resolve execution mode", {"bridgeBaseUrl": "https://public.example", "manualMode": "preview"})
    assert "error" in result


@pytest.mark.parametrize("response", [{"ok": False}, {"ok": True, "provider_confirmed": True, "model": "other"}])
def test_ai_confirmation_enforces_exact_model(response):
    assert "error" in execute("Validate provider confirmation", response)


@pytest.mark.parametrize("offset", [0, 1])
def test_quality_gate_accepts_real_backend_drafts(offset):
    draft = draft_for(offset)
    result = execute("Quality gate", draft, {"Validate bot configuration": {
        "date": draft["date"], "operation": "preview", "model": "deepseek-v4-1-flash-1017", "requireAI": True}})
    assert result["output"][0]["json"]["task"] == draft["task"]


@pytest.mark.parametrize("change", [{"date": "2026-12-02"}, {"task": 1}, {"source": ""},
                                    {"chart": {"unexpected": True}}, {"sample_html": "incomplete"},
                                    {"analysis_html": "🧩" * 2000}])
def test_quality_gate_rejects_wrong_date_task_format_or_size(change):
    draft = {**draft_for(), **change}
    assert "error" in execute("Quality gate", draft, {"Validate bot configuration": {
        "date": "2026-12-01", "operation": "send", "model": "deepseek-v4-1-flash-1017", "requireAI": True}})


def test_preview_branch_has_no_delivery_and_returns_both_complete_messages():
    draft = draft_for()
    result = execute("Editorial preview - nothing sent", draft)["output"][0]["json"]
    assert result["result"] == "preview_only"
    assert result["sample_html"] == draft["sample_html"]
    assert result["analysis_html"] == draft["analysis_html"]
    assert "Editorial preview - nothing sent" not in WORKFLOW["connections"]


@pytest.mark.parametrize("sent,skipped,expected", [(2, 0, "telegram_accepted"), (0, 2, "already_checkpointed")])
def test_receipt_distinguishes_actual_send_from_checkpoints(sent, skipped, expected):
    result = execute("Delivery receipt", {"ok": True, "date": "2026-12-01", "task": 2,
                                         "sent": sent, "skipped": skipped, "total": 2},
                     {"Quality gate": draft_for()})
    assert result["output"][0]["json"]["result"] == expected


def test_invalid_receipt_fails_execution_instead_of_reporting_success():
    assert "error" in execute("Delivery receipt", {"ok": True, "date": "2026-12-01", "task": 2,
                                                   "sent": 0, "skipped": 0, "total": 2},
                               {"Quality gate": draft_for()})
