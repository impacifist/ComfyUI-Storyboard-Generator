import copy
import json
import tempfile
import unittest
from unittest.mock import patch

from support import document, service
from storyboard_addon import multimodal_references

SAMPLE_PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII="
)


class MultimodalReferencesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.old_roots = (service.library.ROOT, service.providers.ROOT)
        self.addCleanup(lambda: service.configure(self.old_roots[0]))
        service.configure(self.temporary.name)
        self.doc = document()
        self.brief = copy.deepcopy(self.doc["brief"])

    def _upload(self, name="ref.png"):
        return service.dispatch("/draft-references/upload", {"name": name, "data": SAMPLE_PNG})["asset"]

    def test_empty_situation_is_accepted_across_validate_generate_and_save(self):
        brief = copy.deepcopy(self.brief)
        brief["situation"] = ""
        self.assertEqual(service.dispatch("/validate", {"brief": brief}), {"valid": True})
        generated = service.dispatch("/generate", {"brief": brief, "provider": "demo"})
        story = generated["document"]["story"]
        self.assertTrue(all(beat.strip() for beat in story["beats"]))
        saved = service.dispatch("/library/save", {"document": generated["document"]})
        loaded = service.dispatch("/library/load", {"id": saved["saved"]["id"]})
        self.assertEqual(loaded["document"]["brief"]["situation"], "")

    def test_legacy_non_empty_situation_still_validates(self):
        self.assertTrue(self.brief["situation"].strip())
        self.assertEqual(service.dispatch("/validate", {"brief": self.brief}), {"valid": True})

    def test_draft_upload_validation_and_auto_inheritance_on_save(self):
        with self.assertRaises(service.ValidationError):
            service.dispatch("/draft-references/upload", {"name": "bad.txt", "data": "data:text/plain;base64,QQ=="})

        char_asset = self._upload("haru.png")
        bg_asset = self._upload("classroom.png")
        prop_asset = self._upload("umbrella.png")
        char_id = self.brief["characters"][0]["id"]
        refs = [
            {"id": char_asset["id"], "kind": "character", "character_id": char_id, "role": "outfit", "note": "네이비 카디건"},
            {"id": bg_asset["id"], "kind": "background", "target_name": "방과 후 교실", "note": "창가 자리"},
            {"id": prop_asset["id"], "kind": "prop", "target_name": "투명 우산", "note": ""},
        ]
        self.assertEqual(service.dispatch("/validate", {"brief": self.brief, "references": refs}), {"valid": True})

        # Invalid character ID or missing prop name must fail validation.
        with self.assertRaises(service.ValidationError):
            service.dispatch("/validate", {"brief": self.brief, "references": [
                {"id": char_asset["id"], "kind": "character", "character_id": "missing_char", "role": "appearance"},
            ]})
        with self.assertRaises(service.ValidationError):
            service.dispatch("/validate", {"brief": self.brief, "references": [
                {"id": prop_asset["id"], "kind": "prop", "target_name": ""},
            ]})

        saved = service.dispatch("/library/save", {"document": self.doc, "references": refs})
        board_id = saved["saved"]["id"]
        loaded = service.dispatch("/library/load", {"id": board_id})
        self.assertEqual(len(loaded["references"]), 3)
        self.assertEqual([r["kind"] for r in loaded["references"]], ["character", "background", "prop"])
        self.assertEqual(loaded["references"][0]["character_id"], char_id)
        self.assertEqual(loaded["references"][0]["role"], "outfit")
        self.assertEqual(loaded["references"][1]["target_name"], "방과 후 교실")
        self.assertEqual(loaded["references"][2]["target_name"], "투명 우산")
        # Stored bytes remain accessible via Convert-tab reference image endpoint helper.
        for item in loaded["references"]:
            row = service.references.asset(item["id"])
            self.assertTrue(row["data"].startswith(b"\x89PNG\r\n\x1a\n"))

    def test_multimodal_payload_formats_for_all_four_providers(self):
        images = [{"label": "<Picture 1>", "description": "캐릭터 하루 (character_1) · 역할: appearance",
                   "mime": "image/png", "b64": "AAAA"}]

        ollama = multimodal_references._apply_multimodal_payload(
            "http://127.0.0.1:11434/api/chat",
            {"model": "gemma3", "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]},
            images,
        )
        self.assertEqual(ollama["messages"][1]["images"], ["AAAA"])

        chat = multimodal_references._apply_multimodal_payload(
            "https://api.openai.com/v1/chat/completions",
            {"model": "gpt-4o", "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]},
            images,
        )
        self.assertIsInstance(chat["messages"][1]["content"], list)
        self.assertEqual(chat["messages"][1]["content"][2]["type"], "image_url")
        self.assertTrue(chat["messages"][1]["content"][2]["image_url"]["url"].startswith("data:image/png;base64,"))

        responses = multimodal_references._apply_multimodal_payload(
            "https://api.openai.com/v1/responses",
            {"model": "gpt-4o", "instructions": "sys", "input": "usr"},
            images,
        )
        self.assertIsInstance(responses["input"], list)
        self.assertEqual(responses["input"][0]["content"][2]["type"], "input_image")

        claude = multimodal_references._apply_multimodal_payload(
            "https://api.anthropic.com/v1/messages",
            {"model": "claude-sonnet", "system": "sys", "messages": [{"role": "user", "content": "usr"}]},
            images,
        )
        self.assertEqual(claude["messages"][0]["content"][1]["type"], "image")
        self.assertEqual(claude["messages"][0]["content"][1]["source"]["data"], "AAAA")

    def test_single_call_generation_sends_images_directly(self):
        char_asset = self._upload("haru.png")
        bg_asset = self._upload("room.png")
        refs = [
            {"id": char_asset["id"], "kind": "character", "character_id": self.brief["characters"][0]["id"], "role": "appearance"},
            {"id": bg_asset["id"], "kind": "background", "target_name": "방과 후 교실"},
        ]
        captured = []
        story = copy.deepcopy(self.doc["story"])

        def fake_orig(provider, model, system, user, schema_def):
            captured.append({
                "system": system,
                "user": json.loads(user),
                "images": multimodal_references.ACTIVE_IMAGES.get(),
            })
            return copy.deepcopy(story)

        with patch.object(multimodal_references, "_ORIGINAL_GENERATE_JSON", side_effect=fake_orig):
            result = service.dispatch("/generate", {
                "brief": self.brief, "provider": "openai", "model": "gpt-4o", "references": refs,
            })

        self.assertEqual(len(result["document"]["story"]["shots"]), self.brief["shot_count"])
        self.assertEqual(len(captured), 1)
        self.assertEqual(len(captured[0]["images"]), 2)
        self.assertIn("<Picture 1>", captured[0]["system"])
        self.assertIn("방과 후 교실", captured[0]["system"])
        self.assertIn("reference_images", captured[0]["user"])
        self.assertNotIn("visual_reference_summary", captured[0]["user"])

    def test_batch_generation_uses_hybrid_visual_summary_once(self):
        brief = copy.deepcopy(self.brief)
        brief["shot_count"] = 14
        brief["duration"] = 70
        char_asset = self._upload("haru.png")
        refs = [{"id": char_asset["id"], "kind": "character", "character_id": brief["characters"][0]["id"], "role": "appearance"}]

        template_shot = copy.deepcopy(self.doc["story"]["shots"][0])
        calls = []

        def fake_orig(provider, model, system, user, schema_def):
            payload = json.loads(user)
            calls.append({"task": payload.get("task"), "images": multimodal_references.ACTIVE_IMAGES.get(), "payload": payload})
            if payload.get("task") == "visual_reference_summary":
                return {"references": [{
                    "label": "<Picture 1>",
                    "target": "캐릭터 하루",
                    "observed_details": "검은 단발머리, 단추 없는 남색 니트 카디건.",
                    "avoid_inventing": "단추, 리본, 안경은 보이지 않음.",
                }]}
            if payload.get("task") == "storyboard_outline":
                return {
                    "summary": "14컷 요약",
                    "beats": ["도입", "전개", "결말"],
                    "assumptions": [],
                    "shots": [
                        {"id": f"S{i + 1:02d}", "scene_id": "SC01", "duration": 5, "purpose": f"P{i + 1}", "action": f"A{i + 1}"}
                        for i in range(14)
                    ],
                }
            if payload.get("task") == "storyboard_batch":
                shots = []
                for planned in payload["batch"]["planned_shots"]:
                    shot = copy.deepcopy(template_shot)
                    shot["id"] = planned["id"]
                    shot["scene_id"] = planned["scene_id"]
                    shot["duration"] = planned["duration"]
                    shots.append(shot)
                return {"summary": "배치", "beats": ["진행"], "assumptions": [], "shots": shots}
            raise AssertionError(f"Unexpected task: {payload.get('task')}")

        with patch.object(multimodal_references, "_ORIGINAL_GENERATE_JSON", side_effect=fake_orig):
            result = service.dispatch("/generate", {
                "brief": brief, "provider": "openai", "model": "gpt-4o", "references": refs,
            })

        self.assertEqual(len(result["document"]["story"]["shots"]), 14)
        tasks = [c["task"] for c in calls]
        self.assertEqual(tasks[0], "visual_reference_summary")
        self.assertEqual(tasks[1], "storyboard_outline")
        self.assertEqual(tasks[2:], ["storyboard_batch", "storyboard_batch", "storyboard_batch"])
        # Images sent ONLY on the single visual_reference_summary call.
        self.assertEqual(len(calls[0]["images"]), 1)
        for follow_up in calls[1:]:
            self.assertIsNone(follow_up["images"])
            self.assertEqual(follow_up["payload"]["visual_reference_summary"][0]["observed_details"],
                             "검은 단발머리, 단추 없는 남색 니트 카디건.")

    def test_vision_unsupported_http_400_adds_multimodal_guidance(self):
        token = multimodal_references.ACTIVE_IMAGES.set([{"label": "<Picture 1>", "description": "test", "mime": "image/png", "b64": "AAAA"}])
        try:
            with patch.object(multimodal_references, "_ORIGINAL_REQUEST_JSON",
                              side_effect=service.providers.ProviderError("AI 요청 실패 (HTTP 400).")):
                with self.assertRaises(service.providers.ProviderError) as ctx:
                    multimodal_references._wrapped_request_json("https://api.openai.com/v1/chat/completions", {"messages": []}, {})
            self.assertIn("멀티모달", str(ctx.exception))
        finally:
            multimodal_references.ACTIVE_IMAGES.reset(token)

    def test_japanese_dialogue_proofread_stays_text_only_during_multimodal_generation(self):
        char_asset = self._upload("haru.png")
        refs = [{"id": char_asset["id"], "kind": "character", "character_id": self.brief["characters"][0]["id"], "role": "appearance"}]
        story = copy.deepcopy(self.doc["story"])
        story["shots"][0]["dialogue"] = [
            {"speaker": self.brief["characters"][0]["id"], "text": "少し待って、話したいことがあるんだ。", "delivery": "静かに"}
        ]
        calls = []

        def fake_orig(provider, model, system, user, schema_def):
            payload = json.loads(user)
            calls.append({"task": payload.get("task"), "images": multimodal_references.ACTIVE_IMAGES.get(),
                          "has_refs": "reference_images" in payload})
            if payload.get("task") == "japanese_dialogue_proofread":
                return {"lines": [{"id": line["id"], "text": line["text"]} for line in payload["lines"]]}
            return copy.deepcopy(story)

        with patch.object(multimodal_references, "_ORIGINAL_GENERATE_JSON", side_effect=fake_orig):
            service.dispatch("/generate", {
                "brief": self.brief, "provider": "openai", "model": "gpt-4o", "references": refs,
            })

        self.assertEqual(len(calls), 2)
        self.assertEqual(len(calls[0]["images"]), 1)
        self.assertTrue(calls[0]["has_refs"])
        self.assertEqual(calls[1]["task"], "japanese_dialogue_proofread")
        self.assertIsNone(calls[1]["images"])
        self.assertFalse(calls[1]["has_refs"])

    def test_missing_brief_with_references_raises_validation_error_not_attribute_error(self):
        char_asset = self._upload("haru.png")
        with self.assertRaises(service.ValidationError):
            service.dispatch("/generate", {
                "brief": None, "provider": "openai", "model": "gpt-4o",
                "references": [{"id": char_asset["id"], "kind": "background"}],
            })
