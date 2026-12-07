# RichSheet v2 종목 심층 분석(Deep Analysis) 기능 기획서

> **대상 시스템**: `ai-rich-v2-dashboard` (Firebase Hosting + Auth + Cloud Firestore + GitHub Actions 배치)  
> **작성 배경**: 일일 배치 AI가 1차 스크리닝(TOP 20 / 정배열 돌파 / 선제 돌파 / 보유종목 점검)을 담당하는 가운데, 실제 매수 집행 직전 **단일 종목에 대해 펀더멘털·실적 일정·리스크·반론(Bear Case)·실행 시나리오까지 검증하는 2차 심층 분석 레이어**를 설계한다.

---

## 1. 배치 AI vs 심층 분석 역할 분리

| 구분 | 1차: 일일 배치 AI (현재 구현) | 2차: 종목 심층 분석 (본 기획) |
| :--- | :--- | :--- |
| **목적** | 약 650종목 중 선별된 후보군 빠르게 비교·필터링 | 매수/추매/청산 결정 직전 **단일 종목 정밀 검증** |
| **실행 시점** | 평일 장 마감 후 1회 자동 배치 | 사용자가 특정 종목을 선택해 요청할 때 (또는 관심종목 배치) |
| **대상 범위** | TOP 20, ALIGNED(15), EARLY(15), 보유종목 전체 | 사용자가 선택한 1개 종목 (`DetailPanel` / `PortfolioView`) |
| **권장 모델 (2-Tier)** | **`gemini-3.5-flash-lite`** (`minimal` thinking · 초고속/고효율) | **`gemini-4-hydrogen`** (`medium`~`high` thinking · 정밀 추론) |
| **분석 깊이** | 요약 · 촉매 · 경계 포인트 (3~4줄) | 6대 영역 정밀 리포트 (GO/WAIT/SKIP 판정, 반론, 체크리스트) |
| **입력 컨텍스트** | 기술 지표 + 최근 뉴스 헤드라인 3건 | 차트 추세(EMA/거래량 프로파일) + 뉴스 + 실적/공시 + 계좌 사이징/보유 현황 |

---

## 2. 단계별 구현 아키텍처 로드맵

현재 프로젝트의 **월 $0.00 (Firebase Spark 무료 플랜)** 제약을 해치지 않으면서 점진적으로 고도화할 수 있도록 3단계 로드맵으로 설계한다.

| 단계 | 방식 | 인프라 / 비용 | 보안 & 제약 | 추천 적용 시점 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 1A** | **원클릭 심층 분석 프롬프트 복사** | 프론트엔드 전용 (**월 $0**) | API 키 불필요, 외부 채팅 AI(Gemini/Claude/ChatGPT) 즉시 활용 | **즉시 (최우선)** |
| **Phase 1B** | **브라우저 BYOK 실시간 Gemini 호출** | 브라우저 → Gemini API 직접 호출 (**월 $0**) | 소유자 단독 앱 전제 (`localStorage` 본인 키 저장, Google Search Grounding 옵션) | **1차 확장** |
| **Phase 2** | **관심종목(Watchlist) / 수동 Dispatch 배치** | GitHub Actions → Firestore (`deep_reports`) (**월 $0**) | 키가 GitHub Secrets에만 존재(브라우저 노출 0), 리포트 영구 아카이빙 | **2차 확장** |
| **Phase 3** | **서버리스 프록시 온디맨드 + 웹 검색** | Cloud Run / Functions (`Blaze` 소액 종량제) | Firebase ID Token 검증 + 서버 키 관리 + 실적/공시 API 결합 | **고급 확장 (선택)** |

### Phase 1: 월 $0 즉시 적용 (프롬프트 복사 + 브라우저 BYOK)
1. **원클릭 심층 분석 프롬프트 생성기 (`web/src/lib/deepAnalysisPrompt.ts`)**:
   - 현재 대시보드가 이미 보유한 데이터(종목명, 시장 국면 `US/KR`, 신호 유형, 최근 `ChartBar` 20~60일 요약 추세, `EMA 10/20/50` 이격도, 박스폭, 거래량비, 진입가/1·2차 손절/2R 목표, 내 계좌 총자산·1회 리스크%·권장수량, 보유 중일 경우 평단가·수익률·메모, 최신 뉴스 3건)를 표준화된 프롬프트로 조립한다.
   - `DetailPanel`의 버튼 클릭 시 클립보드 복사 + 토스트 피드백.
2. **브라우저 BYOK (Bring Your Own Key) 실시간 Gemini 분석**:
   - 설정 패널에 소유자 본인의 Gemini API Key 입력란 추가 (Firestore에 저장하지 않고 **브라우저 `localStorage`에만 저장**).
   - 기본 모델은 심층 추론용 **`gemini-4-hydrogen`**(`thinkingLevel: "medium"` 또는 `"high"`, 대안 `gemini-3.8-flash`)을 사용하고, 선택적으로 `tools: [{ google_search: {} }]` (Google Search Grounding) 활성화로 **실적 발표일·최신 악재/호재·밸류에이션 컨센서스**까지 실시간 조회.
   - 동일 날짜(`scanDate`) + 동일 티커 결과는 `sessionStorage`/`localStorage`에 캐싱해 중복 토큰 낭비를 차단.

### Phase 2: 관심종목(Watchlist) 기반 GitHub Actions 자동 심층 리포트 (월 $0)
1. **Watchlist 컬렉션 도입**:
   - 사용자가 `DetailPanel`에서 **「심층 관찰(★)」** 토글 시 Firestore `user_watchlists/{uid}/items/{ticker}`에 저장 (최대 10종목 제한으로 무료 티어 보호).
2. **배치 파이프라인 확장 (`screener/deep_analysis.py`)**:
   - `daily-screener.yml` 마지막 단계에서 **당일 Watchlist 종목 + 보유 종목 중 경보(`STOP1_BREACH`, `EMA50_BREACH`) 종목**에 대해서만 심층 리포트 생성.
   - 추가 수동 실행 지원: `.github/workflows/deep-analysis.yml` (`workflow_dispatch` 입력 `ticker`, `market`)를 두어 대시보드 외 단일 종목도 요청 시 Firestore에 적재.
3. **Firestore 저장 경로**:
   - `screener_runs/{scanDate}/deep_reports/{ticker}` (차트 서브컬렉션과 동일하게 `retain_chart_runs` 정책으로 자동 정리).

### Phase 3: 서버리스 프록시 온디맨드 (Firebase Blaze 전환 시)
- Cloud Run 1개 엔드포인트(`POST /api/deep-analyze`)에서 `Authorization: Bearer <Firebase ID Token>`을 검증(`dellwon@gmail.com` 일치 확인)한 뒤, 서버 측 `GEMINI_API_KEY` + Google Search Grounding + 실적 캘린더(`yfinance.Ticker.calendar`) + SEC/DART 공시 요약을 결합해 리포트를 반환하고 Firestore에 캐시한다.

---

## 3. 6대 심층 분석 리포트 표준 스키마

모든 Phase(프롬프트 복사 결과, BYOK JSON 응답, 배치 저장 문서)는 아래 공통 JSON/리포트 구조를 따른다.

```json
{
  "ticker": "NVDA",
  "scanDate": "2026-12-07",
  "verdict": "GO",
  "confidence": 82,
  "thesis": "핵심 투자 논리 2~3문장",
  "technicalDiagnosis": {
    "trendStructure": "EMA 10>20>50 정배열 및 이격도 평가",
    "volumeProfile": "돌파/눌림 구간 거래량 신뢰도",
    "fakeoutRisk": "LOW | MEDIUM | HIGH"
  },
  "fundamentalAndCatalyst": {
    "catalysts": ["촉매 1", "촉매 2"],
    "earningsRisk": "다음 실적 발표일 및 D-Day 주의 여부",
    "macroAlignment": "현재 시장 국면(RISK_ON/CAUTION/RISK_OFF)과의 적합도"
  },
  "bearCase": [
    "실패 시나리오 1 (예: 박스 상단 안착 실패 후 거래량 감소)",
    "실패 시나리오 2 (예: 섹터 리더 약세 동조화)",
    "실패 시나리오 3 (예: 거시 이벤트/실적 가이던스 리스크)"
  ],
  "executionPlan": {
    "entryStrategy": "분할 진입 또는 돌파 확인 매수 조건",
    "stopProtocol": "1차/2차 손절선 기준 대응 규율",
    "trailingPlan": "2R 도달 시 부분 익절 및 EMA20 트레일링 규칙"
  },
  "checklist": [
    { "item": "시장 국면 허용치 부합", "status": "PASS", "note": "RISK_ON 1.0x" },
    { "item": "EMA20 대비 단기 과열(<12%) 이내", "status": "PASS", "note": "+4.8%" },
    { "item": "실적 발표 임박(5거래일 이내) 여부", "status": "WARN", "note": "발표 D-4 확인 필요" }
  ]
}
```

### 6대 UI 섹션 요약
1. **① 종합 판정 배너 (`GO` / `WAIT` / `SKIP`) & 확신도 점수**: 매수 실행 vs 눌림 대기 vs 패스 명확화.
2. **② 기술적 구조 정밀 진단**: 60일 수익률, EMA 정배열 일차, 박스 밀집도, 거래량비 기반 가짜돌파 위험도(`LOW / MEDIUM / HIGH`).
3. **③ 펀더멘털·뉴스·실적 일정 리스크**: 최신 뉴스 촉매 + 실적 발표일(Earnings D-Day) 임박 경보 + 시장 국면(`RISK_ON / CAUTION / RISK_OFF`) 정합성.
4. **④ 반론 / Bear Case (Devil's Advocate)**: 확증 편향을 막기 위해 "이 트레이드에서 돈을 잃게 되는 3가지 이유"를 강제 생성.
5. **⑤ 시나리오별 실행 플랜**: 권장 수량 기반 1차·2차 분할 진입, 1차 손절(50% 축소)·2차 손절(전량), 2R 이후 EMA20 트레일링 스톱 규율.
6. **⑥ 매수 전 최종 체크리스트 (`PASS / WARN / FAIL`)**: 체크리스트 중 `FAIL` 항목이 있으면 진입 버튼 상단에 경고 표시.

---

## 4. UI/UX 흐름 및 통합 설계

```mermaid
flowchart LR
    A[종목 선택<br/>스크리너 / 포트폴리오] --> B[DetailPanel<br/>AI 투자의견 카드]
    B --> C{심층 분석 실행 방식}
    C -->|월 $0 즉시| D[심층 분석 프롬프트 복사]
    C -->|BYOK 키 설정 시| E[실시간 Gemini 심층 분석 요청]
    C -->|Phase 2 배치| F[저장된 deep_reports 조회]
    E --> G{로컬/Firestore 캐시 확인}
    G -->|Hit| H[DeepAnalysisDrawer 표시]
    G -->|Miss| I[Gemini 호출 + JSON 파싱]
    I --> H
    F --> H
    H --> J[판정 GO/WAIT/SKIP + Bear Case + 체크리스트 확인]
    J --> K[매수 기록 모달 연결]
```

### 화면 통합 포인트
- **`DetailPanel.tsx` (`AI 투자의견` 카드 하단 액션 바)**:
  - **「심층 프롬프트 복사」** 버튼 (기본 제공, $0)
  - **「AI 심층 분석 실행」** 버튼 (BYOK 키 또는 `deep_reports` 존재 시 활성화, 미설정 시 키 설정 안내)
- **`DeepAnalysisDrawer.tsx` (우측 슬라이드 오버 또는 모달)**:
  - 좌측 차트를 가리지 않고 상단 판정 배너 → 6대 섹션 아코디언/카드로 출력.
  - 하단에 **「이 플랜으로 매수 기록」** CTA를 배치해 `PortfolioModal`과 바로 연결.

---

## 5. 보안 · 캐싱 · 비용 관리 원칙

### 1) `firestore.rules` 확장안 (Phase 2 도입 시)
`screener_runs/{runId}/charts/{ticker}`와 동일한 소유자 읽기 전용 패턴을 적용한다.
```text
match /screener_runs/{runId}/deep_reports/{ticker} {
  allow read: if isAuthorizedOwner();
  allow write: if false; // Admin SDK 배치 전용
}

match /user_watchlists/{uid}/items/{ticker} {
  allow read, create, update, delete: if isOwner(uid);
}
```
- BYOK 키는 **절대 Firestore나 Git에 저장하지 않고** 사용자 브라우저 `localStorage`에만 보관한다.

### 2) 캐싱 전략 (중복 호출 방지)
- 키 구조: `deep_analysis:{scanDate}:{ticker}:{model}`
- 동일 거래일 스캔 데이터(`scanDate`) 기준 이미 생성된 리포트가 있으면 재호출하지 않고 캐시에서 즉시 반환(수동 **「강제 재분석」** 버튼만 예외).

### 3) 예상 비용 (2-Tier 모델 라우팅 기준)
- **1차 배치 (`gemini-3.5-flash-lite`)**: 대량 후보 일괄 요약용 — 무료 티어 RPM/일일 한도가 넉넉하고 유료 단가도 가장 저렴.
- **2차 심층 분석 (`gemini-4-hydrogen`)**: 종목 1회 심층 분석 토큰량(입력 약 1,500~2,500 + 출력/추론 약 1,500 tokens).
- **Phase 1(BYOK) / Phase 2(Watchlist ≤ 10종목)**: 하루 5~10회 수준으로 Gemini 무료 티어 내 **월 $0** 운용 가능.
- **유료 API 전환 시에도**: 1차 배치는 `gemini-3.5-flash-lite`, 매수 직전 종목만 `gemini-4-hydrogen`으로 분리 호출하므로 비용 예측이 매우 안정적이다.
