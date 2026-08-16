# contact_creator

YouTube에서 채널을 검색·필터하고, 협업 메일을 작성·발송하는 CLI + 웹 GUI입니다.

## 개인 사용자

**혼자 PC에서 쓰는 경우 → [`사용법.md`](사용법.md) 를 보세요.**

Windows: `설치.bat` → `.env`에 키 입력 → `Gmail인증.bat` → `시작_GUI.bat`  
Mac/Linux: `./설치.sh` → `.env` 편집 → `./scripts/gmail-auth.sh` → `./시작_GUI.sh`

다른 사람에게 zip으로 넘길 때 → [`배포가이드.md`](배포가이드.md)

## 기능

1. **검색** — YouTube Data API로 채널 검색
2. **콘텐츠 키워드 검색** — 최근 N개월·조회수 M 이상·제목/설명 키워드 매칭 영상과 유튜버
3. **영상 요약** — Gemini로 선택한 YouTube 콘텐츠 내용 요약
4. **필터** — 구독자 수, 영상 수, 국가, 포함/제외 키워드, 이메일 유무
5. **이메일 추출** — 채널 설명/브랜딩 텍스트에서 주소 파싱
6. **발송** — Jinja 템플릿으로 개인화된 메일 작성 (기본값: dry-run)
7. **Gmail + Mailsuite** — Gmail Draft 생성 후 Chrome Mailsuite로 추적/예약 발송
8. **크리에이터 현황** — 발송 레코드 삭제, 참여 거부, Notion DB 동기화

## 준비물

- Python 3.11+
- [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) API 키
- (영상 요약 시) [Gemini API 키](https://aistudio.google.com/apikey) — YouTube 키와 **별개**
- (SMTP 발송 시) SMTP 계정 — Gmail이면 [앱 비밀번호](https://myaccount.google.com/apppasswords) 권장
- (Mailsuite 경로) Gmail API OAuth Desktop 클라이언트 + Chrome Mailsuite 확장
- (Notion 동기화) Notion Internal Integration 토큰 + 대상 페이지 Connections

## 웹 GUI (Streamlit)

개인 사용은 위의 `시작_GUI.bat` / `시작_GUI.sh` 를 권장합니다. 개발용 수동 실행:

```bash
source .venv/bin/activate
pip install -e .
streamlit run app.py
```

브라우저에서 열리면 사이드바 메뉴로 이동합니다.

1. **콘텐츠 검색** — 키워드 검색 → 영상 선택 → Gemini 요약 → 메일 작성하기  
2. **메일 작성/발송** — 채널명/URL로 크리에이터 직접 검색·선택 → 수신 메일·내용 입력 → 다듬기 → **Gmail+Mailsuite 발송**  
3. **크리에이터 현황** — 발송 목록 조회/삭제 · 참여 거부 · Notion 동기화 · 추가 메일 작성

`.env`(YouTube/Gemini/Gmail OAuth/Notion)가 필요합니다. SMTP 직접 발송은 현재 비활성화되어 있습니다.

### 팀 공유 (최소안)

소수 인원이 **같은 Streamlit 인스턴스**를 쓰는 구성입니다.

1. **서버/공용 PC 1대**에서 `streamlit run app.py --server.address 0.0.0.0 --server.port 8501`
2. `.env`에 **공용** API 키·Gmail OAuth·Notion 토큰을 두고, 팀용 비밀번호를 설정:

```bash
GUI_PASSWORD=팀에서_정한_비밀번호
```

3. `data/creators.csv` · `data/creator_mails.csv` 는 서버 디스크의 **단일 공유 데이터**입니다.  
   CSV 쓰기 시 `data/creators.lock` 으로 동시 저장을 직렬화합니다.
4. 각자 로컬에서 GUI를 띄우지 말고, **같은 URL**로 접속하세요. (각자 띄우면 CSV가 갈라집니다.)
5. MailSuite Chrome 자동화는 여전히 **발송 담당 PC**에서만 가능합니다. 원격 GUI는 Draft 생성 + 수동 예약이 기본입니다.

비밀번호를 비우면(`GUI_PASSWORD=`) 로그인 화면 없이 바로 들어갑니다(로컬 개발).

### Notion 동기화

1. [My Integrations](https://www.notion.so/my-integrations)에서 Internal Integration 생성 후 토큰을 `.env`의 `NOTION_TOKEN`에 설정  
2. 대상 페이지에서 **Connections**로 해당 Integration 연결  
3. GUI의 **Notion에 동기화** 또는 `contact-creator sync-notion`  
4. 기본 페이지 ID: `NOTION_CREATORS_PAGE_ID=3b287a630d45808d8d87d452bd0fa6b9`  
   (페이지 하위에 `크리에이터 발송 현황 (Contact Creator)` DB를 찾거나 생성)

## 설치

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
# Mailsuite Chrome 자동화까지 쓰면:
pip install -e ".[dev,mailsuite]" && playwright install chrome
cp .env.example .env
# .env에 YOUTUBE_API_KEY 등 입력
```

## Gmail Draft + Mailsuite 예약

Mailsuite는 공개 예약 API가 없어, **Gmail 초안 생성(API) + Chrome 확장 UI 자동화**로 연동합니다.
실제 발송·추적은 Mailsuite가 수행하며, 예약 메일은 Gmail의 **Mailsuite scheduled** 탭에 쌓입니다.

### 예약 시각 규칙 (`Asia/Seoul`)

| 현재 시각 | 동작 |
|-----------|------|
| 평일 15:00 이후 | 다음날 09:00 (토/일이면 월요일 09:00) |
| 주말 | 가장 가까운 월요일 09:00 |
| 평일 09:00 이전 | 오늘 09:00 |
| 평일 09:00~15:00 | 즉시 추적 발송 (예약 없음) |

### 설정

1. Google Cloud에서 **Gmail API** 활성화 후 OAuth **Desktop** 클라이언트 JSON 다운로드  
2. `credentials/gmail_client_secret.json` 으로 저장  
3. 인증:

```bash
contact-creator gmail-auth
```

4. MailSuite가 설치된 **평소 Chrome 프로필**을 디버깅 포트로 실행:

```bash
# 권장: 스크립트 사용 (기본이 일반 Chrome 프로필)
./scripts/start-chrome-debug.sh          # Mac/Linux
Chrome디버그.bat                          # Windows

# 또는 직접 (예시: Linux)
google-chrome --remote-debugging-port=9222 \
  --user-data-dir="$HOME/.config/google-chrome"
```

기존 Chrome 창을 모두 종료한 뒤 실행하세요. 열린 창에 MailSuite 아이콘이 보여야 합니다.

### 사용

```bash
# 예약 시각만 미리보기
contact-creator schedule-preview
contact-creator schedule-preview --when 2026-08-07T16:00:00

# 제목/본문을 바로 Gmail Draft + Mailsuite로
contact-creator push-gmail \
  --to creator@example.com \
  --subject "협업 제안" \
  --body-file output/draft.txt

# Draft만 만들고 수동으로 Mailsuite 예약
contact-creator push-gmail --to ... --subject ... --body ... --draft-only

# compose 흐름에서 Mailsuite 경로 사용
contact-creator compose ... --via mailsuite --real -y
```

자동화에 실패하면 Draft URL과 수동 예약 가이드(날짜/시간)를 출력합니다.
### 1) 채널 검색

```bash
contact-creator search \
  -q "뷰티 리뷰" \
  -n 30 \
  --min-subs 5000 \
  --max-subs 200000 \
  --countries KR \
  --include "비즈니스,협업,문의" \
  --region KR \
  --lang ko \
  -o output/channels.csv
```

결과 CSV에는 채널명, URL, 구독자, 추출된 이메일이 저장됩니다.

### 1-b) 콘텐츠 키워드 검색 (최근 N개월/N일 · 조회수 M 이상)

영상 제목/설명(자세히 보기)에 키워드가 있고, 최근 N개월(또는 N일) 내 업로드 · 조회수 M 이상인
콘텐츠와 그 유튜버를 함께 찾습니다. **기존 채널 필터는 그대로 적용**됩니다.

```bash
contact-creator search-content \
  -k "에어프라이어" \
  --days 14 \
  --min-views 10000 \
  --max-videos 50 \
  --order viewCount \
  --min-subs 5000 \
  --countries KR \
  --region KR \
  --lang ko
```

- `--days`가 있으면 `--months`보다 우선합니다.
- `--source popular`: 키워드 검색 대신 지역 **인기(mostPopular)** 차트에서 후보를 가져온 뒤, 키워드·기간·조회수로 필터합니다. YouTube 앱의 ‘인기 급상승’과 동일하진 않습니다.
- 기본 저장 파일명: `output/{timestamp}_{키워드}_days{N|NA}_months{N}_content.csv`  
  예: `output/20260803_130615_스파이더맨_days3_months3_content.csv`  
  채널용: 같은 stem + `_channels.csv`
- `-o` / `--channels-output`으로 경로를 직접 지정하면 그 경로를 사용합니다.
- 콘솔: 채널별로 매칭 영상 제목·조회수·게시일·**영상 링크** 출력

여러 키워드는 콤마로 구분합니다. 기본은 **하나라도 포함**이면 통과, `--all-keywords`면 전부 포함이어야 합니다.

### 1-c) Gemini 영상 요약

`search-content` 결과에서 영상을 고른 뒤 Gemini로 내용을 요약합니다.

```bash
# 1) 목록에서 인덱스 확인
contact-creator list-content -i output/20260803_130745_스파이더맨_days3_months3_content.csv

# 2) 선택한 영상 요약
contact-creator summarize \
  -i output/20260803_130745_스파이더맨_days3_months3_content.csv \
  --index 0 \
  -o output/summary_0.txt

# 또는 URL 직접 지정
contact-creator summarize -u "https://www.youtube.com/watch?v=VIDEO_ID"
```

- `.env`에 `GEMINI_API_KEY` 필요 ([AI Studio](https://aistudio.google.com/apikey))
- 기본은 영상 URI 분석, 실패 시 제목/설명 메타데이터로 폴백
- `--metadata-only`면 메타데이터만 사용

### 1-d) 메일 작성 (템플릿 → 검수 → 계정 발송)

1. 제목 템플릿 N개 / 본문 템플릿 M개 중 선택  
2. 공란(`--var`)을 채우거나 수정  
3. Gemini가 문법·문맥 검수 후 **수정 구간을 색으로 표시**  
4. 저장된 발송 계정 중 하나를 골라 발송

```bash
cp accounts.example.yaml accounts.yaml
# accounts.yaml / 비밀번호 환경변수 설정

contact-creator list-templates
contact-creator list-accounts

contact-creator compose \
  -i output/channels.csv \
  --index 0 \
  --subject product_review \
  --body product_pitch \
  --var brand_name=든다 \
  --var product_name="액션합금 제이데커" \
  --var pitch="제품 체험 및 리뷰 협업을 제안드립니다." \
  --var offer="제품 제공 + 가이드 문구" \
  --var deadline="8월 10일" \
  --account main \
  --review \
  --dry-run
```

- 검수 하이라이트 HTML: `output/mail_review_preview.html` (삭제=빨강, 추가=초록)
- `--keep-original`이면 검수 표시만 하고 원문 발송
- `--real --yes`로 실제 발송
- 실제 발송(`status=sent`) 시 크리에이터가 `data/creators.csv`에 생성/갱신되고,
  각 메일 이력은 `data/creator_mails.csv`에 쌓입니다.

```bash
contact-creator list-creators
contact-creator list-creators --email zez4shy@mandnda.io
```

### 2) 메일 미리보기

```bash
contact-creator preview-email \
  -i output/channels.csv \
  --brand "든다" \
  --pitch "신제품 체험단 및 콘텐츠 협업을 제안드립니다." \
  --body-file templates/body.txt.j2 \
  --subject-file templates/subject.txt.j2
```

### 3) 메일 발송 (기본 dry-run)

```bash
# 미리보기만 (실제 발송 안 함)
contact-creator send \
  -i output/channels.csv \
  --brand "든다" \
  --pitch "신제품 체험단 및 콘텐츠 협업을 제안드립니다." \
  --body-file templates/body.txt.j2 \
  --limit 5

# 실제 발송 (확인 프롬프트 있음)
contact-creator send \
  -i output/channels.csv \
  --brand "든다" \
  --pitch "신제품 체험단 및 콘텐츠 협업을 제안드립니다." \
  --real \
  --yes
```

`.env`의 `DRY_RUN=true`가 기본입니다. `--real`을 주거나 `DRY_RUN=false`로 바꿔야 실제 발송됩니다.

## 필터 옵션 요약

| 옵션 | 설명 |
|------|------|
| `-q` / `--query` | 채널 검색어 (`search`) |
| `-k` / `--keyword` | 영상 제목·설명 키워드 (`search-content`) |
| `--months` | 최근 N개월 업로드만 (`search-content`) |
| `--days` | 최근 N일 업로드만 (`--months`보다 우선) |
| `--min-views` | 영상 최소 조회수 M (`search-content`) |
| `--order` | 검색 정렬 (`date`, `viewCount` 등) |
| `--source` | `search`(기본) 또는 `popular`(지역 인기 차트) |
| `--max-videos` | 후보 영상 최대 수집 수 |
| `--min-subs` / `--max-subs` | 구독자 범위 |
| `--min-videos` | 최소 영상 수 |
| `--countries` | `KR,US`처럼 국가 코드 |
| `--include` / `--exclude` | 채널 제목·소개글 키워드 |
| `--require-email` | 이메일이 있는 채널만 (기본 on) |
| `--region` / `--lang` | YouTube 검색 지역·언어 |

## 메일 템플릿 변수

`templates/*.j2`에서 사용 가능:

- `channel_title`, `channel_url`, `subscriber_count`
- `brand_name`, `pitch`
- `sender_name`, `sender_email`

## 주의사항

- 채널 소개글에 공개된 비즈니스 문의 메일만 추출합니다. 비공개 연락처는 가져올 수 없습니다.
- YouTube API 일일 할당량(quota)이 있습니다. 검색·채널 조회마다 비용이 듭니다.
- 대량 스팸 발송은 금지입니다. 관련 법·플랫폼 정책을 지키고, dry-run으로 내용을 확인한 뒤 소량부터 보내세요.
- 발송 로그는 `output/send_log.csv`에 쌓입니다.

## 테스트

```bash
pytest
```

## 프로젝트 구조

```
src/contact_creator/
  cli.py               # search / search-content / list-content / summarize / compose ...
  youtube_client.py    # YouTube Data API (채널·영상)
  summarizer.py        # Gemini 영상 요약
  template_catalog.py  # 메일 제목/본문 템플릿
  accounts.py          # 다중 SMTP 계정
  review.py            # Gemini 메일 검수
  diff_utils.py        # 수정 구간 하이라이트
  filters.py           # 채널·콘텐츠 조건 필터
  email_extractor.py   # 이메일 파싱
  mailer.py            # SMTP + CSV I/O
  naming.py            # 검색 결과 파일명
  config.py            # .env 설정
templates/             # 메일 제목/본문 템플릿 + catalog.yaml
accounts.example.yaml  # 발송 계정 예시
```
