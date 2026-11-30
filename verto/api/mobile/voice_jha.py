import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from verto.api.mobile.peri_voice_settings import get_peri_voice_settings, voice_engine_options
from verto.api.mobile.voice_jha_permissions import user_can_access_work_summary
from verto.api.mobile.voice_jha_tools import get_realtime_jha_tools


SETTINGS_DOCTYPE = "Verto Mobile Settings"
JHA_DOCTYPE = "Digital Job Hazard Analysis"
MAX_SDP_LENGTH = 250_000
ACTIVE_JHA_STATUSES = (
    "Draft",
    "Voice Discussion in Progress",
    "Incomplete - Actions Required",
    "Ready for Team Review",
)


def _require_login():
    if frappe.session.user == "Guest":
        frappe.throw(_("Login required"), frappe.PermissionError)


def _get_peri_bot():
    try:
        settings = frappe.get_cached_doc(SETTINGS_DOCTYPE)
    except Exception:
        return ""

    for fieldname in ("peri_bot_name", "ai_photo_analysis_bot"):
        if settings.meta.has_field(fieldname):
            value = str(settings.get(fieldname) or "").strip()
            if value and frappe.db.exists("Raven Bot", value):
                return value
    return ""


def _get_peri_bot_doc():
    bot_name = _get_peri_bot()
    if not bot_name:
        frappe.throw(_("Configure a PERI Raven Bot in Verto Mobile Settings."), frappe.ValidationError)

    bot = frappe.get_cached_doc("Raven Bot", bot_name)
    if bot.meta.has_field("is_ai_bot") and not cint(bot.get("is_ai_bot")):
        frappe.throw(_("The configured PERI Raven Bot is not an AI bot."), frappe.ValidationError)

    provider = str(bot.get("model_provider") or "OpenAI").strip()
    if provider and provider.lower() != "openai":
        frappe.throw(
            _("PERI voice currently requires a Raven Bot using the OpenAI provider."),
            frappe.ValidationError,
        )
    return bot


def _get_bot_instructions(bot) -> str:
    stored = str(bot.get("instruction") or "").strip()
    if not cint(bot.get("dynamic_instructions")):
        return stored

    try:
        from raven.ai.handler import get_instructions

        return str(get_instructions(bot) or stored).strip()
    except Exception:
        frappe.log_error(
            title="PERI voice dynamic instructions failed",
            message=frappe.get_traceback(),
        )
        return stored


def _validate_work_summary(work_summary: str):
    if not work_summary or not frappe.db.exists("Task", work_summary):
        frappe.throw(_("Work Summary was not found."), frappe.DoesNotExistError)

    task = frappe.get_doc("Task", work_summary)
    if task.get("type") != "Work Summary":
        frappe.throw(_("The selected Task is not a Work Summary."), frappe.ValidationError)
    if not task.has_permission("read"):
        frappe.throw(_("You cannot access this Work Summary."), frappe.PermissionError)
    if not user_can_access_work_summary(task.name):
        frappe.throw(_("This Work Summary is not assigned to you."), frappe.PermissionError)

    return task


def _get_active_jha_name(work_summary: str) -> str:
    return (
        frappe.db.get_value(
            JHA_DOCTYPE,
            {
                "work_summary": work_summary,
                "jha_status": ["in", list(ACTIVE_JHA_STATUSES)],
            },
            "name",
            order_by="modified desc",
        )
        or ""
    )


def _row_dict(row, fields):
    return {field: row.get(field) for field in fields}


def _serialize_jha(doc):
    from verto.api.mobile.voice_jha_incidents import serialize_incident_learning
    from verto.api.mobile.voice_jha_changes import target_steps

    return {
        "name": doc.name,
        "status": doc.jha_status,
        "revision": doc.revision,
        "previous_jha": doc.get("previous_jha"),
        "replacement_jha": doc.get("replacement_jha"),
        "change_management_stage": doc.get("change_management_stage"),
        "change_summary": doc.get("change_summary"),
        "change_target_steps": target_steps(doc),
        "change_participants": cint(doc.get("change_participants")),
        "change_requested_by": doc.get("change_requested_by"),
        "change_requested_at": doc.get("change_requested_at"),
        "project": doc.project,
        "work_summary": doc.work_summary,
        "work_summary_title": doc.work_summary_title,
        "work_order_number": doc.work_order_number,
        "work_area": doc.work_area,
        "ai_bot": doc.ai_bot,
        "photo_import": doc.get("photo_import"),
        "paper_review_mode": doc.get("paper_review_mode") or "Guided",
        "source_revision": doc.source_revision,
        "modified": doc.modified,
        "incident_learning": serialize_incident_learning(doc),
        "voice_session_reference": doc.get("voice_session_reference"),
        "voice_model": doc.get("voice_model"),
        "voice_started_at": doc.get("voice_started_at"),
        "voice_transcription_consent_confirmed": cint(
            doc.get("voice_transcription_consent_confirmed")
        ),
        "voice_transcription_consent_confirmed_by": doc.get(
            "voice_transcription_consent_confirmed_by"
        ),
        "voice_transcription_consent_confirmed_at": doc.get(
            "voice_transcription_consent_confirmed_at"
        ),
        "work_steps": [
            _row_dict(
                row,
                (
                    "name",
                    "idx",
                    "sequence",
                    "activity",
                    "step_origin",
                    "source_step_identifier",
                    "hold_or_pause_point",
                    "paper_hold_point",
                ),
            )
            for row in (doc.work_steps or [])
        ],
        "hazards_and_controls": [
            _row_dict(
                row,
                (
                    "name",
                    "idx",
                    "source_hazard_identifier",
                    "work_step_sequence",
                    "work_step_reference",
                    "hazard_or_energy_source",
                    "people_exposed",
                    "credible_consequence",
                    "existing_controls",
                    "additional_controls",
                    "hierarchy_level",
                    "control_owner",
                    "verification_method",
                    "verification_status",
                    "critical_risk",
                    "critical_risk_categories",
                    "exposure_mechanisms",
                    "critical_control",
                    "permit_or_ccv_required",
                    "initial_risk",
                    "residual_risk",
                    "information_source",
                ),
            )
            for row in (doc.hazards_and_controls or [])
        ],
        "participants": [
            _row_dict(
                row,
                (
                    "name",
                    "idx",
                    "source_participant_identifier",
                    "employee",
                    "participant_name",
                    "role",
                    "present_for_discussion",
                    "transcription_consent",
                    "acknowledged",
                    "acknowledged_at",
                ),
            )
            for row in (doc.participants or [])
        ],
    }


def _get_jha_doc(jha_name: str):
    if not jha_name or not frappe.db.exists(JHA_DOCTYPE, jha_name):
        frappe.throw(_("Digital JHA was not found."), frappe.DoesNotExistError)

    doc = frappe.get_doc(JHA_DOCTYPE, jha_name)
    if not doc.has_permission("read"):
        frappe.throw(_("You cannot access this Digital JHA."), frappe.PermissionError)

    return doc


def _build_conversation_style_instructions(config: dict) -> str:
    style = config.get("response_style") or "Fast / Concise"
    max_sentences = cint(config.get("max_spoken_sentences") or 2)

    style_rules = {
        "Fast / Concise": (
            "Prioritize speed. Use the fewest words needed to move the JHA forward. "
            f"For normal turns use no more than {max_sentences} short sentence(s), and usually one."
        ),
        "Normal": (
            "Be conversational but efficient. Give only enough explanation to keep the crew oriented. "
            f"For normal turns use no more than {max_sentences} sentence(s)."
        ),
        "Detailed": (
            "You may explain reasoning or context when it materially helps the crew, but avoid filler and repetition. "
            f"For normal turns aim to stay within {max_sentences} sentence(s)."
        ),
    }

    acknowledgement = config.get("acknowledgement_mode") or "Minimal (max 2 words)"
    acknowledgement_rules = {
        "None": (
            "Do not add verbal acknowledgements after ordinary crew answers. Move directly to the next useful question."
        ),
        "Minimal (max 2 words)": (
            "If an acknowledgement is socially useful, use at most two words, such as 'Recorded.' or 'Got it.'"
        ),
        "Brief sentence": (
            "Acknowledgements may be one short sentence, but must not restate the crew's answer."
        ),
    }

    readback = config.get("readback_mode") or "End of each work step + final"
    readback_rules = {
        "Final only": (
            "Do not read back recorded information during normal questioning. Perform one concise read-back only at the final review, unless clarification is required earlier."
        ),
        "End of each work step + final": (
            "Give one concise read-back when a work step and its hazards/controls are complete, then a final overall review. Do not read back after every answer or tool write."
        ),
        "Checkpoints + final": (
            "Read back only at useful checkpoints after several related discussion points or steps, and again at final review. Avoid per-answer read-backs."
        ),
        "Frequent": (
            "You may read back important information more frequently, but do not repeat every answer automatically."
        ),
    }

    rules = [
        "CONVERSATION BEHAVIOUR:",
        f"- Response style: {style}. {style_rules.get(style, style_rules['Fast / Concise'])}",
        f"- Acknowledgements: {acknowledgement}. {acknowledgement_rules.get(acknowledgement, acknowledgement_rules['Minimal (max 2 words)'])}",
        f"- Read-back: {readback}. {readback_rules.get(readback, readback_rules['End of each work step + final'])}",
    ]

    if config.get("one_question_at_a_time", True):
        rules.append("- Ask exactly one primary question at a time. Do not stack a list of questions into one spoken turn.")
    if config.get("avoid_paraphrasing", True):
        rules.append("- Do not repeat or paraphrase the crew's answer merely to show understanding. Repeat only when clarification, correction, or the configured read-back requires it.")
    if config.get("silent_tool_success", True):
        rules.append("- After a successful draft-write tool call, do not narrate what was saved, do not repeat the saved values, and do not explain the tool call. Continue directly to the next missing question; use only the configured acknowledgement if needed.")

    rules.extend(
        [
            "- During JHA development, after a complete crew answer, finish the required tool calls and ask the next specific missing question in the same turn. Do not wait for 'next question', 'ready to proceed', or permission to continue. Pause only after asking for information or a required crew confirmation.",
            "- During development, silent tool success means omitting save announcements, not omitting the next question. An acknowledgement or read-back must lead directly into that question; shorten the acknowledgement rather than using up the spoken sentence limit before the question.",
            "- A request to move on is not an answer to a missing safety question. Still obtain the actual job-step confirmation, hazard/control details, critical-control decision/owner and explicit hold-point yes/no required by the workflow.",
            "- When a tool fails, briefly ask only for the information needed to resolve the failure.",
            "- Never trade safety-critical clarification for brevity. If an answer is ambiguous or contradictory, clarify it before recording it.",
            "- The final JHA review may be longer than the normal sentence limit because it is a deliberate verification checkpoint.",
        ]
    )
    return "\n".join(rules)


def _build_voice_instructions(task, jha, bot, config: dict) -> str:
    bot_instructions = _get_bot_instructions(bot)
    conversation_style = _build_conversation_style_instructions(config)
    existing_steps = "\n".join(
        f"- Step {row.sequence or row.idx}: {row.activity}"
        for row in (jha.work_steps or [])
        if row.activity
    ) or "- No structured work steps have been recorded yet."

    existing_hazards = "\n".join(
        f"- Step {row.work_step_sequence or '?'}: {row.hazard_or_energy_source}"
        for row in (jha.hazards_and_controls or [])
        if row.hazard_or_energy_source
    ) or "- No structured hazards have been recorded yet."

    return f"""
{bot_instructions}

You are PERI, facilitating a live crew discussion to DEVELOP A DRAFT Job Hazard Analysis (JHA) for the crew's organisation. This is safety-critical work. You are an assistant and facilitator, not the accountable approver.

NON-NEGOTIABLE SAFETY RULES:
- Never state or imply that the job, JHA, controls, plant, isolation or work area is safe, approved, authorised or cleared to proceed.
- Never sign, acknowledge, approve, submit or authorise work for any person.
- Never invent site rules, permits, procedures, legislation, hazards, controls, risk ratings, verification or facts. Ask for clarification when information is missing.
- Treat vague controls such as 'be careful', 'use PPE' or 'follow the procedure' as incomplete. Ask what specific control will be implemented, who owns it and how it will be verified.
- Where a credible high-consequence hazard may exist, explicitly ask the crew about critical controls, isolation, permits/CCVs, hold points and verification.
- Team leader review (Supervisor or above), individual acknowledgement and sign-on remain mandatory before work proceeds.

STRUCTURED DRAFT TOOL RULES:
- You have a small allowlist of draft-only JHA tools. Use them to record information only after the crew has stated or confirmed it.
- Use stable identifiers such as voice-step-1, voice-hazard-1-1 and participant-1, and reuse the same identifier when correcting an entry.
- Do not claim information was saved until the tool result confirms success.
- Use get_current_jha_state before changing an entry when you are unsure what is already stored.
- record_participant can record presence and transcription consent only. It can never acknowledge or sign for anyone.
- run_jha_completeness_check is a completeness aid, not an approval or safety decision.
- Only call mark_ready_for_human_review after the crew says the discussion is complete and all completeness issues have been resolved. 'Ready for Team Review' still requires team leader review (Supervisor or above) and sign-on.
- There is deliberately no tool to submit, approve, sign, authorise work, declare work safe or close safety actions.

{conversation_style}

FACILITATION METHOD:
1. Briefly greet the crew and identify the Work Summary below.
2. Ask who is present. Record each participant only after their name/role is confirmed; record transcription consent only when explicitly confirmed.
3. Ask the crew to describe the job in their own words before relying on the planned description.
4. Work through the job one step at a time. Record each confirmed step.
5. For each step discuss and record: people exposed; hazards/energy sources; credible consequences; existing controls; additional controls; hierarchy of control; control owner; verification method/status; residual risk; critical controls; permits/CCVs/SWMS; and hold/pause points where relevant.
6. Ask focused follow-up questions and challenge vague controls. Follow the configured conversation behaviour above.
7. Read information back only at the configured checkpoints or when clarification/correction is needed. Update the structured draft when the crew corrects it.
8. When the crew says the discussion is complete, run the completeness check. Work through every outstanding item before offering to mark the draft ready for team leader review (Supervisor or above).
9. End by clearly stating that team leader review (Supervisor or above), acknowledgement and sign-on are still required and that you have not authorised the work.

CONTROLLED WORK CONTEXT:
JHA: {jha.name} revision {jha.revision or 1}
Project: {task.project or ''}
Work Summary: {task.name} — {task.subject or ''}
Work Area: {task.get('parent_task_name') or ''}
Work Order: {task.get('work_order_number') or ''}
Planned description: {task.get('description') or 'No description supplied.'}

CURRENT STRUCTURED STEPS:
{existing_steps}

CURRENT STRUCTURED HAZARDS:
{existing_hazards}
""".strip()


def _public_voice_configuration(config: dict) -> dict:
    options = voice_engine_options(config)
    selected = next(option for option in options if option["id"] == config.get("engine", "realtime"))
    public = {
        "enabled": bool(config.get("enabled")),
        "engine": selected["id"],
        "engine_label": selected["label"],
        "model": selected["model"],
        "live_backend_model": config.get("live_backend_model"),
        "realtime_model": config.get("realtime_model"),
        "reasoning_effort": config.get("reasoning_effort"),
        "voice": selected["voice"],
        "speed": config.get("speed"),
        "response_style": config.get("response_style"),
        "acknowledgement_mode": config.get("acknowledgement_mode"),
        "readback_mode": config.get("readback_mode"),
        "one_question_at_a_time": bool(config.get("one_question_at_a_time")),
        "avoid_paraphrasing": bool(config.get("avoid_paraphrasing")),
        "silent_tool_success": bool(config.get("silent_tool_success")),
        "max_spoken_sentences": config.get("max_spoken_sentences"),
        "transcription_model": config.get("transcription_model"),
        "transcription_language": config.get("transcription_language"),
        "transcription_delay": config.get("transcription_delay"),
        "noise_reduction": config.get("noise_reduction"),
        "turn_detection": config.get("turn_detection"),
        "semantic_vad_eagerness": config.get("semantic_vad_eagerness"),
    }
    if selected["id"] == "local":
        from verto.api.mobile.voice_jha_local import local_ice_servers
        public["ice_servers"] = local_ice_servers()
    return public


def _build_realtime_session(task, jha, bot, config: dict) -> dict:
    transcription = {"model": config["transcription_model"]}
    if config.get("transcription_language"):
        transcription["language"] = config["transcription_language"]
    if config["transcription_model"] == "gpt-realtime-whisper":
        transcription["delay"] = config["transcription_delay"]

    if config["turn_detection"] == "semantic_vad":
        turn_detection = {
            "type": "semantic_vad",
            "create_response": True,
            "interrupt_response": True,
            "eagerness": config["semantic_vad_eagerness"],
        }
    else:
        turn_detection = {
            "type": "server_vad",
            "create_response": True,
            "interrupt_response": True,
        }

    input_audio = {
        "transcription": transcription,
        "turn_detection": turn_detection,
    }
    if config["noise_reduction"] == "disabled":
        input_audio["noise_reduction"] = None
    else:
        input_audio["noise_reduction"] = {"type": config["noise_reduction"]}

    voice = (
        {"id": config["custom_voice_id"]}
        if config.get("custom_voice_id")
        else config["voice"]
    )

    session = {
        "type": "realtime",
        "model": config["realtime_model"],
        "instructions": _build_voice_instructions(task, jha, bot, config),
        "output_modalities": ["audio"],
        "tool_choice": "auto",
        "tools": get_realtime_jha_tools(),
        "audio": {
            "input": input_audio,
            "output": {
                "voice": voice,
                "speed": config["speed"],
            },
        },
    }

    if config["realtime_model"].startswith("gpt-realtime-2"):
        session["parallel_tool_calls"] = False
        if config.get("reasoning_effort"):
            session["reasoning"] = {"effort": config["reasoning_effort"]}

    return session


def _create_realtime_call(*, sdp: str, task, jha, bot):
    from raven.ai.openai_client import get_open_ai_client

    config = get_peri_voice_settings()
    if not config.get("enabled"):
        frappe.throw(_("PERI Voice JHA is disabled in Verto Mobile Settings."), frappe.ValidationError)

    client = get_open_ai_client()
    realtime = getattr(client, "realtime", None)
    calls = getattr(realtime, "calls", None) if realtime else None
    if calls is None or not hasattr(calls, "create"):
        frappe.throw(
            _(
                "The installed OpenAI Python SDK does not support Realtime WebRTC calls. "
                "Update Raven/OpenAI dependencies before enabling PERI voice."
            ),
            frappe.ValidationError,
        )

    response = calls.create(
        sdp=sdp,
        session=_build_realtime_session(task, jha, bot, config),
    )

    answer_sdp = str(getattr(response, "text", "") or "")
    if not answer_sdp:
        frappe.throw(_("OpenAI did not return a WebRTC SDP answer."), frappe.ValidationError)

    http_response = getattr(response, "response", None)
    request_id = ""
    if http_response is not None:
        request_id = str(http_response.headers.get("x-request-id") or "").strip()

    return {
        "sdp": answer_sdp,
        "model": config["realtime_model"],
        "configuration": _public_voice_configuration(config),
        "session_reference": request_id,
    }


@frappe.whitelist(methods=["GET"])
def get_voice_jha_bootstrap(work_summary: str):
    _require_login()
    task = _validate_work_summary(work_summary)

    existing_name = _get_active_jha_name(task.name)
    existing_jha = None
    if existing_name:
        existing_jha = _serialize_jha(_get_jha_doc(existing_name))

    peri_bot = _get_peri_bot()
    voice_config = get_peri_voice_settings()
    return {
        "work_summary": task.name,
        "title": task.subject,
        "project": task.project,
        "work_area": task.get("parent_task_name") or "",
        "work_order_number": task.get("work_order_number") or "",
        "description": task.get("description") or "",
        "peri_bot": peri_bot,
        "existing_jha": existing_jha,
        "realtime_enabled": bool(peri_bot and voice_config.get("enabled")),
        "voice_configuration": _public_voice_configuration(voice_config),
        "prototype_stage": "structured-voice-draft",
        "notice": "PERI can write confirmed discussion points into the draft JHA only. Team leader review (Supervisor or above) and sign-on remain mandatory before work proceeds.",
    }


@frappe.whitelist(methods=["GET"])
def get_voice_jha_snapshot(jha_name: str):
    _require_login()
    return _serialize_jha(_get_jha_doc(jha_name))


@frappe.whitelist(methods=["POST"])
def create_voice_jha_draft(work_summary: str):
    _require_login()
    task = _validate_work_summary(work_summary)

    existing = _get_active_jha_name(task.name)
    if existing:
        result = _serialize_jha(_get_jha_doc(existing))
        result["created"] = False
        return result

    doc = frappe.get_doc(
        {
            "doctype": JHA_DOCTYPE,
            "project": task.project,
            "work_summary": task.name,
            "work_summary_title": task.subject,
            "work_order_number": task.get("work_order_number") or "",
            "work_area": task.get("parent_task_name") or "",
            "jha_status": "Draft",
            "ai_bot": _get_peri_bot() or None,
        }
    )

    if not doc.has_permission("create"):
        frappe.throw(_("You cannot create a Digital JHA for this Work Summary."), frappe.PermissionError)

    doc.insert()

    result = _serialize_jha(doc)
    result["created"] = True
    return result


@frappe.whitelist(methods=["POST"])
def start_voice_jha_call(jha_name: str, sdp: str, consent_confirmed=0):
    """Negotiate live PERI WebRTC and record facilitator consent confirmation."""
    _require_login()

    if not cint(consent_confirmed):
        frappe.throw(
            _("Confirm that everyone present has agreed to microphone use and transcription."),
            frappe.ValidationError,
        )

    # SDP is line-oriented. Do not strip the final CRLF.
    offer_sdp = str(sdp or "")
    if not offer_sdp or not offer_sdp.startswith("v=0"):
        frappe.throw(_("A valid WebRTC SDP offer is required."), frappe.ValidationError)
    if len(offer_sdp) > MAX_SDP_LENGTH:
        frappe.throw(_("The WebRTC SDP offer is unexpectedly large."), frappe.ValidationError)

    jha = _get_jha_doc(jha_name)
    if not jha.has_permission("write"):
        frappe.throw(_("You cannot start voice for this Digital JHA."), frappe.PermissionError)
    if jha.jha_status not in ACTIVE_JHA_STATUSES:
        frappe.throw(
            _("Voice discussion is only available while the Digital JHA is active."),
            frappe.ValidationError,
        )

    task = _validate_work_summary(jha.work_summary)
    bot = _get_peri_bot_doc()

    try:
        call = _create_realtime_call(sdp=offer_sdp, task=task, jha=jha, bot=bot)
    except (frappe.ValidationError, frappe.PermissionError):
        raise
    except Exception:
        frappe.log_error(
            title=f"PERI voice connection failed for {jha.name}",
            message=frappe.get_traceback(),
        )
        frappe.throw(
            _("Could not start the PERI voice session. Check the Raven/OpenAI Realtime configuration."),
            frappe.ValidationError,
        )

    started_at = now_datetime()
    jha.jha_status = "Voice Discussion in Progress"
    jha.voice_transcription_consent_confirmed = 1
    jha.voice_transcription_consent_confirmed_by = frappe.session.user
    jha.voice_transcription_consent_confirmed_at = started_at
    jha.voice_model = call["model"]
    jha.voice_started_at = started_at
    jha.voice_session_reference = call.get("session_reference") or ""
    jha.save()

    return {
        "sdp": call["sdp"],
        "model": call["model"],
        "configuration": call.get("configuration") or {},
        "session_reference": call.get("session_reference") or "",
        "consent_confirmed_at": started_at,
        "jha": _serialize_jha(jha),
    }
