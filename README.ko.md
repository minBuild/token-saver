# token-saver

[![ci](https://github.com/minBuild/token-saver/actions/workflows/ci.yml/badge.svg)](https://github.com/minBuild/token-saver/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

token-saver는 모델 라우팅 정책이 **아낄 것이라고 추정한 값**과, 실제로 답을 받아 **잰 값**을 견주는 측정
도구입니다. 실행하기 전에 정책의 비용을 추정하고, 모든 요청을 한 모델로 보내는 단순한 정책과 나란히
Claude에서 실행해, 비용을 재고 어느 모델의 답인지 모르게 품질을 비교합니다.

[English README](README.md)

## 지금까지 재 본 결과

모든 정책을 "전부 Opus 5.6 xhigh로 보내기"와 비교했습니다. 문장은 한 번 묻고 끝나는 요청이고, 절감은 정가로
환산한 값입니다.

| 정책 | 문장 50개: 추정 | 문장 50개: 실측 | 새 문장 29개: 추정 | 새 문장 29개: 실측 | 분명히 나빠진 답 |
|---|---|---|---|---|---|
| 난이도로 라우팅, 최고 Opus 5.6 | 36.4% | **6.2%** | 32.1% | **3.4%** | 50개 중 1, 29개 중 1 |
| 전부 Sonnet 5.6 high | 50.0% | **54.4%** | 50.0% | **55.3%** | 50개 중 5, 29개 중 3 |
| 싼 사다리: 가장 쉬운 것과 어려운 것만 빼고 Sonnet 5.6 | | 실행 안 함 | 51.1% | **34.7%** | 29개 중 3 |

추정은 모든 답을 출력 800토큰으로 잡은 값입니다. "분명히 나빠진 답"은 어느 모델의 답인지 모르는 판정
모델(Opus 5.6)이 순서를 바꿔 두 번 물어도 모두 Opus의 답을 고른 경우입니다.

- 난이도 라우팅은 6.2%와 3.4%를 아꼈습니다. 중간 모델 하나로 전부 처리하면 두 번 다 약 55%를 아꼈습니다.
  중간 모델의 답이 분명히 나빠진 것은 첫 실행에서 expert 5개, 두 번째 실행에서 expert 2개와 hard 1개입니다.
- 싼 사다리는 실행 전에 적어 둔 시험을 통과하지 못했습니다. expert가 아닌 문장에서 분명히 나빠진 답을 1개까지
  허용했는데, Opus의 판정으로 2개였습니다. 두 번째 판정 모델인 Sonnet의 판정으로는 1개였습니다.
- 첫 실행에서 잰 답 길이로 계산하면, 기본 사다리는 전부 Opus 5.6으로 보내는 것보다 45% 비쌀 것으로
  추정됩니다. expert를 Fable 5.2로 보내기 때문입니다. Fable의 답이 Opus만큼 길다고 본 값이고, 이 사다리는
  아직 실행하지 않았습니다.
- 이 페이지의 이전 버전에는 49%라고 적혀 있었습니다. 더 오래된 사다리와 오프라인 휴리스틱으로 낸 추정이었고,
  처음으로 실제 실행한 사다리의 절감은 6.2%였습니다.

구간, 난이도별 결과, 한계는 [자세한 결과](#자세한-결과)에 있습니다.

## 어디에 쓰나

- **돈을 쓰기 전에 정책을 추정합니다.** `token-saver bench`는 라벨이 붙은 문장으로 어떤 정책 파일이든 비용을
  계산해 한 모델만 쓰는 기준선과 비교합니다. 답 길이는 모두 같게도, 티어마다 다르게도 넣을 수 있습니다.
- **추정을 실제 실행과 견줍니다.** `bench/measure.py`는 Claude에서 답을 받고, 각 답을 기준선의 답과 비교하게
  합니다. 어느 모델의 답인지 알리지 않고, 순서를 바꿔 두 번 묻습니다.
- **단순한 정책도 똑같이 비교합니다.** "전부 한 모델로"도 하나의 정책입니다. 같은 표에서 추정 절감, 95% 구간이
  붙은 실측 절감, 나빠진 답의 수를 똑같이 받습니다.

### 내 정책 비교하기

```bash
git clone https://github.com/minBuild/token-saver.git && cd token-saver
pip install -e .

# 1. 추정. Claude를 부르지 않습니다.
token-saver bench --policy my-policy.yaml --classifier heuristic

# 2. 실행 계획. 첫 번째 --plain 정책이 기준선입니다.
python bench/measure.py plan runs/mine \
  --plain opus=claude-opus-5-6@xhigh --plain sonnet=claude-sonnet-5-6@high \
  --ladder mine=my-policy.yaml --classifier heuristic

# 3. 실측. claude 명령으로 Claude를 부릅니다.
python bench/measure.py run runs/mine
python bench/measure.py judge runs/mine

# 4. 추정과 실측을 나란히 봅니다.
python bench/measure.py report runs/mine
```

`plan`은 호출이 몇 번 필요한지 알려 줍니다. `run`과 `judge`는 Claude Code에 로그인된 계정을 씁니다. 구독이면
사용 한도가 줄고, API 키면 돈이 듭니다. 호출이 하나라도 실패하면 멈추고, 다시 실행하면 멈춘 곳부터 이어 갑니다.

위 두 실행의 숫자는 답의 글을 뺀 채로 [`bench/results`](bench/results)에 있어서, Claude를 부르지 않고도 표를 다시
계산할 수 있습니다.

```bash
python bench/measure.py report bench/results/measured-2026-12-29
python bench/measure.py report bench/results/measured-2026-12-29-new
```

두 실행은 이전 스크립트로 했습니다. `measure.py`는 그것을 정리해 다시 쓴 것이고, 기록된 숫자에서 같은 결과를
냅니다. `run`과 `judge`는 Claude를 흉내 낸 대역으로만 시험했고, 실제 호출로는 아직 돌려 보지 않았습니다.

## 정책이 결정하는 방식

정책은 시험할 대상입니다. 프롬프트마다 모델과 effort의 짝을 하나 고릅니다. effort는 모든 현행 모델에서 API
파라미터(`output_config.effort`, `low`부터 `max`까지)이므로, 어느 모델을 쓸지와 얼마나 깊이 생각하게 할지를 함께
고릅니다.

내장 정책은 프롬프트를 판단하는 데서 시작합니다. 판단을 LLM 분류기로 하면 프롬프트마다 모델 호출이 한 번 더
듭니다. System One 결정 모델은 이런 결정을 위해 만들어졌습니다. 텍스트를 생성하지 않고 타입이 정해진 질문에
답합니다. 보기별 확률이 있는 선택(choice), 설명된 단계에 대한 점수(score), 예/아니오 확률(noul)을 한 요청에서
돌려줍니다. 여기서는 두 가지를 쓸 수 있습니다.

- **Clef-flash**: Cloudflare가 가중치를 공개한 모델이고 내 컴퓨터에서 돕니다([완전히 로컬로](#완전히-로컬로)).
  키가 필요 없고, 호출마다 드는 비용이 없고, 판단할 때 프롬프트가 밖으로 나가지 않습니다. 아래의 분류 결과와
  라우팅 실측은 이 모델로 했습니다.
- **[Jev](https://docs.typesafe.ai)**: TypeSafe가 호스팅하는 모델입니다. API 키가 필요하고 프롬프트가
  TypeSafe로 전송됩니다. 요금은 입력 100만 토큰당 $0.042이고, 벤치마크에 든 문장 하나라면 약 $0.00003입니다.
  여기서는 재지 못했습니다. LiteLLM의 auto-router 벤치마크에서는 Haiku 4.5 분류기보다 5배 빠르고 비용은 4%,
  라벨 일치율은 더 높았습니다([벤더 측 벤치마크](https://docs.litellm.ai/blog/jev-auto-router-benchmark),
  프롬프트 80개이므로 참고 수준).

```mermaid
flowchart LR
    P[프롬프트] --> J["내 컴퓨터의 Clef-flash 또는 Jev<br/>질문 4개, 호출 1번"]
    J --> S["Signals<br/>작업 유형 · 난이도 0-4<br/>깊은 추론 · 민감정보"]
    S --> R["정책 사다리<br/>default.yaml"]
    R --> D["Decision<br/>model + effort + 이유"]
    D -. 선택 .-> C["Claude<br/>output_config.effort"]
    J -. 장애, 설정 안 됨 .-> H[오프라인 휴리스틱]
    H --> S
```

**호출 한 번에 질문 네 개.** System One 요청 안의 질문들은 병렬로 평가되므로, 네 개를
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
   조금 비싸게 맞는 것보다 손해라고 보는 규칙입니다. 코딩 세션 중간의 프롬프트에서는 너무 자주 발동합니다
   (한계 참고).
2. **깊은 추론에는 바닥이 있습니다.** 여러 단계의 사고가 필요할 확률이 0.7을 넘으면 `hard`
   아래로는 내려가지 않습니다.
3. **작업 유형별 바닥과 천장**은 작업 유형 confidence가 0.5 이상일 때만 적용됩니다. coding은
   `simple` 이상, analysis는 `moderate` 이상, agentic은 `hard` 이상. chitchat은 `trivial` 이하,
   factual은 `moderate` 이하. 천장은 마지막에 적용되므로 항상 이깁니다.

위 내용은 전부 [`src/token_saver/policies/default.yaml`](src/token_saver/policies/default.yaml)에
있습니다. 복사해서 고친 뒤 `--policy`나 `Policy.load()`로 넘기면 되고, 오타는 즉시 오류로 잡힙니다.

**장애 시에는 열린 쪽으로 실패합니다.** 결정 모델에 닿지 않거나, 레이트 리밋에 걸리거나, 설정돼 있지 않으면
오프라인 휴리스틱(단어 수, 코드 표식, 영어·한국어 키워드 목록)이 같은 네 질문에 답하고, Decision에
폴백이 일어났다는 사실이 기록됩니다. `route`와 `run`은 이유를 출력하고, `bench`는 폴백 횟수를 세어
경고합니다. `--strict`를 주면 대신 오류를 냅니다.

## 문장 하나로 정책 써 보기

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

```bash
pip install git+https://github.com/minBuild/token-saver.git

token-saver route "이 문단을 한 문장으로 요약해줘: ..."
token-saver route - < prompt.txt --json
token-saver policy
```

옵션과 키 없이 쓰면 오프라인 휴리스틱이 판단합니다. 결정 모델에 맡기려면 Clef-flash를 내 컴퓨터에서
돌리거나([완전히 로컬로](#완전히-로컬로)), `TYPESAFE_API_KEY`([TypeSafe 콘솔](https://console.typesafe.ai/keys))를
넣어 Jev를 씁니다.

프롬프트를 *실행*까지 맡기려면 선택 의존성인 Anthropic SDK를 설치합니다. 답은 stdout으로,
라우팅과 사용량 메모는 stderr로 나가므로 파이프에 그대로 물릴 수 있습니다.

```bash
pip install "token-saver[claude] @ git+https://github.com/minBuild/token-saver.git"
export ANTHROPIC_API_KEY=...

token-saver run "Explain the difference between optimistic and pessimistic locking" \
  --classifier system-one --base-url http://localhost:11434 --model clef-flash
# [token-saver] claude-sonnet-5-6 @ xhigh  (tier: moderate, classifier: clef-flash)
# ...답이 스트리밍으로 출력...
# [token-saver] answered by <모델>  in <n> / out <n> tokens  cost $<n>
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
from token_saver.classifiers import SystemOneClassifier
from token_saver.executor import ClaudeExecutor

classifier = SystemOneClassifier(base_url="http://localhost:11434", model="clef-flash")
router = Router(classifier, Policy.load("my-policy.yaml"))
decision = router.route(prompt)

result = ClaudeExecutor(system="짧게 답해.").run(prompt, decision, on_text=print)
result.model, result.input_tokens, result.output_tokens, result.cost_usd
```

`ClaudeExecutor`는 Decision의 `output_config.effort`를 그대로 보내고, thinking은 API 기본값
(adaptive)으로 두며, 지원 모델에서는 서버 측 fallback을 켜서 안전 거절이 나면 같은 호출 안에서
대체 모델로 재시도합니다. 실제로 답한 모델은 `result.model`로 알 수 있습니다.

## 자세한 결과

[`bench/prompts.jsonl`](bench/prompts.jsonl)에는 라벨링된 프롬프트 50개가 티어별 10개씩 있습니다.
영어가 32개, 한국어가 18개입니다. 라벨은 만든 사람이 직접 붙였고 다른 사람이 확인하지 않았습니다.
`token-saver bench`는 전부 라우팅해서 고른 티어를 라벨과 비교하고, "전부 한 설정으로 보냈을 때"를
기준선으로 비용을 계산합니다.

```bash
token-saver bench --classifier heuristic --markdown --out bench/results/heuristic.md
token-saver bench --classifier system-one --base-url http://localhost:11434 --model clef-flash
token-saver bench --classifier jev --fixtures bench/fixtures/jev.json --record --markdown --out bench/results/jev.md
token-saver bench --classifier fixture --fixtures bench/fixtures/clef-flash.json   # 재생, 네트워크 없음
token-saver bench --classifier heuristic --output-tokens measured-2026-12-29       # 티어별 답 길이
```

### 실측: 라벨과 같은 티어를 고르는가

휴리스틱은 오프라인 폴백일 뿐입니다. Clef-flash는 RTX 4070 12GB에서 Ollama로 로컬 실행했습니다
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

2026년 12월 29일에 새 문장 30개도 같은 방법으로 분류했습니다. 티어마다 6개, 한국어 11개이고, 이 문장으로
조정한 것은 없습니다. 문장과 라벨을 모두 모델(Claude Opus 5.6)이 썼고 사람이 확인하지 않아서, 두 세트를
합치지 않았습니다. 새 문장은 이 저장소에 없습니다.

| 티어를 정확히 맞힘 (95% 구간) | 휴리스틱 | clef-flash, 로컬 |
|---|---|---|
| 문장 50개, 만든 사람이 붙인 라벨 | 48% (24/50), 35~61% | 82% (41/50), 69~90% |
| 새 문장 30개, 모델이 붙인 라벨 | 60% (18/30), 42~75% | 70% (21/30), 52~83% |

새 문장에서는 clef-flash가 3개 앞설 뿐이고 구간이 크게 겹칩니다. trivial과 simple 12개는 모두 맞혔지만
moderate는 6개 중 1개만 맞혔고, expert 6개 중 3개를 낮게 봤습니다.

### 실측: 실제로 얼마나 아꼈는가

2026년 12월 29일에 50개 문장의 답을 세 가지 방법으로 한 번씩 실제로 받았습니다. "라우팅"은 clef-flash의
판단을 따르되 Fable을 뺀 사다리를 썼습니다. trivial은 Haiku 5.5 high, simple은 Sonnet 5.6 high,
moderate는 Sonnet 5.6 xhigh, hard와 expert는 Opus 5.6 xhigh입니다. 구독 요금제의 Claude Code로
실행했으므로, 비용은 실제 토큰 수에 정가를 곱한 값이고 낸 돈이 아닙니다.

| | 전부 Opus 5.6 xhigh | 전부 Sonnet 5.6 high | 라우팅 |
|---|---|---|---|
| 정가 환산 비용 | $4.13 | $1.88 | $3.87 |
| Opus 대비 절감 (95% 구간) | | 54.4% (49~59%) | 6.2% (3~11%) |
| 답 하나에 걸린 시간 중앙값 | 18.1초 | 15.6초 | 19.2초 |
| Opus보다 나쁘지 않은 답 | | 50개 중 41개 | Opus로 보내지 않은 29개 중 28개 |

싼 쪽의 답과 Opus의 답은 Opus 5.6(medium)이 어느 모델이 썼는지 모른 채 비교했고, 순서를 바꿔 두 번
물었습니다. "나쁘지 않음"은 두 번 다 비슷하다고 하거나 싼 쪽을 고른 경우, "나쁨"은 두 번 다 Opus를 고른
경우, "갈림"은 한 번만 Opus를 고른 경우입니다.

| 라벨 | 전부 Opus일 때 비용 | 라우팅 절감 | 전부 Sonnet 절감 | Sonnet 대 Opus: 나쁘지 않음 / 갈림 / 나쁨 | 라우팅 대 Opus |
|---|---|---|---|---|---|
| trivial | $0.08 | 87% | 54% | 10 / 0 / 0 | 나쁘지 않음 10 |
| simple | $0.11 | 55% | 55% | 10 / 0 / 0 | 나쁘지 않음 10 |
| moderate | $0.66 | 18% | 51% | 8 / 2 / 0 | 나쁘지 않음 8, Opus로 보냄 2 |
| hard | $0.86 | 1% | 41% | 9 / 1 / 0 | 나쁨 1, Opus로 보냄 9 |
| expert | $2.43 | 0% | 60% | 4 / 1 / 5 | Opus로 보냄 10 |

- 이 사다리로는 라우팅이 거의 아끼지 못했습니다. Opus 비용의 80%가 hard와 expert에서 나왔는데, 그 20개 중
  19개를 그대로 Opus로 보냈습니다. 싼 모델로 옮긴 쉬운 문장은 원래 비용이 적었습니다.
- 중간 모델 하나로 전부 처리하는 쪽이 훨씬 많이 아꼈습니다. expert 10개 중 5개에서 분명히 뒤졌고, 나머지
  40개에서는 분명히 뒤진 것이 없었습니다.
- 그래서 한 번 묻고 끝나는 요청에서는 중간 모델 하나가 넘어야 할 기준입니다. 가장 어려운 요청만 위로 보내는
  사다리가 더 나은지는 재 봐야 하고, 지금까지 만든 것은 새 문장 시험을 통과하지 못했습니다
  ([아래](#실측-새-문장으로-시험한-싼-사다리)).

한계: 답은 부를 때마다 달라지는데 한 번씩만 받았습니다. 판정도 모델이 했고, Opus가 Opus의 답을
비교했습니다. "나쁨"은 틀렸다기보다 덜 완전하다는 뜻일 때가 많습니다. 순서를 바꾸면 판정이 달라진 것은
Sonnet 50쌍 중 8쌍, 라우팅 18쌍 중 0쌍입니다. 문장과 라벨은 만든 사람이 썼고, 시스템 프롬프트는 한 줄,
도구는 없었습니다. Claude Code가 호출마다 붙이는 입력 약 680토큰이 Opus 비용의 약 7%입니다. expert를
Fable 5.2로 보내는 기본 사다리는 실행하지 않았습니다.

### 실측: 새 문장으로 시험한 싼 사다리

첫 실행 결과를 보고 더 싼 사다리를 골랐습니다. trivial은 Haiku 5.5 high, simple·moderate·hard는 Sonnet 5.6
high, expert만 Opus 5.6 xhigh로 보냅니다. 새 문장을 열어 보기 전에 추천할 조건을 적어 두고 시험했습니다.
절감률 구간의 아래 끝이 10%보다 크고, expert가 아닌 문장 중 두 순서 모두 Opus보다 나쁜 답이 1개 이하일
때만 추천한다는 조건입니다. 모든 쌍을 Opus 5.6과 Sonnet 5.6(둘 다 medium)이 각각 비교했습니다.

| 문장 29개 | 전부 Sonnet 5.6 high | 첫 실행의 사다리 | 싼 사다리 |
|---|---|---|---|
| 전부 Opus일 때 대비 절감 (95% 구간) | 55.3% (47~60%) | 3.4% (1~9%) | 34.7% (14~55%) |
| Opus로 보내 답이 같음 | 0 | 16 | 5 |
| Opus의 판정: 나쁘지 않음 / 갈림 / 나쁨 | 23 / 3 / 3 | 12 / 0 / 1 | 18 / 3 / 3 |
| Sonnet의 판정: 나쁘지 않음 / 갈림 / 나쁨 | 26 / 2 / 1 | 13 / 0 / 0 | 21 / 2 / 1 |

**싼 사다리는 확인되지 않았습니다.** 비용 조건은 통과했지만 품질 조건에서 걸렸습니다. Opus의 판정으로는
expert가 아닌 문장 2개의 답이 더 나빴습니다. Haiku로 보낸 trivial 하나와 Sonnet으로 보낸 hard 하나입니다.
Sonnet의 판정으로는 1개였습니다. 전부 Sonnet으로 보내는 것보다 낫다고 하기도 어렵습니다. 비용은
1.46배(1.02~1.84배)였는데, 나쁜 답의 수는 어느 쪽이 판정해도 같았습니다.

- 다시 확인된 것: 첫 사다리는 거의 아끼지 못합니다. 전부 Sonnet으로 보내면 비용이 Opus의 절반이 안 됩니다.
- 그대로 나오지 않은 것: Sonnet이 expert에서만 분명히 뒤진다는 결과입니다. 이번에는 hard 하나에서도 두
  판정이 모두 Opus를 골랐습니다.
- 두 판정의 결론은 36쌍 중 31쌍에서 같았습니다.

한계: 새 문장 30개 중 하나는 Opus 5.6의 안전장치가 답을 거부해 모든 열에서 뺐습니다. 비용은 판정을
시작하기 전에 알고 있었지만, 조건을 적을 때는 몰랐습니다. expert 5개가 Opus 비용의 69%를 차지해 구간이
넓습니다.

### 추정: 얼마나 아낄 수 있는가

`bench`는 Claude를 부르지 않고 사다리의 비용을 계산하지만, 답이 얼마나 길지는 가정해야 합니다. 기본값은
모든 프롬프트에 출력 800토큰입니다. Opus에서 잰 평균은 trivial 111토큰부터 expert 11,817토큰까지였고,
`--output-tokens measured-2026-12-29`를 주면 그 값을 씁니다. 둘 다 전부 `claude-opus-5-6`으로 보낼 때와
비교한 추정입니다. 완벽한 라우팅은 모든 프롬프트를 라벨대로 보낸 경우이고, 음수는 비용이 늘어난다는
뜻입니다.

| 사다리 | 라우팅한 쪽 | 모두 800토큰 | 잰 길이 | 실측 |
|---|---|---|---|---|
| 위에서 실행한 것 | clef-flash | 36.4% | 8.5% | 6.2% |
| 위에서 실행한 것 | 완벽한 라우팅 | 39.3% | 9.1% | |
| 기본 | clef-flash | 16.3% | -45.0% | |
| 기본 | 완벽한 라우팅 | 19.2% | -52.6% | |
| 기본 | 휴리스틱 | 51.2% | 30.9% | |

- 모두 800토큰으로 잡으면 한 줄짜리 답과 시스템 설계의 값이 같아집니다. 그래서 절감이 실제보다 여섯 배
  가까이 커 보였습니다.
- 잰 길이로 계산하면 기본 사다리는 전부 Opus로 보내는 것보다 비쌉니다. 답이 가장 긴 expert를 토큰 단가가
  두 배인 Fable 5.2로 보내기 때문입니다. 가장 어려운 일에 더 강한 모델을 쓰는 사다리이지, 이 문장들에서
  돈을 아끼는 사다리가 아닙니다. Fable의 답 길이가 Opus와 같다고 본 값이고, Fable은 재지 않았습니다.
- 휴리스틱의 수치는 기대할 수 있는 절감이 아닙니다. 50개 중 24개를 라벨보다 싼 티어로 보냈고, 추정은 답이
  나빠진 값을 계산하지 않습니다. 완벽한 라우팅보다 큰 절감률은 프롬프트를 너무 낮게 보냈다는 뜻이고,
  `bench`가 그럴 때 경고를 출력합니다.
- 잰 길이는 같은 50개 문장에서 나왔으므로 8.5%가 6.2%에 가까운 것은 큰 근거가 못 됩니다. 새 문장
  29개에서는 첫 사다리 2.9%, 싼 사다리 29.8%로 추정했고 실측은 3.4%와 34.7%였습니다. 모두 800토큰으로
  잡으면 32.1%와 51.1%입니다.

이 페이지의 이전 버전은 49%를 결과로 적었습니다. 이전 사다리에서 휴리스틱이 낸 추정이고 실행한 적은
없습니다. 처음으로 실행한 사다리의 실측은 6.2%였습니다. 이전 사다리는 `--policy claude-5-5`로 계속 쓸 수
있습니다. 전부 `claude-opus-5-5`로 보낼 때와 비교한 추정은 완벽한 라우팅 9.1%, clef-flash 6.3%이고, 둘 다
모든 답을 800토큰으로 잡은 값입니다.

추정이 다루는 것과 다루지 않는 것: [`pricing.py`](src/token_saver/pricing.py)에 날짜와 함께
적힌 정가에, 대략적인 입력 토큰 수와 가정한 출력 토큰 수를 곱합니다. 캐시된 토큰은 입력 가격으로
계산합니다. 모든 모델과 effort를 같은 답 길이로 계산하므로, effort를 바꿨을 때 비용이 얼마나 달라지는지는
추정하지 않습니다. 잰 길이에는 thinking 토큰이 들어 있습니다. `token-saver run`은 API 응답의 실제 사용량을 보고합니다.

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

- **confidence는 두 번째 결정 축입니다.** 결정 모델은 확률 분포를 돌려주고 `confidence`는 그 분포가
  얼마나 뾰족한지를 요약합니다. 정책은 이를 두 번 씁니다. 난이도 confidence가 낮으면 올리고,
  작업 유형 confidence가 낮으면 유형별 바닥·천장을 끕니다. TypeSafe의
  [confidence-gated routing](https://docs.typesafe.ai/patterns/confidence-routing) 패턴을 따랐습니다.
- **단계는 정도가 아니라 상황으로 씁니다.** score 질문은 각 단계 설명을 독립적으로 대조하므로
  "조금 어려움"보다 "Hard: 다단계 추론, 컴포넌트를 넘나드는 디버깅, 실제 트레이드오프"가 잘 맞습니다.
- **정책은 데이터입니다.** 모델, effort, 임계값, 바닥·천장은 YAML이고 코드는 티어가 순서를 갖는다는
  것만 압니다. `--policy`에는 파일이나 내장 정책 이름을 넣습니다. 임계값을 튜닝한 뒤에는 `jev-latest`
  대신 `jev-1.13.0`처럼 버전을 고정하세요. 별칭은 움직입니다.
- **비용은 정직하거나 없습니다.** 모르는 모델은 추측값 대신 가격 없음으로 처리합니다.
- **테스트는 네트워크를 전혀 쓰지 않습니다.** 결정 모델 분류기 둘은 실제 SDK 클라이언트에
  `httpx2.MockTransport`를 꽂아 검증하고, Claude는 가짜 클라이언트로 검증합니다.

## 한계

- 영어가 아닌 문장도 판단하는지 보려고 50개 중 18개를 한국어로 두었습니다. Clef-flash는 18개 중 16개를
  맞혔습니다. Jev는 여기서 재지 못했으니, Jev의 한국어 라우팅을 믿기 전에 직접 수치를 기록하세요.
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
  추정을 믿기 전에 내 문장으로 정책들을 비교하세요.
- 가격, 모델 ID, effort의 의미는 바뀝니다. 가격표에는 날짜가 있고 정책은 직접 고치는 것입니다.

## 개발

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check src tests bench && ruff format --check src tests bench
mypy && mypy bench/measure.py && pytest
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
bench/measure.py      정책을 나란히 실행: plan, run, judge, report
bench/policies/       실제로 실행한 사다리 두 개
bench/prompts.jsonl   라벨링된 프롬프트 50개
bench/fixtures/       재생용으로 기록한 결정 모델의 답
bench/results/        bench 리포트와 실제 실행의 숫자
tests/                테스트 155개, 전부 오프라인
```

## 로드맵

- 기본 사다리 실행, 그리고 `measure.py`로 처음부터 끝까지 실제 실행
- Jev 결과 기록과 결정 모델별 임계값 튜닝
- 2026년 12월 29일 이후에 입력한 세션 프롬프트로 낮은 확신 규칙 확인
- 사람이 라벨을 확인한 더 많은 문장으로 싼 사다리 다시 시험
- 마지막 프롬프트만이 아니라 대화 끝부분도 분류기에 전달
- 비동기 라우터와 일괄 분류
- 프롬프트마다 `/model`과 `/effort`를 제안하는 Claude Code 훅
- 투명하게 라우팅하는 OpenAI 호환 프록시 모드

## 라이선스

MIT
