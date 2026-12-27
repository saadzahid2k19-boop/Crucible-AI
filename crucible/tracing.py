"""Turns each recorded answer into an OpenTelemetry trace: the question, every request to the model, every tool call,
and the grades, with OpenTelemetry's names for AI agents (gen_ai.*).

Written to results/traces.jsonl in OpenTelemetry's own JSON format, one trace per line. Set OTEL_EXPORTER_OTLP_ENDPOINT
(for example http://localhost:4318) to send them to Jaeger, Grafana or Langfuse as well.
"""
import hashlib
import json
import os

LIMIT = 4000  # characters kept of a long tool result


def _value(v):
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    return {"stringValue": v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)[:LIMIT]}


def _attributes(pairs):
    return [{"key": k, "value": _value(v)} for k, v in pairs.items() if v is not None]


def _nano(seconds):
    return str(int(seconds * 1e9))


def trace(key, run, grades=()):
    """One trace for one recorded answer. grades: [{"name", "label", "why"}] from the grader and the detectors."""
    trace_id = hashlib.sha256((key + str(run["turns"][0]["steps"][0]["start"])).encode()).hexdigest()[:32]
    spans = []

    def span(name, start, end, attributes, parent="", kind=1, error=None, events=()):
        span_id = hashlib.sha256(f"{trace_id}{len(spans)}".encode()).hexdigest()[:16]
        spans.append({"traceId": trace_id, "spanId": span_id, "parentSpanId": parent, "name": name, "kind": kind,
                      "startTimeUnixNano": _nano(start), "endTimeUnixNano": _nano(end), "attributes": _attributes(attributes),
                      "events": list(events), "status": {"code": 2, "message": error} if error else {"code": 1}})
        return span_id

    for number, turn in enumerate(run["turns"]):
        steps, last = turn["steps"], number == len(run["turns"]) - 1
        end = max(s["end"] for s in steps)
        events = [{"name": "gen_ai.evaluation.result", "timeUnixNano": _nano(end), "attributes": _attributes(
            {"gen_ai.evaluation.name": g["name"], "gen_ai.evaluation.score.label": g["label"],
             "gen_ai.evaluation.explanation": g["why"]})} for g in grades] if last else []
        root = span(f"invoke_agent {run['agent']}", steps[0]["start"], end, {
            "gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": run["agent"], "gen_ai.conversation.id": key,
            "crucible.version": run["version"], "crucible.question": turn["question"], "crucible.answer": turn["answer"]},
            events=events)
        for s in steps:
            if s["type"] == "chat":
                span(f"chat {s['model']}", s["start"], s["end"], {
                    "gen_ai.operation.name": "chat", "gen_ai.provider.name": "gcp.gemini", "gen_ai.request.model": s["model"],
                    "gen_ai.usage.input_tokens": s["tokens_in"], "gen_ai.usage.output_tokens": s["tokens_out"]}, root, kind=3)
            else:
                error = s["result"].get("error") if isinstance(s["result"], dict) else None
                span(f"execute_tool {s['tool']}", s["start"], s["end"], {
                    "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": s["tool"],
                    "gen_ai.tool.call.arguments": s["args"], "gen_ai.tool.call.result": s["result"]}, root, error=error)
    return {"resourceSpans": [{"resource": {"attributes": _attributes({"service.name": "crucible-ai"})},
                               "scopeSpans": [{"scope": {"name": "crucible"}, "spans": spans}]}]}


def export(traces, path):
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in traces), encoding="utf-8")
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        import requests
        for t in traces:
            requests.post(endpoint.rstrip("/") + "/v1/traces", json=t, timeout=10).raise_for_status()
