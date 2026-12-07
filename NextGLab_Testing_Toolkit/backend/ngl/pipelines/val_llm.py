"""Val-LLM: sequential step validation against protocol log windows."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

from langchain_core.messages import HumanMessage
from langchain_core.prompts import PromptTemplate

from ngl.pipelines.llm_backend import setup_llm

ProgressCb = Optional[Callable[[str], None]]
EventCb = Optional[Callable[[dict[str, Any]], None]]


class _Conversation:
    """Minimal prompt+LLM runner (LangChain 1.x no longer exports LLMChain here)."""

    def __init__(self, llm, prompt: PromptTemplate):
        self.llm = llm
        self.prompt = prompt

    def __call__(self, inputs: dict) -> dict:
        text = self.prompt.format(**inputs)
        resp = self.llm.invoke([HumanMessage(content=text)])
        content = getattr(resp, "content", None)
        if not isinstance(content, str):
            content = str(content or resp)
        return {"text": content}


def load_config(config_path: str | Path) -> dict:
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_log_data(log_file_path: str | Path) -> list:
    with open(log_file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_steps(steps: list[str] | str | Path) -> list[str]:
    if isinstance(steps, list):
        return [str(s).strip() for s in steps if str(s).strip()]
    path = Path(str(steps))
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(s).strip() for s in data if str(s).strip()]
        raise ValueError("steps JSON must be a list of strings")
    return [s.strip() for s in str(steps).split(",") if s.strip()]


def setup_bedrock_llm(config: dict):
    """Optional Bedrock fallback when LiteLLM is not configured."""
    try:
        from langchain_aws import ChatBedrock
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Bedrock fallback requires langchain-aws; configure llm.model for LiteLLM instead"
        ) from exc

    aws_config = config.get("aws", {})
    return ChatBedrock(
        model_id=aws_config.get("model_id", "meta.llama3-1-70b-instruct-v1:0"),
        region_name=aws_config.get("region", "us-east-1"),
        credentials_profile_name=aws_config.get("credentials_profile", None),
        model_kwargs={
            "temperature": aws_config.get("temperature", 0.2),
            "top_p": aws_config.get("top_p", 0.7),
            "max_tokens": aws_config.get("max_tokens", 30000),
        },
    )


def create_validation_prompt() -> PromptTemplate:
    return PromptTemplate.from_template(
        """
You are an assistant for O-RAN.
You will be provided with a particular step from a test case, log files from an experiment, and your task is to validate if the step has been performed.
Each step explicitly mentions a **message name**. To consider the step as executed, the message name must appear **exactly as written in the test case description** in the log file. Even slight variations, additional words, or different formatting do not qualify as an exact match.

The step in consideration is:
{tc}

The log file is:
{log}

If and only if the exact message name is present in the log file, the label will be 'Yes'. In all other cases, the label will be 'No'. Do not assume or infer equivalence between different names.

For example:
- If the message name in the test case step is "RRCSetup" and the log file contains "rrcSetup," the label is 'Yes' because the names are exactly the same.
- If the message name in the test case step is "RRCSetupRequest" and the log file contains "NGSetupRequest," the label is 'No' because the names are not identical.
- If the message name in the test case step is "RRCSetupRequest" and the log file contains "RRCSetupRequest," the label is 'Yes' because the names are exactly the same.
- If the message name in the test case step is "UL RRC MESSAGE TRANSFER" and the log file contains the name in brackets like "F1 Application Protocol (ULRRCMessageTransfer)," you can ignore brackets and spaces in the step, and this would be considered a match with the label 'Yes'.
- If the message name in the test case step is "INITIAL CONTEXT SETUP REQUEST" and the log file contains "CONTEXT SETUP REQUEST," the label is 'No' because the messages are not identical.
- While matching message names, ignore spaces and compare them in lowercase, as names are not case-sensitive.

Now, is the given step incorporated in this log file? Remember that if and only if the exact message name is present in the log file, the label will be 'Yes'. In all other cases, the label will be 'No'.

Additionally, to confidently label the step as completed, you must validate the sending and receiving entities and the communication platform:
- 'mac-nr' corresponds to communication between a UE and the gNB-DU.
- 'f1ap' corresponds to communication between the gNB-DU and gNB-CU.
- 'ngap' corresponds to communication between the gNB-CU and the AMF.
- 'e1ap' corresponds to communication between the gNB-CU-CP and the gNB-CU-UP
- A gNB-DU has a unique ID denoted by GNB-DU-ID, a UE has a UEId, and a gNB-CU has a GNB-CU-ID.
- If you see a UEId or GNB-DU-ID in 'mac-nr', it indicates communication between a UE and a gNB-DU, which helps further validate if the step was correctly executed.
- Ensure the communication occurs between the correct entities, and the message matches the step.
- For example, if the step specifies that the gNB-CU sends the "UL RRC MESSAGE TRANSFER" message to the gNB-DU, the log should mention the GNB-DU-ID and the corresponding message name in a matching form.

Please generate the label, a confidence score between 0-100, and a brief explanation of the result.

Label:
Confidence Score:
Explanation:
"""
    )


def build_conversation(config: dict) -> _Conversation:
    llm_cfg = dict(config.get("llm") or {})
    model = (llm_cfg.get("model") or "").strip()
    if not model:
        raise RuntimeError(
            "No LLM model configured. Set llm.model in config/litellm-config.json "
            "or DEFAULT_LLM_MODEL / toolkit.yaml, and provide API credentials."
        )
    llm = setup_llm(
        config,
        bedrock_setup=setup_bedrock_llm,
        default_model_id=model,
        default_temperature=float(llm_cfg.get("temperature", 0.2)),
        default_top_p=float(llm_cfg.get("top_p", 0.7)),
        default_max_tokens=int(llm_cfg.get("max_tokens", 4000)),
    )
    return _Conversation(llm=llm, prompt=create_validation_prompt())


def run_test(step: str, log_window: dict, window_index: int, conversation: _Conversation) -> dict:
    out = conversation({"tc": step, "log": json.dumps(log_window, indent=2)})
    text = out["text"]
    label_match = re.search(r"Label:\s*(\w+)", text, re.IGNORECASE)
    confidence_match = re.search(r"Confidence Score:\s*(\d+)", text)
    label = label_match.group(1) if label_match else "Not Found"
    confidence_score = int(confidence_match.group(1)) if confidence_match else 0
    return {
        "log_window": window_index,
        "label": label,
        "confidence_score": confidence_score,
        "text": text,
    }


def validate_steps(
    tc_steps: list[str],
    log_data: list,
    conversation: _Conversation,
    progress_cb: ProgressCb = None,
    event_cb: EventCb = None,
) -> list[dict[str, Any]]:
    """Sequential, monotonic scan — Val-LLM algorithm (AI5GTest-Demo live loop)."""
    results: list[dict[str, Any]] = []
    step = 1
    window_index = 0

    def emit(ev: dict[str, Any]) -> None:
        if event_cb:
            event_cb(ev)

    emit(
        {
            "type": "start",
            "steps_total": len(tc_steps),
            "logs_total": len(log_data),
            "status": f"Starting Val-LLM · {len(tc_steps)} steps · {len(log_data)} log windows",
        }
    )

    while step <= len(tc_steps):
        status = f"Analyzing log windows for step {step}/{len(tc_steps)}…"
        if progress_cb:
            progress_cb(status)
        emit({"type": "status", "step": step, "status": status})
        found = False
        while window_index < len(log_data):
            log_window = log_data[window_index]
            emit(
                {
                    "type": "status",
                    "step": step,
                    "log_index": window_index,
                    "status": f"Analyzing log {window_index + 1}/{len(log_data)} for step {step}…",
                }
            )
            result = run_test(tc_steps[step - 1], log_window, window_index, conversation)
            result["step"] = step
            results.append(result)
            label = str(result.get("label") or "")
            emit(
                {
                    "type": "compare",
                    "step": step,
                    "log_index": window_index,
                    "label": label,
                    "confidence_score": result.get("confidence_score", 0),
                    "explanation": result.get("text") or "",
                    "result": result,
                    "status": f"Log {window_index + 1} · Step {step} · {label}",
                }
            )
            if label.upper() == "YES":
                emit(
                    {
                        "type": "found",
                        "step": step,
                        "log_index": window_index,
                        "label": label,
                        "confidence_score": result.get("confidence_score", 0),
                        "explanation": result.get("text") or "",
                        "result": result,
                        "status": f"Step {step} obtained at log {window_index + 1}",
                    }
                )
                window_index += 1
                step += 1
                found = True
                break
            window_index += 1

        if not found:
            miss = {
                "step": step,
                "log_window": None,
                "label": "Not Found",
                "confidence_score": 0,
                "text": "The algorithm has converged as we have exhausted the log windows.",
            }
            results.append(miss)
            emit(
                {
                    "type": "miss",
                    "step": step,
                    "result": miss,
                    "status": f"Val-LLM fail · step {step} not found (logs exhausted)",
                }
            )
            break

    yes = sum(1 for r in results if str(r.get("label", "")).upper() == "YES")
    emit(
        {
            "type": "complete",
            "results": results,
            "summary": {"total_rows": len(results), "yes": yes, "steps": len(tc_steps)},
            "status": f"Val-LLM complete · {yes}/{len(tc_steps)} steps matched",
        }
    )
    return results


def run_validation(
    *,
    steps: list[str],
    log_data: list,
    config: dict,
    progress_cb: ProgressCb = None,
    event_cb: EventCb = None,
) -> list[dict[str, Any]]:
    conversation = build_conversation(config)
    return validate_steps(
        steps, log_data, conversation, progress_cb=progress_cb, event_cb=event_cb
    )
