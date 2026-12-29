# token-saver

[![ci](https://github.com/minBuild/token-saver/actions/workflows/ci.yml/badge.svg)](https://github.com/minBuild/token-saver/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

프롬프트마다 **그 일을 감당할 수 있는 가장 싼 Claude 모델과 effort 수준**을 골라 줍니다.
판단은 TypeSafe의 System One 결정 모델인 [Jev](https://docs.typesafe.ai)가 한 번의 호출로
수백 밀리초 안에, 1센트의 수백분의 1 비용으로 내리고, 실제 작업은 Claude가 알맞은 크기로 합니다.
Jev 대신 내 컴퓨터에서 도는 공개 결정 모델을 쓸 수도 있습니다. 키가 필요 없고 프롬프트가 밖으로 나가지
않습니다([완전히 로컬로](#완전히-로컬로)).

[English README](README.md)

```text
$ token-saver route "Design a rate limiter for a public API across 12 regions and compare token bucket vs sliding window"
claude-opus-5-6 @ xhigh  (tier: hard)
  task        analysis  (confidence 0.37)
  difficulty  2.70 -> level 3  (confidence 0.75)
  reasoning   0.80   sensitive 0.05
  source      heuristic  0 ms
  why         difficulty 2.70 rounds to level 3 -> hard
              task type analysis confidence 0.37 < 0.5 -> floors and ceilings skipped

$ token-saver route "이 문장을 영어로 번역해줘: 회의는 목요일 오후 3시로 변경되었습니다."
claude-sonnet-5-6 @ high  (tier: simple)
  ...
```

## 왜 만들었나

모델 하나, effort 하나를 모든 요청에 쓰면 "안녕"도 "멀티 리전 결제 시스템 설계"도 똑같이
처리됩니다. 이제 effort는 모든 현행 모델에서 API 파라미터
(`output_config.effort`, `low`부터 `max`까지)로 열려 있으니, "충분히 싼 설정"은 모델과 사고
깊이라는 두 축의 선택이 되었습니다.

이 선택을 LLM 분류기로 하면 프롬프트마다 모델 호출이 한 번 더 듭니다. Jev는 이런 결정을 위해
만들어진 모델입니다. 텍스트를 생성하지 않고 타입이 정해진 질문에 답합니다. 보기별 확률이 있는
선택(choice), 설명된 단계에 대한 점수(score), 예/아니오 확률(noul)을 한 요청에서 돌려줍니다.
LiteLLM의 auto-router 벤치마크에서는 Haiku 4.5 분류기보다 5배 빠르고 비용은 4%, 라벨 일치율은
더 높았습니다([벤더 측 벤치마크](https://docs.litellm.ai/blog/jev-auto-router-benchmark),
프롬프트 80개이므로 참고 수준). 요금은 입력 100만 토큰당 $0.042이고, 보통 길이의 프롬프트 한
번 분류에 0.001센트가 채 안 듭니다.

## 동작 방식

```mermaid
flowchart LR
    P[프롬프트] --> J["Jev 또는 로컬 모델 (System One)<br/>질문 4개, 호출 1번"]
    J --> S["Signals<br/>작업 유형 · 난이도 0-4<br/>깊은 추론 · 민감정보"]
    S --> R["정책 사다리<br/>default.yaml"]
    R --> D["Decision<br/>model + effort + 이유"]
    D -. 선택 .-> C["Claude<br/>output_config.effort"]
    J -. 장애, Jev 키 없음 .-> H[오프라인 휴리스틱]
    H --> S
```

**Jev 호출 한 번에 질문 네 개.** System One 요청 안의 질문들은 병렬로 평가되므로, 네 개를
물어도 지연은 하나 물을 때와 거의 같습니다.

| 질문 | 타입 | 묻는 것 |
|---|---|---|
| `task_type` | choice | chitchat · factual · rewrite · coding · analysis · creative · agentic |
| `difficulty` | score | "trivial"부터 "expert"까지 *상황으로 설명한* 5단계. 확률 가중 평균이라 2.3 같은 값이 나옵니다 |
| `deep_reasoning` | noul | 신중한 전문가라면 답하기 전에 여러 단계를 생각해야 하는가? |
| `sensitive` | noul | 비밀키나 개인정보가 들어 있는가 (플래그로만 보고하고 라우팅에는 쓰지 않음) |

**조회표가 아니라 사다리.** 난이도 단계가 출발 티어를 정하고, 규칙들이 위아래로 옮깁니다.
발동한 규칙마다 Decision에 이유가 남습니다.

| 단계 | 티어 | 모델 | effort | 용도 |
|---|---|---|---|---|
| 0 | trivial | `claude-haiku-5-5` | high | 한 줄 답, 잡담, 단순 조회 |
| 1 | simple | `claude-sonnet-5-6` | high | 한 단계짜리 작업, 짧은 교정, 작은 코드 조각 |
| 2 | moderate | `claude-sonnet-5-6` | xhigh | 몇 단계의 추론, 설계 판단이 들어가는 중간 크기 코드 |
| 3 | hard | `claude-opus-5-6` | xhigh | 다단계 추론, 컴포넌트를 넘나드는 디버깅, 실제 트레이드오프 |
| 4 | expert | `claude-fable-5-2` | xhigh | 연구 수준의 깊이, 큰 설계, 틀리면 비싼 정확성 |

규칙은 이 순서로 적용됩니다.

1. **확신이 낮으면 올립니다.** 난이도 confidence가 0.35 미만이면 한 티어 위로. 싸게 틀리는 것이
   조금 비싸게 맞는 것보다 비쌉니다. 코딩 세션 중간의 프롬프트에서는 너무 자주 발동합니다(한계 참고).
2. **깊은 추론에는 바닥이 있습니다.** 여러 단계의 사고가 필요할 확률이 0.7을 넘으면 `hard`
   아래로는 내려가지 않습니다.
3. **작업 유형별 바닥과 천장**은 작업 유형 confidence가 0.5 이상일 때만 적용됩니다. coding은
   `simple` 이상, analysis는 `moderate` 이상, agentic은 `hard` 이상. chitchat은 `trivial` 이하,
   factual은 `moderate` 이하. 천장은 마지막에 적용되므로 항상 이깁니다.

위 내용은 전부 [`src/token_saver/policies/default.yaml`](src/token_saver/policies/default.yaml)에
있습니다. 복사해서 고친 뒤 `--policy`나 `Policy.load()`로 넘기면 되고, 오타는 즉시 오류로 잡힙니다.

**장애 시에는 열린 쪽으로 실패합니다.** Jev에 닿지 않거나, 레이트 리밋에 걸리거나, 키가 없으면
오프라인 휴리스틱(단어 수, 코드 표식, 영어·한국어 키워드 목록)이 같은 네 질문에 답하고, Decision에
폴백이 일어났다는 사실이 기록됩니다. `route`와 `run`은 이유를 출력하고, `bench`는 폴백 횟수를 세어
경고합니다. `--strict`를 주면 대신 오류를 냅니다.

## 빠른 시작

```bash
pip install git+https://github.com/minBuild/token-saver.git
export TYPESAFE_API_KEY=...      # https://console.typesafe.ai/keys  (없으면 휴리스틱으로 라우팅)

token-saver route "이 문단을 한 문장으로 요약해줘: ..."
token-saver route - < prompt.txt --json
token-saver policy
```

프롬프트를 *실행*까지 맡기려면 선택 의존성인 Anthropic SDK를 설치합니다. 답은 stdout으로,
라우팅과 사용량 메모는 stderr로 나가므로 파이프에 그대로 물릴 수 있습니다.

```bash
pip install "token-saver[claude] @ git+https://github.com/minBuild/token-saver.git"
export ANTHROPIC_API_KEY=...

token-saver run "낙관적 잠금과 비관적 잠금의 차이를 설명해줘"
# [token-saver] claude-sonnet-5-6 @ xhigh  (tier: moderate, classifier: jev)
# ...답이 스트리밍으로 출력...
# [token-saver] answered by claude-sonnet-5-6  in 231 / out 612 tokens  cost $0.0066
```

### 완전히 로컬로

System One API로 답하는 서버라면 어떤 것이든 판단을 맡길 수 있습니다. [Ollama](https://ollama.com)
0.40.4 이상과 `clef-flash` 모델(10.6GB)을 쓰는 예입니다.

```bash
ollama pull clef-flash
token-saver route "이 문단을 한 문장으로 요약해줘: ..." \
  --classifier system-one --base-url http://localhost:11434 --model clef-flash
```

- API 키가 필요 없습니다. `TYPESAFE_API_KEY`가 설정돼 있어도 이 서버로는 보내지 않습니다.
- 판단할 때 프롬프트는 `--base-url`로만 갑니다. `run`은 답을 받으려고 Claude에도 보냅니다.
- 두 옵션 대신 `TYPESAFE_BASE_URL`과 `TYPESAFE_DEFAULT_MODEL`을 써도 됩니다. 둘 다 필수라서, 하나를
  빠뜨리면 TypeSafe로 요청이 가는 대신 오류가 납니다.
- 결과는 모델 이름으로 표시되고 `bench`에서 비용은 0입니다. 유료로 호스팅된 모델이라면
  `--classifier-price`로 단가를 넣습니다.
- RTX 4070 12GB에서는 모델의 39%가 CPU에서 돌았습니다. 첫 호출은 모델을 올리느라 63초, 그 뒤로는 약
  0.3초가 걸렸습니다. 그래서 이 분류기의 제한 시간은 120초입니다.

라이브러리로 쓸 때:

```python
from token_saver import route

decision = route("Translate to Korean: the meeting moved to Thursday 3 pm")
decision.model, decision.effort, decision.tier   # ('claude-sonnet-5-6', 'high', 'simple')
decision.reasons                                  # ('difficulty 1.10 rounds to level 1 -> simple',)
decision.signals.task_type_probabilities          # {'rewrite': 0.91, 'factual': 0.04, ...}
```

```python
from token_saver import Policy, Router
from token_saver.classifiers import JevClassifier
from token_saver.executor import ClaudeExecutor

router = Router(JevClassifier(model="jev-1.13.0"), Policy.load("my-policy.yaml"))
decision = router.route(prompt)

result = ClaudeExecutor(system="짧게 답해.").run(prompt, decision, on_text=print)
result.model, result.input_tokens, result.output_tokens, result.cost_usd
```

`ClaudeExecutor`는 Decision의 `output_config.effort`를 그대로 보내고, thinking은 API 기본값
(adaptive)으로 두며, 지원 모델에서는 서버 측 fallback을 켜서 안전 거절이 나면 같은 호출 안에서
대체 모델로 재시도합니다. 실제로 답한 모델은 `result.model`로 알 수 있습니다.

## 벤치마크

[`bench/prompts.jsonl`](bench/prompts.jsonl)에는 라벨링된 프롬프트 50개가 티어별 10개씩 있습니다.
영어가 32개, 한국어가 18개입니다. 라벨은 만든 사람이 직접 붙였고 다른 사람이 확인하지 않았습니다.
`token-saver bench`는 전부 라우팅해서 고른 티어를 라벨과 비교하고, "전부 한 설정으로 보냈을 때"를
기준선으로 비용을 계산합니다.

```bash
token-saver bench --classifier heuristic --markdown --out bench/results/heuristic.md
token-saver bench --classifier system-one --base-url http://localhost:11434 --model clef-flash
token-saver bench --classifier jev --fixtures bench/fixtures/jev.json --record --markdown --out bench/results/jev.md
token-saver bench --classifier fixture --fixtures bench/fixtures/clef-flash.json   # 재생, 네트워크 없음
```

### 실측: 라벨과 같은 티어를 고르는가

휴리스틱은 제품이 아니라 오프라인 폴백입니다. Clef-flash는 Jev와 같은 System One 질문에 답하는 공개
결정 모델이고, RTX 4070 12GB에서 Ollama로 로컬 실행했습니다
([휴리스틱 리포트](bench/results/heuristic.md), [clef-flash 리포트](bench/results/clef-flash.md),
[clef-flash 원답](bench/fixtures/clef-flash.json)).

| 지표 | 휴리스틱 | clef-flash, 로컬 |
|---|---|---|
| 티어 정확 일치 | 48% (24/50) | 82% (41/50) |
| 한 티어 이내 | 88% (44/50) | 98% (49/50) |
| 라벨보다 낮게 보냄 | 24 | 3 |
| 라벨보다 높게 보냄 | 2 | 6 |
| 정확 일치, 영어 프롬프트 | 15/32 | 25/32 |
| 정확 일치, 한국어 프롬프트 | 9/18 | 16/18 |
| 판단 한 번에 걸린 시간(중앙값) | 1ms 미만 | 307ms |

프롬프트가 50개라 82%의 95% 구간은 69~90%입니다. 세 번 돌린 답이 모두 같았으므로 더 돌려도 이 구간은
좁아지지 않습니다. Jev 자체는 아직 재지 못했습니다. TypeSafe가 2026년 9월 말 신규 가입을 일시 중단해
이 저장소는 키 없이 만들어졌습니다.

### 추정: 얼마나 아낄 수 있는가

아래는 실측이 아니라 추정입니다. 완벽한 라우팅은 모든 프롬프트를 라벨대로 보낸 경우입니다.

| 라우팅한 쪽 | 추정 비용 | 전부 `claude-opus-5-6`으로 보낼 때 대비 절감 |
|---|---|---|
| 완벽한 라우팅 | $0.65 | 19.2% |
| clef-flash | $0.68 | 16.3% |
| 휴리스틱 | $0.39 | 51.2% |

휴리스틱의 51%는 기대할 수 있는 절감이 아닙니다. 50개 중 24개를 라벨보다 싼 티어로 보냈고, 추정은 답이
나빠진 값을 계산하지 않습니다. 완벽한 라우팅보다 큰 절감률은 프롬프트를 너무 낮게 보냈다는 뜻이고,
이제 `bench`가 그럴 때 경고를 출력합니다. 라벨을 전부 따라도 19.2%만 줄어드는 이유는 expert 티어의
토큰 단가가 기준선의 2배이기 때문입니다.

이 페이지의 이전 버전은 49%를 결과로 적었습니다. 이전 사다리에서 휴리스틱이 낸 값입니다. 그 사다리는
`--policy claude-5-5`로 계속 쓸 수 있고, 전부 `claude-opus-5-5`로 보낼 때와 비교하면 완벽한 라우팅은
9.1%, clef-flash는 6.3%를 줄입니다.

추정이 다루는 것과 다루지 않는 것: [`pricing.py`](src/token_saver/pricing.py)에 날짜와 함께
적힌 정가에, 대략적인 입력 토큰 수와 요청당 800 출력 토큰 가정을 곱합니다. 캐시된 토큰은 입력
가격으로 계산하고 thinking 토큰은 모델링하지 않으므로, 토큰 단가 쪽은 상한이고 effort 쪽은 추정
자체를 하지 않습니다. `token-saver run`은 API 응답의 실제 사용량을 보고합니다.

### 실제 세션의 프롬프트는 다른 문제입니다

위의 50개는 그 문장만으로 뜻이 통합니다. 코딩 세션 중간에 입력한 말은 그렇지 않을 때가 많습니다("이어서
해줘"). 그 차이를 보려고, 만든 사람이 2026년 10월 31일부터 12월 28일까지 Claude Code에 입력한 프롬프트
1,335개를 본인 PC에서 라우팅해 각 요청이 실제로 쓴 양(정가 환산)과 비교했습니다. 순위 상관이 1이면
라우팅이 비용 순서를 정확히 맞힌 것이고, 0이면 비용에 대해 아무것도 말해 주지 못한 것입니다.

| 라우팅한 쪽 | 실제 비용과의 순위 상관 (95% 구간) |
|---|---|
| 휴리스틱 티어 | 0.16 (0.11~0.22) |
| clef-flash 티어, 기본 규칙 | 0.10 (0.05~0.15) |
| clef-flash 난이도 점수, 규칙 적용 전 | 0.23 (0.18~0.29) |
| 같은 점수, 질문에 대화 끝부분을 함께 넣음 | 0.31 (0.26~0.36) |

- 넷 다 약합니다. Claude가 라벨링한 표본 99개 중 41개는 앞 대화 없이는 난이도를 판단할 수 없었습니다.
- 정가 환산 비용의 71%는 대화를 읽고 캐시하는 데, 29%는 출력에 들었습니다. 더 싼 모델도 같은 대화를
  읽어야 하므로, 티어만으로는 모델을 바꿨을 때 얼마가 줄지 알 수 없습니다.
- 낮은 확신 규칙은 이런 프롬프트에서 오히려 방해가 됩니다. 한계를 보세요.

## 설계 메모

- **confidence는 두 번째 결정 축입니다.** Jev는 확률 분포를 돌려주고 `confidence`는 그 분포가
  얼마나 뾰족한지를 요약합니다. 정책은 이를 두 번 씁니다. 난이도 confidence가 낮으면 올리고,
  작업 유형 confidence가 낮으면 유형별 바닥·천장을 끕니다. TypeSafe의
  [confidence-gated routing](https://docs.typesafe.ai/patterns/confidence-routing) 패턴을 따랐습니다.
- **단계는 정도가 아니라 상황으로 씁니다.** score 질문은 각 단계 설명을 독립적으로 대조하므로
  "조금 어려움"보다 "Hard: 다단계 추론, 컴포넌트를 넘나드는 디버깅, 실제 트레이드오프"가 잘 맞습니다.
- **정책은 데이터입니다.** 모델, effort, 임계값, 바닥·천장은 YAML이고 코드는 티어가 순서를 갖는다는
  것만 압니다. `--policy`에는 파일이나 내장 정책 이름을 넣습니다. 임계값을 튜닝한 뒤에는 `jev-latest`
  대신 `jev-1.13.0`처럼 버전을 고정하세요. 별칭은 움직입니다.
- **비용은 정직하거나 없습니다.** 모르는 모델은 추측값 대신 가격 없음으로 처리합니다.
- **테스트는 네트워크를 전혀 쓰지 않습니다.** Jev는 실제 SDK 클라이언트에 `httpx2.MockTransport`를
  꽂아 검증하고, Claude는 가짜 클라이언트로 검증합니다.

## 한계

- Jev의 주 학습 언어는 영어이고 CJK는 정확도가 낮습니다. 그래서 50개 중 18개를 한국어로 두었습니다.
  Jev의 한국어 라우팅을 믿기 전에 실제 수치를 먼저 기록하세요. clef-flash는 18개 중 16개를 맞혔습니다.
- 낮은 확신 규칙은 그 문장만으로 뜻이 통하는 프롬프트에 맞고, 세션 중간의 프롬프트에는 맞지 않습니다.
  세션 프롬프트 1,335개 중 49%에서 발동했지만 라벨링된 50개에서는 2개뿐이었습니다. 규칙을 끄면 세션
  프롬프트의 뒤쪽 절반에서 실제 비용과의 상관이 0.07에서 0.25로 올랐습니다. 대신 라벨링된 세트에서는
  정확 일치가 41개에서 39개로 줄고, 라벨보다 낮게 보낸 것이 2개 늘었습니다. 그래서 기본값은 규칙을
  유지합니다. 세션 프롬프트를 라우팅한다면 `low_confidence`를 뺀 정책 파일을 써 보세요. 같은 데이터에서
  찾은 문제라, 제대로 확인하려면 2026년 12월 29일 이후에 입력한 프롬프트가 필요합니다.
- 라벨을 붙인 사람과 모델이 대조하는 단계 설명을 쓴 사람이 같습니다. 다른 사람이 붙인 라벨과는 일치율이
  더 낮을 수 있습니다.
- Jev를 쓰면 프롬프트가 분류를 위해 TypeSafe로 전송됩니다. 제3자와 공유할 수 없는 텍스트는
  라우팅하지 말거나 로컬 모델로 분류하세요. `sensitive` 플래그는 로깅용 힌트이지 방어막이 아닙니다.
- 답할 수 *있는* 가장 싼 티어가 *완료된 작업당* 가장 싼 것은 아닙니다. 더 새로운 모델의 낮은
  effort가 더 작은 모델의 높은 effort보다 나을 때가 있고, 재시도가 필요한 싼 답은 싸지 않습니다.
  추정을 믿기 전에 `run`으로 실제 트래픽에서 측정하세요.
- 가격, 모델 ID, effort의 의미는 바뀝니다. 가격표에는 날짜가 있고 정책은 직접 고치는 것입니다.

## 개발

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests && ruff format --check src tests && mypy && pytest
```

```text
src/token_saver/
  signals.py          질문 네 개와 Signals 데이터클래스
  confidence.py       TypeSafe의 confidence 공식 (휴리스틱과 테스트용)
  classifiers/        jev.py, system_one.py (실호출), heuristic.py (오프라인), fixture.py (기록·재생)
  policy.py           사다리, 규칙, YAML 로더
  policies/           default.yaml, claude-5-5.yaml (이전 사다리)
  router.py           분류기 + 정책 + 폴백
  pricing.py          정가표와 비용 추정
  executor.py         Decision대로 Claude 실행
  bench.py, cli.py
bench/prompts.jsonl   라벨링된 프롬프트 50개
bench/fixtures/       재생용으로 기록한 결정 모델의 답
tests/                테스트 138개, 전부 오프라인
```

## 로드맵

- Jev 결과 기록과 결정 모델별 임계값 튜닝
- 2026년 12월 29일 이후에 입력한 세션 프롬프트로 낮은 확신 규칙 확인
- 마지막 프롬프트만이 아니라 대화 끝부분도 분류기에 전달
- 비동기 라우터와 일괄 분류
- 프롬프트마다 `/model`과 `/effort`를 제안하는 Claude Code 훅
- 투명하게 라우팅하는 OpenAI 호환 프록시 모드

## 라이선스

MIT
