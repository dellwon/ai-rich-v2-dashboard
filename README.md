# RichSheet v2 — 부자시트 v2 Firebase 대시보드 (`ai-rich-v2-dashboard`)

[`ARCH-PORT-001`](file:///C:/Project/ai-profit-master/02_quant_finxai/06_personal_portfolio_control_and_richsheet_v2_architecture.md)의 `부자시트_v2_스크리너.ipynb`를 **Firebase Hosting + Auth + Cloud Firestore + GitHub Actions(월 \$0.00 Spark 무료 플랜)** 기반의 웹 대시보드/자동화 앱으로 구축한 프로젝트입니다.

## 아키텍처 (Option A · Spark 무료 플랜)
- **배치 스크리너 (`screener/`)**:
  - S&P500 + NASDAQ100 + US 주요 ETF(26) + KOSPI 대형주(50) 약 650종목 스캔 (레버리지/인버스 자동 제외)
  - 시장 국면(`SPY`, `^KS11` ➔ `RISK_ON / CAUTION / RISK_OFF`) 및 3단 깔때기(`BREAKOUT / WATCH / TREND_PULLBACK`) 판정
  - 추천 TOP 20 AI 투자의견(Gemini API + 내장 정량 AI 100% 폴백) 및 TOP 50 140일 캔들+EMA 데이터 Firestore 적재
  - GitHub Actions(`.github/workflows/daily-screener.yml`): 매 평일 장 마감 후(UTC 22:30 / KST 07:30) 자동 실행 + 수동 트리거 지원
- **웹 대시보드 (`web/`, React + TypeScript + Vite + Tailwind CSS + `lightweight-charts`)**:
  - `ui-ux-pro-max` OLED 다크 모드 디자인 시스템 적용 (`design-system/richsheet-v2/`)
  - Firebase Auth Google 로그인(소유자 이메일 전용) + `firestore.rules` 최소 권한 보안 규칙
  - 실시간 포지션 사이징(총자산 · 1회 리스크% · 단일 비중 상한 변경 시 전 종목 권장 수량 즉시 재계산 및 Firestore 저장)
  - TradingView `lightweight-charts` 인터랙티브 캔들 차트 (`EMA 10/20/50`, `진입가`, `1차/2차 손절선`, `2R 목표가`)

## GitHub Actions 자동화 설정 (1회만 등록)
GitHub 저장소(`https://github.com/dellwon/ai-rich-v2-dashboard`) ➔ **Settings > Secrets and variables > Actions**에 아래 2개 시크릿을 등록하세요:

1. `FIREBASE_SERVICE_ACCOUNT_JSON` (**필수**):
   - [Firebase Console > 프로젝트 설정 > 서비스 계정](https://console.firebase.google.com/project/ai-rich-v2-dashboard/settings/serviceaccounts/adminsdk) ➔ **새 비공개 키 생성**으로 다운로드한 JSON 전체 내용
2. `GEMINI_API_KEY` (**선택**):
   - 미등록 시 내장 정량 AI 엔진(`Quant-Rule Engine`)으로 100% 자동 동작

## 로컬 실행 및 배포
```powershell
# Python 단위 테스트
python -m pytest screener/tests -v

# 프론트엔드 개발 서버
npm run dev --prefix web

# 프론트엔드 프로덕션 빌드 및 Firebase Hosting 배포
npm run build --prefix web
npx -y firebase-tools@latest deploy --only hosting
```
