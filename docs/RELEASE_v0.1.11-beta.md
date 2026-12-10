# v0.1.11-beta — Neutral default character IDs & UI polish

## English

- **Neutral default character IDs (`character_1`, `character_2`)**: Fresh blank storyboards now start with neutral `character_1` and `character_2` IDs instead of gendered `girl_1` / `girl_2` defaults, preventing LLM gender bias when interpreting character traits or multimodal reference images. Existing saved projects keep their original IDs intact.
- **ComfyUI Studio & interactive sample UI polish**:
  - Aligned native browser controls (`accent-color`, `caret-color`, `::selection`) with the dark terracotta workbench palette and added visible `:focus-visible` outlines and `aria-label`s for reference reorder/delete buttons.
  - Flattened reference image rows to eliminate nested card-inside-card clutter and simplified template-style labels.
  - Removed unused `Inter` font fallback, decorative status dot, and glued button arrows from the interactive demo site.

Validation: 51 addon and route tests (`python -m unittest discover -s tests -v`), `ruff check .`, and JavaScript syntax checks (`node --check`). Release ZIPs are built via `git archive` and exclude private settings, API keys, and local databases.

## 한국어

- **중립 기본 캐릭터 ID (`character_1`, `character_2`)**: 새 빈 콘티를 열 때 성별 편향을 유발하던 기본 `girl_1`, `girl_2` 대신 중립적인 `character_1`, `character_2`를 부여합니다. 기존 저장본을 불러올 때는 원래 ID를 그대로 유지합니다.
- **ComfyUI Studio 및 데모 UI 정리**:
  - 체크박스·커서·텍스트 선택(`accent-color`, `caret-color`, `::selection`)을 워크벤치 포인트 컬러(`#e7a07e`)로 통일하고, 키보드 포커스 링 및 레퍼런스 순서 변경/삭제 버튼의 `aria-label`을 보강했습니다.
  - 레퍼런스 이미지 목록의 중첩 카드 스타일과 템플릿형 부제 문구를 깔끔하게 평탄화·간소화했습니다.
  - 인터랙티브 데모 페이지의 미사용 폰트(`Inter`), 장식용 점, 버튼 끝 화살표 등을 정리했습니다.

검증: 51개 단위·라우트 테스트, Ruff 린트, JavaScript 문법 검사를 모두 통과했습니다. 업데이트 후 ComfyUI 재시작 및 `Ctrl+F5` 새로고침을 진행해 주세요.

## 日本語

- **中立なデフォルトキャラクターID（`character_1`、`character_2`）**: 新規作成時の初期IDを `girl_1` / `girl_2` から中立な `character_1` / `character_2` に変更しました（既存保存データのIDは保持）。
- **UI・アクセシビリティの改善**: ワークベンチの配色に合わせた `accent-color` / `::selection`、フォーカス表示と `aria-label` の強化、参照画像リストのフラット化、およびインタラクティブデモの不要な装飾・テンプレート表現の整理を行いました。

検証: 51件の単体・ルートテスト、Ruff、JavaScript構文チェックを通過しています。
