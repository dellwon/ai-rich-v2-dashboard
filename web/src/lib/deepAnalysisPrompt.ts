import type {
  Candidate,
  ChartBar,
  MarketRegime,
  PortfolioPosition,
  UserSettings,
} from "../types";
import { calcPositionSizing, formatKrwCompact, formatPrice } from "./sizing";

export interface DeepPromptInput {
  candidate: Candidate;
  bars: ChartBar[];
  settings: UserSettings;
  usdkrw: number;
  regime: MarketRegime;
  regimeFactor: number;
  holding?: PortfolioPosition | null;
}

export function buildDeepAnalysisPrompt({
  candidate,
  bars,
  settings,
  usdkrw,
  regime,
  regimeFactor,
  holding,
}: DeepPromptInput): string {
  const sizing = calcPositionSizing(candidate, settings, usdkrw, regimeFactor);
  const latestBar = bars.length > 0 ? bars[bars.length - 1] : null;
  const emaText = latestBar
    ? `EMA10=${latestBar.ema10 ?? "-"}, EMA20=${latestBar.ema20 ?? "-"}, EMA50=${latestBar.ema50 ?? "-"}`
    : "차트 바 미로드";

  const recent20 = bars.slice(-20);
  const high20 = recent20.length > 0 ? Math.max(...recent20.map((b) => b.high)) : null;
  const low20 = recent20.length > 0 ? Math.min(...recent20.map((b) => b.low)) : null;

  const headlines =
    candidate.news_headlines && candidate.news_headlines.length > 0
      ? candidate.news_headlines
      : candidate.news_headline
        ? [candidate.news_headline]
        : [];

  const holdingSection = holding
    ? `- 보유 여부: 보유 중 (매수일 ${holding.buyDate}, 평단가 ${formatPrice(holding.avgPrice, holding.market)}, 수량 ${holding.quantity.toLocaleString("ko-KR")}주, 현재 평가손익 ${
        holding.avgPrice > 0
          ? `${(((candidate.close - holding.avgPrice) / holding.avgPrice) * 100).toFixed(2)}%`
          : "-"
      }, 메모: ${holding.memo || "없음"})`
    : "- 보유 여부: 미보유 (신규 매수 검토 중)";

  const newsSection =
    headlines.length > 0
      ? headlines.map((h, i) => `  ${i + 1}. ${h}`).join("\n")
      : "  - 수집된 최신 뉴스 없음 (최신 실적/공시 웹 검색으로 보완 요청)";

  return `당신은 월스트리트 추세추종 + 펀더멘털 통합 수석 애널리스트입니다.
아래 종목에 대해 실제 매수/추매/청산 집행 직전 2차 심층 검증 리포트를 작성해 주세요.

[1] 종목 & 시장 환경
- 시장 / 티커 / 종목명: [${candidate.market}] ${candidate.ticker} (${candidate.name})
- 현재 시장 국면: ${regime} (포지션 허용 계수 ${regimeFactor}x)
- 포착 신호: ${candidate.signal}${typeof candidate.aligned_days === "number" ? ` (정배열 ${candidate.aligned_days}일차)` : ""}${typeof candidate.days_above_ema50 === "number" ? ` (EMA50 상회 ${candidate.days_above_ema50}일)` : ""}

[2] 기술적 지표 & 가격 계획
- 현재가: ${formatPrice(candidate.close, candidate.market)} | 진입가: ${formatPrice(candidate.entry, candidate.market)}
- 1차 손절(50%): ${formatPrice(candidate.stop_1, candidate.market)} | 2차 손절(잔량): ${formatPrice(candidate.stop_2, candidate.market)} | 2R 목표: ${formatPrice(candidate.target_2r, candidate.market)}
- 거래량비: ${candidate.vol_ratio.toFixed(2)}x | 60일 수익률: ${candidate.ret60_pct.toFixed(1)}% | 박스폭: ${candidate.box_range_pct.toFixed(1)}%
- 최신 EMA 상태: ${emaText}
- 최근 20거래일 고저 범위: ${high20 !== null && low20 !== null ? `${formatPrice(low20, candidate.market)} ~ ${formatPrice(high20, candidate.market)}` : "-"}

[3] 내 계좌 리스크 사이징 & 보유 현황
- 총자산: ${formatKrwCompact(settings.totalEquityKrw)} | 1회 리스크: ${(settings.riskPct * 100).toFixed(2)}% | 단일 비중 상한: ${(settings.maxPosPct * 100).toFixed(0)}%
- 권장 매수 수량: ${sizing.recQty.toLocaleString("ko-KR")}주 (예상 투입 ${formatKrwCompact(sizing.estimatedOrderKrw)}, 손절 리스크 -${formatKrwCompact(sizing.estimatedRiskKrw)})
${holdingSection}

[4] 대시보드 요약 의견 & 최신 뉴스
- 기존 요약: ${candidate.ai_summary || candidate.ai_opinion || "없음"}
- 뉴스 헤드라인:
${newsSection}

[요청 출력 형식 — 6대 심층 검증]
1. 종합 판정 (GO / WAIT / SKIP) 및 확신도 (0~100점) + 핵심 투자 논리 2문장
2. 기술적 구조 진단 (EMA 정배열/이격 과열 여부, 거래량 신뢰도, 가짜돌파 Fakeout 위험도 LOW/MEDIUM/HIGH)
3. 펀더멘털 · 실적 발표 D-Day 리스크 · 최신 촉매 검증 (최신 실적 일정/밸류에이션 포함)
4. 반론 / Bear Case (확증 편향 방지용: 이 진입이 실패할 현실적 시나리오 3가지)
5. 실행 플랜 (분할 진입 조건, 1·2차 손절 대응 규율, 2R 이후 EMA20 트레일링 기준)
6. 매수 전 최종 체크리스트 (PASS / WARN / FAIL 표로 정리)`;
}
