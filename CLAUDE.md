# CLAUDE.md — `ai-firebase-trading` (`RichSheet v2` 부자시트 v2 Firebase 대시보드)

[`ARCH-PORT-001`](../ai-profit-master/02_quant_finxai/06_personal_portfolio_control_and_richsheet_v2_architecture.md) 기반 **Firebase Hosting + Auth + Cloud Firestore + GitHub Actions (월 $0.00 Spark 무료 플랜)** 웹 대시보드 및 배치 스크리너 프로젝트입니다.

---

## 1. 아키텍처 & 주요 디렉터리
- **`screener/` (Python)**: S&P500 + NASDAQ100 + US ETF(26) + KOSPI 대형주(50) 약 650종목 스캔, 시장 국면(`RISK_ON / CAUTION / RISK_OFF`) 및 3단 깔때기(`BREAKOUT / WATCH / TREND_PULLBACK`) 판정, Firestore 적재.
- **`web/` (React + TypeScript + Vite + Tailwind CSS + `lightweight-charts`)**: OLED 다크 모드 대시보드, Firebase Auth Google 로그인, 실시간 포지션 사이징, 인터랙티브 캔들 차트.
- **`.github/workflows/daily-screener.yml`**: 평일 장 마감 후(UTC 22:30 / KST 07:30) 자동 배치.

## 2. 자주 쓰는 명령어
```powershell
# Python 단위 테스트
python -m pytest screener/tests -v

# 프론트엔드 개발 서버 & 프로덕션 빌드
npm run dev --prefix web
npm run build --prefix web

# Firebase Hosting 배포
npx -y firebase-tools@latest deploy --only hosting
```

## 3. UI/디자인 스킬 (`.claude/skills/`)
`banner-design`, `brand`, `design`, `design-system`, `slides`, `ui-styling`, `ui-ux-pro-max`
*(보안 주의: `firestore.rules` 및 서비스 계정 키/시크릿 평문 커밋 금지)*
