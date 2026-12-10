# v0.1.10-beta — Multimodal reference images, streamlined brief & generation repair

## English

- **Pre-generation multimodal reference images**: Attach up to 9 character, background, prop, or other reference images (`<Picture 1>`–`<Picture 9>`) directly in the Create tab with manual target assignment (character selector synced with the cast list, or custom background/prop label, focus role, and note).
  - Supports native multimodal requests across OpenAI (Chat Completions & Responses), LM Studio, Claude, and Ollama (`/api/chat`), with automatic LLM transport downscaling (max 1024px) while preserving original bytes locally.
  - Uses a hybrid strategy: storyboards with 12 shots or fewer send images directly in the generation call; 13+ shot batch generations extract one compact factual visual summary and reuse it across the outline and every batch so images are not resent repeatedly.
  - Instructs the model to reflect visible appearance, clothing, and background layout without inventing unseen details (such as extra buttons or accessories).
  - Automatically carries attached references into saved storyboards so the Convert tab inherits them without re-uploading.
- **Streamlined story input**: Removed the redundant initial situation (`시작 상황 · 위치 · 소품`) field from the Create UI while keeping empty-string schema compatibility for stored projects and locked-shot regenerations. Also combines story development and ending with optional per-shot direction notes.
- **Generation reliability**: Completes missing off-screen character states for large casts and performs one bounded automatic repair request when a generated storyboard fails application validation.

Validation: 51 addon and route tests (`python -m unittest discover -s tests -v`), `ruff check .`, and JavaScript syntax checks (`node --check`). Release ZIPs are built via `git archive` and exclude private settings, API keys, saved databases, and generated media.

## 한국어

- **콘티 제작 단계 멀티모달 레퍼런스 이미지 지원**: 콘티 제작 탭에서 캐릭터·배경·소품·기타 이미지를 최대 9장(`<Picture 1>`~`<Picture 9>`) 첨부하고, 각 이미지의 대상(캐릭터 선택 또는 배경·소품 이름 수기 지정, 반영 범위, 메모)을 직접 지정할 수 있습니다.
  - OpenAI(Chat Completions·Responses), LM Studio, Claude, Ollama(`/api/chat`) 4개 제공자의 네이티브 멀티모달 입력을 지원합니다.
  - **하이브리드 전달**: 12컷 이하는 생성 요청에 이미지를 직접 첨부하고, 13컷 이상 분할 생성에서는 최초 1회만 시각 요약을 추출해 전체 설계와 각 배치에 재사용합니다.
  - 이미지에서 실제 보이는 외형·의상·배경 구조만 반영하고 없는 디테일(단추 등)을 지어내지 않도록 프롬프트 규칙을 추가했습니다.
  - 콘티 저장 시 제작 단계에서 올린 레퍼런스가 변환 탭에 자동으로 승계되어 다시 올릴 필요가 없습니다.
- **입력 간소화**: 스토리 도입부와 중복되던 `시작 상황 · 위치 · 소품` 입력 칸을 제작 UI에서 제거했습니다(기존 저장본·고정 컷 호환은 유지). 이야기 전개·결말 통합 입력과 컷별 연출 지시 기능도 포함됩니다.
- **생성 안정성 보강**: 다인물 컷의 화면 밖 캐릭터 상태 자동 보완과 출력 검증 오류 시 1회 자동 보완 요청을 지원합니다.

검증: 51개 단위·라우트 테스트, Ruff 린트, JavaScript 문법 검사를 모두 통과했습니다. 업데이트 후 ComfyUI 재시작 및 브라우저 강력 새로고침(`Ctrl+F5`)을 진행해 주세요.

## 日本語

- **コンテ作成時のマルチモーダル参照画像に対応**: 作成タブでキャラクター・背景・小道具・その他の画像を最大9枚（`<Picture 1>`〜`<Picture 9>`）添付し、各画像の対象（キャラクター選択または背景・小道具名の手動指定、反映範囲、メモ）を指定できます。
  - OpenAI（Chat Completions・Responses）、LM Studio、Claude、Ollama（`/api/chat`）のネイティブマルチモーダル入力に対応しています。
  - **ハイブリッド送信**: 12カット以下は生成リクエストに画像を直接添付し、13カット以上の分割生成では初回1回のみ視覚要約を抽出して全体設計と各バッチで再利用します。
  - 保存時に参照画像が変換タブへ自動引き継ぎされるため、再アップロードは不要です。
- **入力項目の簡素化**: 物語の導入と重複していた「開始状況」欄をUIから削除しました（既存保存データとの互換性は維持）。展開・結末の統合入力とカット別演出指示にも対応しています。
- **生成安定性の向上**: 画面外キャラクター状態の自動補完と、検証エラー時の1回限定自動修正に対応しました。

検証: 51件の単体・ルートテスト、Ruff、JavaScript構文チェックを通過しています。更新後はComfyUIを再起動し、`Ctrl+F5`で再読み込みしてください。
