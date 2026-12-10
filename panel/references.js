"use strict";

// ComfyUI overlay: pre-generation multimodal reference images with manual target
// assignment (character / background / prop / other) and automatic inheritance
// into the Convert tab when saved. Keeps the pinned Studio snapshot unchanged.
(() => {
  const briefForm = document.getElementById("brief-form");
  const production = briefForm?.querySelector(".production");
  if (!briefForm || !production) return;

  const MAX_REFS = 9;
  const MAX_BYTES = 5_000_000;
  const ALLOWED_MIMES = new Set(["image/png", "image/jpeg", "image/webp"]);

  const copy = {
    summary: ["레퍼런스 이미지", "Reference images", "参照画像"],
    help: [
      "캐릭터 외형·의상과 배경 이미지를 올리고 대상을 지정하면 AI가 이미지를 직접 보고 콘티에 반영합니다. 저장 시 변환 탭에도 자동으로 이어집니다.",
      "Attach character or background images and assign each target. Multimodal AI inspects them during storyboard creation, and saving carries them into Convert.",
      "キャラクターや背景の画像を添付して対象を指定すると、マルチモーダルAIが画像を見てコンテに反映します。保存時は変換タブにも引き継がれます。"
    ],
    add: ["+ 이미지 추가", "+ Add images", "+ 画像を追加"],
    clear: ["모두 비우기", "Clear all", "すべて削除"],
    count: ["{n}/9장", "{n}/9", "{n}/9枚"],
    empty: [
      "이미지를 추가하지 않으면 텍스트 설정만으로 콘티를 생성합니다.",
      "Without images, the storyboard is generated from text settings only.",
      "画像を追加しない場合はテキスト設定のみでコンテを生成します。"
    ],
    uploading: ["레퍼런스 이미지를 올리고 있습니다…", "Uploading reference images…", "参照画像をアップロードしています…"],
    kindLabel: ["유형", "Type", "種類"],
    targetLabel: ["지정 대상", "Target", "対象"],
    roleLabel: ["반영 범위", "Focus", "反映範囲"],
    noteLabel: ["메모", "Note", "メモ"],
    kinds: {
      character: ["캐릭터", "Character", "キャラクター"],
      background: ["배경", "Background", "背景"],
      prop: ["소품", "Prop", "小道具"],
      other: ["기타", "Other", "その他"],
    },
    roles: {
      appearance: ["전체 외형·의상", "Full appearance & outfit", "全体の外見・衣装"],
      face: ["얼굴·머리만", "Face & hair", "顔・髪型のみ"],
      outfit: ["의상·액세서리만", "Outfit & accessories", "衣装・アクセサリーのみ"],
      expression: ["표정만", "Expression", "表情のみ"],
      body: ["체형·비율만", "Body & silhouette", "体型・比率のみ"],
      detail: ["지정 부분만", "Specific details", "指定部分のみ"],
    },
    bgPlaceholder: ["예: 방과 후 교실, 학교 복도 (선택)", "e.g. Classroom, hallway (optional)", "例: 放課後の教室、廊下（任意）"],
    propPlaceholder: ["소품 이름 (필수, 예: 손목시계)", "Prop name (required, e.g. Watch)", "小道具名（必須・例: 腕時計）"],
    otherPlaceholder: ["참조 대상 이름 (필수, 예: 조명 톤)", "Reference name (required)", "参照対象名（必須）"],
    notePlaceholder: ["참고할 포인트 (선택)", "Optional visual note", "参考ポイント（任意）"],
    otherNotePlaceholder: ["참고할 내용을 적어주세요 (필수)", "Describe what to reference (required)", "参考にする内容を入力（必須）"],
    moveUp: ["위로", "Move up", "上へ"],
    moveDown: ["아래로", "Move down", "下へ"],
    remove: ["삭제", "Remove", "削除"],
    errLimit: ["레퍼런스 이미지는 최대 9장까지 추가할 수 있습니다.", "You can attach up to 9 reference images.", "参照画像は最大9枚まで追加できます。"],
    errFile: ["5MB 이하의 PNG, JPEG, WebP 이미지만 추가할 수 있습니다.", "Only PNG, JPEG, or WebP images up to 5MB are supported.", "5MB以下のPNG・JPEG・WebP画像のみ対応しています。"],
    errChar: ["레퍼런스 이미지에 지정할 캐릭터를 선택해주세요.", "Select a character for each character reference image.", "キャラクター参照画像の対象キャラクターを選択してください。"],
    errTarget: ["소품 또는 기타 레퍼런스의 대상 이름을 입력해주세요.", "Enter a target name for prop or other reference images.", "小道具またはその他の参照対象名を入力してください。"],
    errOtherNote: ["기타 레퍼런스는 참고할 내용을 입력해주세요.", "Enter a note for 'Other' reference images.", "その他の参照画像は参考内容を入力してください。"],
  };
  const langIdx = () => (I18n.language === "ko" ? 0 : I18n.language === "ja" ? 2 : 1);
  const pick = (key) => copy[key][langIdx()];
  const pickMap = (group, key) => (copy[group][key] || copy[group].character || [])[langIdx()] || key;

  let draftRefs = [];

  const box = document.createElement("details");
  box.className = "sg-ref-box";
  box.id = "sg-draft-references";
  const summary = document.createElement("summary");
  const summaryTitle = document.createElement("span");
  const summaryCount = document.createElement("span");
  summaryCount.className = "sg-ref-count";
  summary.append(summaryTitle, summaryCount);

  const help = document.createElement("p");
  help.className = "helper sg-ref-help";

  const toolbar = document.createElement("div");
  toolbar.className = "sg-ref-toolbar";
  const addBtn = document.createElement("button");
  addBtn.type = "button";
  addBtn.className = "secondary sg-ref-add";
  const clearBtn = document.createElement("button");
  clearBtn.type = "button";
  clearBtn.className = "quiet sg-ref-clear";
  const fileInput = document.createElement("input");
  fileInput.type = "file";
  fileInput.accept = "image/png,image/jpeg,image/webp";
  fileInput.multiple = true;
  fileInput.hidden = true;
  toolbar.append(addBtn, clearBtn, fileInput);

  const list = document.createElement("div");
  list.className = "sg-ref-list";

  box.append(summary, help, toolbar, list);
  production.before(box);

  function currentCharacters() {
    try {
      const cards = document.querySelectorAll("#characters .character");
      return Array.from(cards, (_, i) => {
        const id = String(briefForm.elements.namedItem(`c${i}_id`)?.value || `character_${i + 1}`).trim();
        const name = String(briefForm.elements.namedItem(`c${i}_name`)?.value || "").trim();
        return {id, name: name || id};
      });
    } catch {
      return [];
    }
  }

  function reconcileCharacterIds() {
    const chars = currentCharacters();
    const ids = new Set(chars.map((c) => c.id));
    for (const item of draftRefs) {
      if (item.kind === "character" && (!item.character_id || !ids.has(item.character_id))) {
        item.character_id = chars[0]?.id || "";
      }
    }
  }

  function updateSummary() {
    summaryTitle.textContent = pick("summary");
    summaryCount.textContent = pick("count").replace("{n}", String(draftRefs.length));
    help.textContent = pick("help");
    addBtn.textContent = pick("add");
    addBtn.disabled = draftRefs.length >= MAX_REFS;
    clearBtn.textContent = pick("clear");
    clearBtn.hidden = draftRefs.length === 0;
  }

  function imageUrl(item) {
    return item.source === "saved"
      ? `/storyboard-generator/api/references/image/${encodeURIComponent(item.id)}`
      : `/storyboard-generator/api/draft-references/image/${encodeURIComponent(item.id)}`;
  }

  function renderRefs() {
    reconcileCharacterIds();
    updateSummary();
    list.replaceChildren();
    if (!draftRefs.length) {
      const empty = document.createElement("p");
      empty.className = "helper sg-ref-empty";
      empty.textContent = pick("empty");
      list.append(empty);
      return;
    }
    const chars = currentCharacters();
    draftRefs.forEach((item, index) => {
      const card = document.createElement("div");
      card.className = "sg-ref-card";

      const head = document.createElement("div");
      head.className = "sg-ref-card-head";

      const thumb = document.createElement("img");
      thumb.className = "sg-ref-thumb";
      thumb.src = imageUrl(item);
      thumb.alt = item.name || `<Picture ${index + 1}>`;

      const meta = document.createElement("div");
      meta.className = "sg-ref-meta";
      const badge = document.createElement("span");
      badge.className = "sg-ref-badge";
      badge.textContent = `<Picture ${index + 1}>`;
      const fname = document.createElement("span");
      fname.className = "sg-ref-name";
      fname.textContent = item.name || "image";
      meta.append(badge, fname);

      const actions = document.createElement("div");
      actions.className = "sg-ref-actions";
      const up = document.createElement("button");
      up.type = "button"; up.className = "quiet"; up.textContent = "↑";
      up.title = pick("moveUp"); up.setAttribute("aria-label", `${pick("moveUp")} (${badge.textContent})`); up.disabled = index === 0;
      up.addEventListener("click", () => {
        if (index === 0) return;
        [draftRefs[index - 1], draftRefs[index]] = [draftRefs[index], draftRefs[index - 1]];
        dirty = true;
        renderRefs();
      });
      const down = document.createElement("button");
      down.type = "button"; down.className = "quiet"; down.textContent = "↓";
      down.title = pick("moveDown"); down.setAttribute("aria-label", `${pick("moveDown")} (${badge.textContent})`); down.disabled = index === draftRefs.length - 1;
      down.addEventListener("click", () => {
        if (index >= draftRefs.length - 1) return;
        [draftRefs[index + 1], draftRefs[index]] = [draftRefs[index], draftRefs[index + 1]];
        dirty = true;
        renderRefs();
      });
      const del = document.createElement("button");
      del.type = "button"; del.className = "quiet"; del.textContent = "×";
      del.title = pick("remove"); del.setAttribute("aria-label", `${pick("remove")} (${badge.textContent})`);
      del.addEventListener("click", () => {
        draftRefs.splice(index, 1);
        dirty = true;
        renderRefs();
      });
      actions.append(up, down, del);
      head.append(thumb, meta, actions);

      const grid = document.createElement("div");
      grid.className = "sg-ref-fields";

      // Kind select
      const kindWrap = document.createElement("label");
      kindWrap.textContent = pick("kindLabel");
      const kindSelect = document.createElement("select");
      for (const k of ["character", "background", "prop", "other"]) {
        const opt = document.createElement("option");
        opt.value = k;
        opt.textContent = pickMap("kinds", k);
        opt.selected = item.kind === k;
        kindSelect.append(opt);
      }
      kindSelect.addEventListener("change", () => {
        item.kind = kindSelect.value;
        if (item.kind === "character") {
          item.character_id = chars[0]?.id || "";
          item.role = item.role && copy.roles[item.role] ? item.role : "appearance";
          item.target_name = "";
        } else {
          item.character_id = "";
          item.role = item.kind === "background" ? "environment" : item.kind;
        }
        dirty = true;
        renderRefs();
      });
      kindWrap.append(kindSelect);
      grid.append(kindWrap);

      // Target control (character dropdown or manual name input)
      const targetWrap = document.createElement("label");
      targetWrap.textContent = pick("targetLabel");
      if (item.kind === "character") {
        const charSelect = document.createElement("select");
        for (const c of chars) {
          const opt = document.createElement("option");
          opt.value = c.id;
          opt.textContent = c.name === c.id ? c.id : `${c.name} (${c.id})`;
          opt.selected = item.character_id === c.id;
          charSelect.append(opt);
        }
        charSelect.addEventListener("change", () => {
          item.character_id = charSelect.value;
          dirty = true;
        });
        targetWrap.append(charSelect);
      } else {
        const targetInput = document.createElement("input");
        targetInput.type = "text";
        targetInput.maxLength = 100;
        targetInput.value = item.target_name || "";
        targetInput.placeholder = pick(
          item.kind === "background" ? "bgPlaceholder" : item.kind === "prop" ? "propPlaceholder" : "otherPlaceholder"
        );
        targetInput.addEventListener("input", () => {
          item.target_name = targetInput.value;
          dirty = true;
        });
        targetWrap.append(targetInput);
      }
      grid.append(targetWrap);

      // Role dropdown for character
      if (item.kind === "character") {
        const roleWrap = document.createElement("label");
        roleWrap.textContent = pick("roleLabel");
        const roleSelect = document.createElement("select");
        for (const r of ["appearance", "face", "outfit", "expression", "body", "detail"]) {
          const opt = document.createElement("option");
          opt.value = r;
          opt.textContent = pickMap("roles", r);
          opt.selected = (item.role || "appearance") === r;
          roleSelect.append(opt);
        }
        roleSelect.addEventListener("change", () => {
          item.role = roleSelect.value;
          dirty = true;
        });
        roleWrap.append(roleSelect);
        grid.append(roleWrap);
      }

      // Note input
      const noteWrap = document.createElement("label");
      noteWrap.className = "sg-ref-note-field";
      noteWrap.textContent = pick("noteLabel");
      const noteInput = document.createElement("input");
      noteInput.type = "text";
      noteInput.maxLength = 1000;
      noteInput.value = item.note || "";
      noteInput.placeholder = pick(item.kind === "other" ? "otherNotePlaceholder" : "notePlaceholder");
      noteInput.addEventListener("input", () => {
        item.note = noteInput.value;
        dirty = true;
      });
      noteWrap.append(noteInput);
      grid.append(noteWrap);

      card.append(head, grid);
      list.append(card);
    });
  }

  function serializeRefs() {
    reconcileCharacterIds();
    return draftRefs.map((item) => ({
      id: item.id,
      kind: item.kind,
      character_id: item.kind === "character" ? item.character_id : "",
      target_name: item.kind === "character" ? "" : String(item.target_name || "").trim(),
      role: item.kind === "character" ? (item.role || "appearance") : (item.kind === "background" ? "environment" : item.kind),
      note: String(item.note || "").trim(),
    }));
  }

  function validateRefs() {
    reconcileCharacterIds();
    const chars = new Set(currentCharacters().map((c) => c.id));
    for (const item of draftRefs) {
      if (item.kind === "character" && !chars.has(item.character_id)) {
        box.open = true;
        throw new Error(pick("errChar"));
      }
      if ((item.kind === "prop" || item.kind === "other") && !String(item.target_name || "").trim()) {
        box.open = true;
        throw new Error(pick("errTarget"));
      }
      if (item.kind === "other" && !String(item.note || "").trim()) {
        box.open = true;
        throw new Error(pick("errOtherNote"));
      }
    }
  }

  function readDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error(pick("errFile")));
      reader.readAsDataURL(file);
    });
  }

  async function handleFiles(files) {
    const selected = Array.from(files || []);
    if (!selected.length) return;
    if (draftRefs.length + selected.length > MAX_REFS) {
      notice(pick("errLimit"), true);
      return;
    }
    const chars = currentCharacters();
    let added = false;
    setBusy(true, pick("uploading"));
    try {
      for (const file of selected) {
        if (!ALLOWED_MIMES.has(file.type) || file.size > MAX_BYTES || file.size < 12) {
          throw new Error(pick("errFile"));
        }
        const data = await readDataUrl(file);
        const uploaded = await api("/storyboard-generator/api/draft-references/upload", {
          name: file.name || "image.png",
          data,
        });
        const asset = uploaded.asset;
        draftRefs.push({
          id: asset.id,
          name: asset.name,
          source: "draft",
          kind: chars.length ? "character" : "background",
          character_id: chars[0]?.id || "",
          target_name: "",
          role: chars.length ? "appearance" : "environment",
          note: "",
        });
        added = true;
      }
    } catch (error) {
      notice(error.message, true);
    } finally {
      fileInput.value = "";
      setBusy(false);
      if (added) {
        box.open = true;
        dirty = true;
      }
      renderRefs();
    }
  }

  addBtn.addEventListener("click", () => {
    if (!busy && draftRefs.length < MAX_REFS) fileInput.click();
  });
  clearBtn.addEventListener("click", () => {
    draftRefs = [];
    dirty = true;
    renderRefs();
  });
  fileInput.addEventListener("change", () => handleFiles(fileInput.files));

  const previousValidate = validateBriefInputs;
  validateBriefInputs = function() {
    const result = previousValidate();
    validateRefs();
    return result;
  };

  if (typeof setBusy === "function") {
    const previousSetBusy = setBusy;
    setBusy = function(value, message) {
      previousSetBusy(value, message);
      if (!value) renderRefs();
    };
  }

  let loadingIntoCreate = false;
  let pendingLoadedRefs = null;
  if (typeof loadSaved === "function") {
    const previousLoadSaved = loadSaved;
    loadSaved = async function(id, forConversion) {
      loadingIntoCreate = !forConversion;
      pendingLoadedRefs = null;
      try {
        const result = await previousLoadSaved(id, forConversion);
        if (!forConversion && Array.isArray(pendingLoadedRefs)) {
          draftRefs = pendingLoadedRefs.slice(0, MAX_REFS).map((item) => ({
            id: item.id,
            name: item.name || "image",
            source: "saved",
            kind: item.kind || (item.role === "environment" ? "background" : "character"),
            character_id: item.character_id || "",
            target_name: item.target_name || "",
            role: item.role || "appearance",
            note: item.note || "",
          }));
          if (draftRefs.length) box.open = true;
          renderRefs();
        }
        return result;
      } finally {
        loadingIntoCreate = false;
        pendingLoadedRefs = null;
      }
    };
  }

  const previousApi = api;
  api = async function(path, body) {
    if (typeof path === "string" && body && typeof body === "object") {
      if ((path.endsWith("/api/generate") || path.endsWith("/api/library/save") || (path.endsWith("/api/validate") && body.brief))
          && draftRefs.length && !body.references) {
        body = {...body, references: serializeRefs()};
      }
    }
    const response = await previousApi(path, body);
    if (loadingIntoCreate && typeof path === "string" && path.endsWith("/api/library/load")
        && Array.isArray(response?.references)) {
      pendingLoadedRefs = response.references;
    }
    return response;
  };

  // Sync character dropdowns whenever characters are added, removed, or renamed.
  const charsContainer = document.getElementById("characters");
  if (charsContainer) {
    new MutationObserver(() => {
      if (draftRefs.length) renderRefs();
    }).observe(charsContainer, {childList: true, subtree: false});
    charsContainer.addEventListener("change", (event) => {
      if (draftRefs.length && /_name$|_id$/.test(event.target?.name || "")) renderRefs();
    });
  }

  window.addEventListener("languagechange", renderRefs);
  renderRefs();
})();
