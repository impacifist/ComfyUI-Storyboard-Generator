"""ComfyUI adapter for optional initial situation and multimodal draft references.

Keeps `_vendor/` untouched:
- Relaxes `brief.situation` from required to optional (empty string allowed) while
  preserving exact schema compatibility for stored projects and conversions.
- Stores pre-generation draft reference images in SQLite so `/generate` and
  `/library/save` stay compact and Convert-tab references inherit them automatically.
- Injects native multimodal image payloads into OpenAI (Chat Completions & Responses),
  LM Studio, Claude, and Ollama requests during storyboard generation.
- Uses a hybrid strategy:
  * <= 12 shots (single call): attaches images directly to the generation call.
  * > 12 shots (batch generation): runs one lightweight multimodal visual-summary
    call and injects that factual summary into the outline and every batch call so
    images are not resent on every batch.
"""

import base64
import binascii
import copy
import hashlib
import io
import json
import re
import uuid
from contextvars import ContextVar

from ._vendor.storyboard import batch_generation, engine, library, providers, references, schema
from ._vendor.storyboard.schema import ValidationError, array, obj, validate

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is bundled with ComfyUI
    Image = None

MAX_REFERENCES = 9
MAX_IMAGE_BYTES = references.MAX_IMAGE
MAX_LLM_DIMENSION = 1024
DATA_URL_RE = re.compile(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)")

VISUAL_SUMMARY_SCHEMA = obj(
    references=array(obj(
        label=schema.TEXT,
        target=schema.TEXT,
        observed_details=schema.TEXT,
        avoid_inventing=schema.TEXT,
    ))
)

GENERATION_CONTEXT = ContextVar("comfy_storyboard_multimodal_context", default=None)
ACTIVE_IMAGES = ContextVar("comfy_storyboard_active_images", default=None)

_ORIGINAL_VALIDATE_BRIEF = schema.validate_brief
_ORIGINAL_DEMO_STORY = engine.demo_story
_ORIGINAL_GENERATE_JSON = None
_ORIGINAL_REQUEST_JSON = None

MULTIMODAL_DIRECTOR_RULE = (
    "\n\n[레퍼런스 이미지 반영 규칙]\n"
    "- 첨부된 레퍼런스 이미지(<Picture N>)의 실제 외형, 헤어스타일, 의상, 색상, 액세서리, "
    "배경 공간 구조와 소품 배치를 직접 관찰하고 각 컷의 visual·actions·상태 설명에 정확히 반영하세요.\n"
    "- 사용자가 각 이미지에 지정한 대상(캐릭터 ID/이름, 배경 이름, 소품, 기타)을 엄격히 지키세요.\n"
    "- 이미지에 실제로 보이지 않는 의상 디테일(예: 없는 단추, 장신구, 무늬)이나 임의의 소품을 "
    "지어내지 마세요. 확인되지 않은 시각 요소는 과도하게 추측하지 말고 보이는 사실 위주로 쓰세요."
)

VISUAL_SUMMARY_SYSTEM = (
    "당신은 애니메이션 콘티 제작을 위한 시각 레퍼런스 분석가입니다.\n"
    "첨부된 각 레퍼런스 이미지(<Picture N>)에서 실제로 눈에 보이는 시각적 사실만 객관적이고 간결하게 "
    "한국어로 정리하세요.\n"
    "- 캐릭터 이미지: 헤어스타일·색상, 얼굴 인상, 상의·하의·외투·신발 등 의상 구조와 색상, "
    "실제 존재하는 소품/액세서리만 기록하세요.\n"
    "- 배경 이미지: 공간 유형, 가구·창문·조명·색감·구조 등 실제 보이는 레이아웃만 기록하세요.\n"
    "- avoid_inventing에는 이미지에 없어서 콘티 작성 시 임의로 지어내면 안 되는 요소(예: 단추·모자·장신구 등 "
    "흔히 잘못 추가되는 디테일이나 화면에 없는 요소)를 짧게 명시하세요.\n"
    "- 이미지에 보이지 않는 설정은 절대 추측하지 마세요."
)


def _draft_tables(db):
    references.tables(db)
    db.execute(
        "CREATE TABLE IF NOT EXISTS draft_reference_assets "
        "(id TEXT PRIMARY KEY, name TEXT, mime TEXT, sha256 TEXT, data BLOB)"
    )


def _decode_image_data(value):
    if not isinstance(value, str):
        raise ValidationError("PNG, JPEG, WebP 이미지를 선택해주세요.")
    match = DATA_URL_RE.fullmatch(value)
    if not match:
        raise ValidationError("PNG, JPEG, WebP 이미지를 선택해주세요.")
    try:
        data = base64.b64decode(match.group(2), validate=True)
    except (ValueError, binascii.Error):
        raise ValidationError("이미지 데이터가 올바르지 않습니다.") from None
    mime = match.group(1)
    valid = (
        (mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
        or (mime == "image/jpeg" and data.startswith(b"\xff\xd8\xff"))
        or (mime == "image/webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP")
    )
    if not valid or not 12 <= len(data) <= MAX_IMAGE_BYTES:
        raise ValidationError("이미지 형식과 5MB 이하 크기를 확인해주세요.")
    return mime, data


def upload_draft(payload):
    """Store an uploaded pre-generation reference image and return its lightweight handle."""
    mime, data = _decode_image_data(payload.get("data"))
    name = payload.get("name", "image")
    if not isinstance(name, str) or not 1 <= len(name) <= 200:
        raise ValidationError("이미지 파일 이름이 올바르지 않습니다.")
    key = uuid.uuid4().hex
    digest = hashlib.sha256(data).hexdigest()
    with library.database() as db:
        _draft_tables(db)
        db.execute(
            "INSERT INTO draft_reference_assets VALUES (?, ?, ?, ?, ?)",
            (key, name, mime, digest, data),
        )
    return {"id": key, "name": name, "mime": mime, "sha256": digest}


def load_asset_bytes(asset_id):
    """Return a row-like dict {id, name, mime, sha256, data} from draft or saved references."""
    key = library.identifier(asset_id)
    with library.database() as db:
        _draft_tables(db)
        row = db.execute(
            "SELECT id, name, mime, sha256, data FROM draft_reference_assets WHERE id=?",
            (key,),
        ).fetchone()
        if row is None:
            row = db.execute(
                "SELECT id, name, mime, sha256, data FROM reference_assets WHERE id=?",
                (key,),
            ).fetchone()
    if row is None:
        raise ValidationError("참조 이미지를 찾을 수 없습니다.")
    return {k: row[k] for k in ("id", "name", "mime", "sha256", "data")}


def validate_draft_references(items, brief):
    """Validate pre-generation reference selections against the current brief."""
    if items is None:
        return []
    if not isinstance(items, list) or len(items) > MAX_REFERENCES:
        raise ValidationError(f"레퍼런스 이미지는 최대 {MAX_REFERENCES}장까지 첨부할 수 있습니다.")
    if not items:
        return []
    if not isinstance(brief, dict):
        raise ValidationError("콘티 설정(brief)이 올바르지 않습니다.")
    characters = {
        c["id"]: c.get("name", c["id"])
        for c in (brief.get("characters") or [])
        if isinstance(c, dict) and isinstance(c.get("id"), str)
    }
    validated = []
    seen = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValidationError("참조 이미지 설정이 올바르지 않습니다.")
        asset = load_asset_bytes(item.get("id"))
        if asset["id"] in seen:
            raise ValidationError("같은 참조 이미지를 중복으로 추가할 수 없습니다.")
        seen.add(asset["id"])

        item_kind = item.get("kind", "character")
        if item_kind not in references.KINDS:
            raise ValidationError("참조 이미지 종류가 올바르지 않습니다.")

        character_id = item.get("character_id", "") if item_kind == "character" else ""
        if item_kind == "character":
            if not isinstance(character_id, str) or character_id not in characters:
                raise ValidationError("참조 이미지에 지정한 캐릭터를 찾을 수 없습니다.")
            role = item.get("role") or "appearance"
            if role not in references.ROLES:
                raise ValidationError("캐릭터 참조 이미지의 역할이 올바르지 않습니다.")
        elif item_kind == "background":
            role = references.BACKGROUND_ROLE
        else:
            role = item_kind

        target_name = item.get("target_name", "")
        if not isinstance(target_name, str) or len(target_name) > 100:
            raise ValidationError("참조 대상 이름은 100자 이하로 입력해주세요.")
        target_name = target_name.strip()
        if item_kind in ("prop", "other") and not target_name:
            raise ValidationError("소품 또는 그 외 참조 대상의 이름을 입력해주세요.")

        note = item.get("note", "")
        if not isinstance(note, str) or len(note) > 1000:
            raise ValidationError("참조 메모는 1,000자 이하로 입력해주세요.")
        note = note.strip()
        if item_kind == "other" and not note:
            raise ValidationError("그 외 레퍼런스는 참고할 내용을 입력해주세요.")

        label = f"<Picture {index + 1}>"
        if item_kind == "character":
            target_label = f"캐릭터 {characters[character_id]} ({character_id})"
        elif item_kind == "background":
            target_label = f"배경: {target_name}" if target_name else f"배경 {index + 1}"
        elif item_kind == "prop":
            target_label = f"소품: {target_name}"
        else:
            target_label = f"기타 참조: {target_name}"

        validated.append({
            "id": asset["id"],
            "name": asset["name"],
            "mime": asset["mime"],
            "sha256": asset["sha256"],
            "data": asset["data"],
            "kind": item_kind,
            "character_id": character_id,
            "character_name": characters.get(character_id, ""),
            "target_name": target_name,
            "role": role,
            "note": note,
            "label": label,
            "target_label": target_label,
            "order": index + 1,
        })
    return validated


def attach_to_board(board_id, items, brief):
    """Promote draft references into Convert-tab saved references for `board_id`."""
    validated = validate_draft_references(items, brief)
    if not validated:
        return []
    selection = []
    # Reuse a consistent target_id per (kind, target_name) for backgrounds/props/other.
    target_ids = {}
    with library.database() as db:
        _draft_tables(db)
        for item in validated:
            kind = item["kind"]
            if kind == "character":
                target_id = "character:" + item["character_id"]
            else:
                group_key = (kind, item["target_name"] or item["label"])
                target_id = target_ids.setdefault(group_key, uuid.uuid4().hex)
            new_key = uuid.uuid4().hex
            db.execute(
                "INSERT INTO reference_assets VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_key, board_id, item["character_id"], item["name"],
                 item["mime"], item["sha256"], item["data"]),
            )
            db.execute(
                "INSERT INTO reference_targets VALUES (?, ?, ?, ?, ?)",
                (new_key, kind, target_id, item["target_name"], ""),
            )
            selection.append({
                "id": new_key,
                "character_id": item["character_id"],
                "kind": kind,
                "target_id": target_id,
                "target_name": item["target_name"],
                "owner_id": "",
                "role": item["role"],
                "note": item["note"],
                "shot_ids": [],
                "scope_mode": "all",
            })
    return references.save(board_id, selection)


def _prepare_llm_image(item):
    """Downscale oversized images for LLM transport without mutating stored bytes."""
    mime = item["mime"]
    raw = item["data"]
    if Image is not None:
        try:
            with Image.open(io.BytesIO(raw)) as img:
                width, height = img.size
                if max(width, height) > MAX_LLM_DIMENSION:
                    scale = MAX_LLM_DIMENSION / float(max(width, height))
                    resized = img.resize(
                        (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                        Image.Resampling.LANCZOS,
                    )
                    buf = io.BytesIO()
                    has_alpha = resized.mode in ("RGBA", "LA") or (
                        resized.mode == "P" and "transparency" in resized.info
                    )
                    if has_alpha:
                        resized.save(buf, format="PNG", optimize=True)
                        mime = "image/png"
                    else:
                        resized.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
                        mime = "image/jpeg"
                    raw = buf.getvalue()
        except Exception:
            pass
    parts = [item["target_label"], f"역할: {item['role']}"]
    if item["note"]:
        parts.append(f"메모: {item['note']}")
    return {
        "label": item["label"],
        "description": " · ".join(parts),
        "mime": mime,
        "b64": base64.b64encode(raw).decode("ascii"),
    }


def _metadata_for_prompt(items):
    return [
        {
            "label": item["label"],
            "kind": item["kind"],
            "character_id": item["character_id"],
            "character_name": item["character_name"],
            "target_name": item["target_name"],
            "role": item["role"],
            "note": item["note"],
            "guidance": references.ROLE_GUIDANCE.get(item["role"], ""),
        }
        for item in items
    ]


def _prompt_mapping_lines(items):
    lines = ["\n[첨부된 레퍼런스 이미지 목록]"]
    for item in items:
        desc = f"- {item['label']}: {item['target_label']} (역할: {item['role']})"
        if item["note"]:
            desc += f" · 참고 메모: {item['note']}"
        lines.append(desc)
    return "\n".join(lines)


def begin(items, brief):
    validated = validate_draft_references(items, brief)
    if not validated:
        return GENERATION_CONTEXT.set(None)
    prepared = [_prepare_llm_image(item) for item in validated]
    return GENERATION_CONTEXT.set({
        "items": validated,
        "prepared": prepared,
        "visual_summary": None,
    })


def end(token):
    GENERATION_CONTEXT.reset(token)


def _apply_multimodal_payload(url, payload, images):
    """Attach native multimodal image blocks to a provider payload dict."""
    if not images:
        return payload
    updated = copy.deepcopy(payload)
    if url.endswith("/api/chat"):
        # Ollama /api/chat expects raw base64 strings in message["images"].
        for message in updated.get("messages", []):
            if message.get("role") == "user":
                message["images"] = [img["b64"] for img in images]
                break
        return updated

    if url.endswith("/chat/completions"):
        # OpenAI Chat Completions & LM Studio
        for message in updated.get("messages", []):
            if message.get("role") == "user" and isinstance(message.get("content"), str):
                blocks = [{"type": "text", "text": message["content"]}]
                for img in images:
                    blocks.append({"type": "text", "text": f"{img['label']} ({img['description']})"})
                    blocks.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{img['mime']};base64,{img['b64']}"},
                    })
                message["content"] = blocks
                break
        return updated

    if url.endswith("/responses"):
        # OpenAI Responses API
        user_text = updated.get("input")
        if isinstance(user_text, str):
            blocks = [{"type": "input_text", "text": user_text}]
            for img in images:
                blocks.append({"type": "input_text", "text": f"{img['label']} ({img['description']})"})
                blocks.append({
                    "type": "input_image",
                    "image_url": f"data:{img['mime']};base64,{img['b64']}",
                })
            updated["input"] = [{"role": "user", "content": blocks}]
        return updated

    if url.endswith("/v1/messages"):
        # Anthropic Claude Messages API
        for message in updated.get("messages", []):
            if message.get("role") == "user" and isinstance(message.get("content"), str):
                blocks = []
                for img in images:
                    blocks.append({"type": "text", "text": f"{img['label']} ({img['description']})"})
                    blocks.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": img["mime"],
                            "data": img["b64"],
                        },
                    })
                blocks.append({"type": "text", "text": message["content"]})
                message["content"] = blocks
                break
        return updated

    return updated


def _wrapped_request_json(url, payload, headers, timeout=180):
    images = ACTIVE_IMAGES.get()
    if not images:
        return _ORIGINAL_REQUEST_JSON(url, payload, headers, timeout=timeout)
    multimodal_payload = _apply_multimodal_payload(url, payload, images)
    try:
        return _ORIGINAL_REQUEST_JSON(url, multimodal_payload, headers, timeout=timeout)
    except providers.ProviderError as error:
        message = str(error)
        if "HTTP 400" in message or "HTTP 422" in message:
            raise providers.ProviderError(
                f"{message} 선택한 모델이 이미지 입력(멀티모달)을 지원하지 않을 수 있습니다. "
                "비전 지원 모델을 선택하거나 참조 이미지를 제거한 뒤 다시 시도해주세요."
            ) from None
        raise


def _extract_visual_summary(provider, model, context):
    """Run one compact multimodal call for 13+ shot batch generation and cache it."""
    if context["visual_summary"] is not None:
        return context["visual_summary"]
    user_payload = json.dumps(
        {
            "task": "visual_reference_summary",
            "reference_images": _metadata_for_prompt(context["items"]),
        },
        ensure_ascii=False,
    )
    token = ACTIVE_IMAGES.set(context["prepared"])
    try:
        summary = _ORIGINAL_GENERATE_JSON(
            provider,
            model,
            VISUAL_SUMMARY_SYSTEM + _prompt_mapping_lines(context["items"]),
            user_payload,
            VISUAL_SUMMARY_SCHEMA,
        )
    finally:
        ACTIVE_IMAGES.reset(token)
    context["visual_summary"] = summary["references"]
    return context["visual_summary"]


def _parse_json_dict(text):
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _wrapped_generate_json(provider, model, system, user, schema_def):
    context = GENERATION_CONTEXT.get()
    if not context:
        return _ORIGINAL_GENERATE_JSON(provider, model, system, user, schema_def)

    request = _parse_json_dict(user)
    if request is None or "brief" not in request:
        return _ORIGINAL_GENERATE_JSON(provider, model, system, user, schema_def)

    task = request.get("task")
    is_outline = schema_def is batch_generation.PLAN and task == "storyboard_outline"
    is_story = schema_def is schema.STORY
    if not is_outline and not is_story:
        # Auxiliary calls (e.g. Japanese dialogue proofread) stay strictly text-only.
        return _ORIGINAL_GENERATE_JSON(provider, model, system, user, schema_def)

    meta = _metadata_for_prompt(context["items"])
    augmented_system = system + MULTIMODAL_DIRECTOR_RULE + _prompt_mapping_lines(context["items"])

    if is_outline or task == "storyboard_batch":
        # Hybrid mode for 13+ shot batch generation: analyze images once, reuse text summary.
        visual_summary = _extract_visual_summary(provider, model, context)
        augmented_user = json.dumps(
            {
                **request,
                "reference_images": meta,
                "visual_reference_summary": visual_summary,
            },
            ensure_ascii=False,
        )
        return _ORIGINAL_GENERATE_JSON(provider, model, augmented_system, augmented_user, schema_def)

    # Single-call generation (<= 12 shots): send images directly in this call.
    augmented_user = json.dumps({**request, "reference_images": meta}, ensure_ascii=False)
    token = ACTIVE_IMAGES.set(context["prepared"])
    try:
        return _ORIGINAL_GENERATE_JSON(provider, model, augmented_system, augmented_user, schema_def)
    finally:
        ACTIVE_IMAGES.reset(token)


def validate_brief_relaxed(brief):
    """Allow empty brief.situation while keeping all other brief validations strict."""
    validate(brief, schema.BRIEF, "brief")
    if not 1 <= len(brief["characters"]) <= 5:
        raise ValidationError("캐릭터는 1~5명까지 설정할 수 있습니다.")
    ids = [c["id"] for c in brief["characters"]]
    if len(set(ids)) != len(ids) or any(not i.strip() for i in ids):
        raise ValidationError("캐릭터 ID는 비어 있지 않고 서로 달라야 합니다.")
    for c in brief["characters"]:
        if not c["name"].strip() or not c["personality"].strip():
            raise ValidationError("캐릭터 이름과 성격을 입력해주세요.")
    labels = {
        "title": "프로젝트 이름",
        "location": "장소",
        "intent": "원하는 상호작용",
        "ending": "원하는 결말",
    }
    for name, label in labels.items():
        if not brief[name].strip():
            raise ValidationError(f"{label} 항목을 입력해주세요.")
    if not 10 <= brief["duration"] <= 180 or not 3 <= brief["shot_count"] <= 60:
        raise ValidationError("목표 길이는 10~180초, 컷 수는 3~60개여야 합니다.")


def _wrapped_demo_story(brief, revision=""):
    story = _ORIGINAL_DEMO_STORY(brief, revision)
    story["beats"] = [beat for beat in story["beats"] if isinstance(beat, str) and beat.strip()]
    if not story["beats"]:
        story["beats"] = [brief["intent"] or brief["title"]]
    return story


def install():
    global _ORIGINAL_GENERATE_JSON, _ORIGINAL_REQUEST_JSON
    if getattr(providers, "_comfy_multimodal_references_installed", False):
        return
    schema.validate_brief = validate_brief_relaxed
    engine.validate_brief = validate_brief_relaxed
    engine.demo_story = _wrapped_demo_story

    _ORIGINAL_REQUEST_JSON = providers.request_json
    providers.request_json = _wrapped_request_json

    _ORIGINAL_GENERATE_JSON = providers.generate_json
    providers.generate_json = _wrapped_generate_json
    providers._comfy_multimodal_references_installed = True
