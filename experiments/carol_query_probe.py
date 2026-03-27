from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

URL = "https://data.ntsb.gov/carol-main-public/api/Query/Main"
OUT = Path("/tmp/carol_probe")

CURRENT_PAYLOAD: dict[str, object] = {
    "ResultSetSize": 50,
    "ResultSetOffset": 0,
    "QueryGroups": [
        {
            "QueryRules": [
                {
                    "RuleType": "Simple",
                    "Values": ["Gas Transmission - Regulated"],
                    "Columns": ["Pipeline.PipelineType"],
                    "Operator": "is",
                    "overrideColumn": "",
                    "selectedOption": {
                        "FieldName": "PipelineType",
                        "DisplayText": "Pipeline type",
                        "Columns": ["Pipeline.PipelineType"],
                        "Selectable": True,
                        "InputType": "Dropdown",
                        "RuleType": 0,
                        "Options": None,
                        "TargetCollection": "cases",
                        "UnderDevelopment": True,
                    },
                }
            ],
            "AndOr": "and",
            "inLastSearch": False,
            "editedSinceLastSearch": False,
        }
    ],
    "AndOr": "and",
    "SortColumn": None,
    "SortDescending": True,
    "TargetCollection": "cases",
    "SessionId": 213594,
}


def _ensure_output_dir() -> None:
    OUT.mkdir(parents=True, exist_ok=True)


def _dump_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _save_probe_artifacts(name: str, payload: object, body: bytes) -> None:
    _dump_json(OUT / f"{name}.payload.json", payload)
    (OUT / f"{name}.body").write_bytes(body)


def _response_summary(
    *,
    name: str,
    status: int | None,
    content_type: str | None,
    body: bytes,
    error_message: str | None,
) -> tuple[dict[str, object], dict[str, Any] | None]:
    summary: dict[str, object] = {
        "experiment": name,
        "http_status": status,
        "content_type": content_type,
        "json_returned": False,
        "result_list_count": None,
        "results_len": None,
        "session_id_in_response": None,
        "error_message": error_message,
    }

    if not body:
        return summary, None

    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except Exception as error:  # pragma: no cover - experiment-only fallback
        if summary["error_message"] is None:
            summary["error_message"] = f"non-json-body: {type(error).__name__}: {error}"
        return summary, None

    summary["json_returned"] = True
    if not isinstance(data, dict):
        return summary, None

    summary["result_list_count"] = data.get("ResultListCount")
    results = data.get("Results")
    if isinstance(results, list):
        summary["results_len"] = len(results)
    summary["session_id_in_response"] = data.get("SessionId")
    if summary["error_message"] is None:
        for key in ("Message", "message", "Error", "error"):
            if data.get(key):
                summary["error_message"] = str(data[key])
                break
    return summary, data


def post_json(name: str, payload: dict[str, object]) -> tuple[dict[str, object], dict[str, Any] | None]:
    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    status: int | None = None
    content_type: str | None = None
    body = b""
    error_message: str | None = None

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status = response.status
            content_type = response.headers.get("content-type")
            body = response.read()
    except urllib.error.HTTPError as error:
        status = error.code
        content_type = error.headers.get("content-type")
        body = error.read()
        error_message = f"HTTPError: {error}"
    except Exception as error:  # pragma: no cover - environment-dependent
        error_message = f"{type(error).__name__}: {error}"

    _save_probe_artifacts(name, payload, body)
    return _response_summary(
        name=name,
        status=status,
        content_type=content_type,
        body=body,
        error_message=error_message,
    )


def main() -> None:
    _ensure_output_dir()
    results: list[dict[str, object]] = []

    current_summary, _ = post_json("01_as_is", dict(CURRENT_PAYLOAD))
    results.append(current_summary)

    no_session_payload = dict(CURRENT_PAYLOAD)
    no_session_payload.pop("SessionId", None)
    no_session_summary, no_session_data = post_json("02_no_session", no_session_payload)
    results.append(no_session_summary)

    if isinstance(no_session_data, dict) and no_session_data.get("SessionId") is not None:
        fresh_session_payload = dict(no_session_payload)
        fresh_session_payload["SessionId"] = no_session_data["SessionId"]
        fresh_session_summary, _ = post_json(
            "03_replay_with_returned_session",
            fresh_session_payload,
        )
        results.append(fresh_session_summary)
    else:
        results.append(
            {
                "experiment": "03_replay_with_returned_session",
                "http_status": None,
                "content_type": None,
                "json_returned": False,
                "result_list_count": None,
                "results_len": None,
                "session_id_in_response": None,
                "error_message": (
                    "No SessionId returned by no-session request; "
                    "fresh-session replay infeasible."
                ),
            }
        )

    no_rules_payload = dict(no_session_payload)
    no_rules_payload["QueryGroups"] = []
    no_rules_summary, _ = post_json("04_no_query_rules", no_rules_payload)
    results.append(no_rules_summary)

    minimal_rule_payload = {
        "ResultSetSize": CURRENT_PAYLOAD["ResultSetSize"],
        "ResultSetOffset": CURRENT_PAYLOAD["ResultSetOffset"],
        "QueryGroups": [
            {
                "QueryRules": [
                    {
                        "RuleType": "Simple",
                        "Values": ["Gas Transmission - Regulated"],
                        "Columns": ["Pipeline.PipelineType"],
                        "Operator": "is",
                        "overrideColumn": "",
                    }
                ],
                "AndOr": "and",
                "inLastSearch": False,
                "editedSinceLastSearch": False,
            }
        ],
        "AndOr": CURRENT_PAYLOAD["AndOr"],
        "SortColumn": CURRENT_PAYLOAD["SortColumn"],
        "SortDescending": CURRENT_PAYLOAD["SortDescending"],
        "TargetCollection": CURRENT_PAYLOAD["TargetCollection"],
    }
    minimal_rule_summary, _ = post_json(
        "05_no_session_minimal_rule",
        minimal_rule_payload,
    )
    results.append(minimal_rule_summary)

    output_path = Path("/tmp/carol_probe_results.json")
    output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"\nSaved results to {output_path}")
    print(f"Saved raw bodies and payloads under {OUT}")


if __name__ == "__main__":
    main()
