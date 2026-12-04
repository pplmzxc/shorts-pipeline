# shorts-pipeline

유튜브 쇼츠 채널 **경제가읽힌다**(@경제가읽힌다)와 **짤방공방**(@짤방공방)을 자동으로 제작·업로드하는 파이프라인입니다.
예약 작업으로 실행되는 세션은 이 문서를 운영 매뉴얼로 따릅니다.

## 1. 준비 (새 세션마다)

ElevenLabs API 키는 비공개 저장소 `pplmzxc/shorts-secrets`의 `elevenlabs_key` 파일에 있습니다. `umask 077; cp /home/claude/shorts-secrets/elevenlabs_key /home/claude/.elevenlabs_key`로 복사해서 씁니다. **값을 출력하거나 이 공개 저장소·로그에 절대 남기지 않습니다.** 키 파일이 있으면 `tools/tts.py`가 자동으로 ElevenLabs(목소리 ChiWoo C, 모델 eleven_multilingual_v2)를 쓰고, 없으면 Supertonic으로 대체합니다.

```bash
git clone --depth 1 https://github.com/pplmzxc/shorts-pipeline /home/claude/shorts-pipeline
bash /home/claude/shorts-pipeline/setup.sh
```

- 영상 렌더링: `python3 tools/render.py episodes/<폴더>/spec.json videos/<파일>.mp4`
- 연합뉴스 기사 본문: `python3 tools/yna.py <기사ID>` (예: AKR20261202147300008)
- 연합뉴스 RSS: `https://www.yna.co.kr/rss/economy.xml`, `market.xml`, `international.xml`
- 지수 시세: `https://m.stock.naver.com/api/index/KOSPI/basic` (KOSDAQ 동일)
- WebSearch는 작년 기사가 섞여 나오므로 날짜를 꼭 확인하고, 수치는 원문(연합뉴스·한국거래소 등)에서 가져옵니다.

## 2. 업로드 (Windsor.ai MCP)

- 커넥터 `youtube`, 액션 `upload_video`
  - 경제가읽힌다 account `144733`
  - 짤방공방 account `144731`
- 영상을 `videos/`에 넣고 커밋·푸시한 뒤 아래 주소로 업로드합니다:
  `https://raw.githubusercontent.com/pplmzxc/shorts-pipeline/main/videos/<파일명>.mp4`
  (푸시 직후엔 반영이 늦을 수 있으니 `curl -sI`로 200 확인 후 업로드)
- `made_for_kids: false`, `privacy_status: public`, `category_id`: 경제가읽힌다 `25`(뉴스), 짤방공방 `24`(엔터테인먼트)
- 업로드 후 `log.md`에 한 줄 추가하고 커밋·푸시 (중복 방지용). 업로드 전에 반드시 `log.md`를 확인해 같은 주제를 다시 올리지 않습니다.

## 2-1. 업로드 한도와 대기열 (2026-12-04부터)

유튜브가 채널마다 하루 업로드 수를 제한합니다 (기록상 하루 6~10개 정도에서 HTTP 400 "업로드 한도 초과"·rate-limited 발생). 그래서:

- **한 번 실행할 때 업로드는 최대 1개.**
- **대기열 먼저**: 실행할 때마다 log.md에서 해당 채널의 `[대기]` 줄을 먼저 확인합니다. 유효기간 안의 대기 영상이 있으면 새로 만들지 않고 **가장 오래된 대기 영상 1개를 다시 업로드**합니다 (영상 파일은 videos/에 있고, 제목·설명은 그 줄과 episodes/ 내용으로 다시 씀).
  - 유효기간: 짤방공방 24시간, 경제 [속보] 6시간, 오늘의 경제 뉴스 1분은 당일 자정까지.
  - 유효기간이 지난 대기 영상은 `[대기]`를 `[폐기: 시간 경과]`로 바꿉니다.
  - 재업로드에 성공하면 `[대기]`를 `[재업로드 완료]`로 바꾸고 링크를 적습니다.
- **업로드가 한도 때문에 실패하면** 다시 시도하지 말고 그 줄 주제 칸 끝에 ` [대기]`를 붙여 기록하고 끝냅니다.
- 대기 영상을 다시 올렸다가 또 한도에 걸리면, 그대로 `[대기]`로 두고 끝냅니다 (새 영상은 만들지 않음).
- **경제 [속보]는 하루(KST) 최대 2개**: log.md에서 오늘 날짜의 [속보] 줄(성공·대기 포함, 폐기 제외)이 이미 2개면 새 속보는 만들지 않습니다.
- 짤방공방은 하루 4번(12:27, 17:27, 20:27, 22:27 KST)만 실행됩니다.

## 3. 채널별 운영 규칙

### 경제가읽힌다 (navy 레이아웃, `"channel": "econ"`)
- **매일 18:00 KST 경제 뉴스 1분**: 그날 경제 뉴스 3가지, 각 항목에 수치 카드 + 근거 3줄 + "내 지갑엔?" 한 줄. 55~59초.
  - 제목 예: `오늘의 경제 뉴스 1분 | 코스피 5거래일 연속 상승 · 정년 65세 로드맵 · 국고채 금리 상승`
- **속보 (1시간마다 확인)**: 시장을 크게 움직이는 사건만 (지수 ±3% 이상, 사이드카/서킷브레이커, 기준금리 결정, 환율 급변, 거물 인사 사망·사임, 대형 정책 발표 등). 애매하면 올리지 않습니다. 40~55초.
  - 제목 예: `[속보] 코스피 매수 사이드카 발동…선물 5% 급등 #shorts`
  - 상단 날짜 칸은 `속보 · 12/2 08:14` 형식
- 설명란: 날짜 + 요약, 항목별 수치와 출처(매체·기관, 시각), `※ 발표된 수치를 정리한 정보 제공용 영상이며, 투자 권유가 아닙니다.`, `🔊 내레이션: AI 합성 음성 (ElevenLabs)`, 해시태그 `#경제뉴스 #오늘의경제 #경제가읽힌다 #shorts` 등.
- 낭독용 `say`는 숫자를 한글로 풀어 씁니다 (예: "오천삼백사십팔 점 팔육"). 화면용 `cap`에는 숫자를 그대로 씁니다.

### 짤방공방 (캡처 원본 + 자막 + 배경음악, 목소리 없음)
- **하루 4번(12:27·17:27·20:27·22:27)** 국내외 커뮤니티(인스티즈 이슈 `https://www.instiz.net/pt?srt=3`, 디시 실베 `https://gall.dcinside.com/board/lists/?id=dcbest`, 더쿠, 레딧, 인기 쇼츠·릴스 화제)를 훑어 밈·유행거리가 있을 때만 1편 제작. 없으면 올리지 않습니다.
- 형식: 원글·댓글 **캡처 이미지 원본**을 그대로 쓰고(`tools/render_capture.py`, 예시 `episodes/2026-12-02_jjal_bungeoppang/capture.json`), 장면마다 노란 강조 자막, 마지막에 질문 카드. 내레이션 없음. 30~40초.
- 캡처는 게시글 이미지를 받아 `episodes/<폴더>/cap/`에 저장. **닉네임·아이디·프로필 사진은 반드시 `blur` 박스로 가립니다** (프레임을 뽑아 직접 확인).
- 배경음악: ElevenLabs Music API로 영상마다 새로 생성 (`POST https://api.elevenlabs.io/v1/music?output_format=mp3_44100_128`, body `{"prompt": ..., "music_length_ms": 영상길이ms}`). 프롬프트는 "Instrumental only, no vocals" + 그때 유행하는 쇼츠 BGM 스타일(펑크, 귀여운 플럭 신스, 밈송 느낌 등)과 주제 분위기. **실제 가요·유행곡 음원은 받거나 넣지 않습니다** (저작권·Content ID).
- 지켜야 할 것: 다른 채널·방송의 **영상 클립**은 쓰지 않습니다. 일반인을 조롱하거나 특정인을 공격하는 내용, 선정적·혐오·사건사고 피해자 관련 주제는 다루지 않습니다.
- 설명란: 요약, 출처(커뮤니티·게시 날짜), "프로필 정보 블러 처리", `🎵 BGM: ElevenLabs Music으로 생성`.
- 제목 예: `남편이 붕어빵 사 왔는데 운 아내 ㅋㅋ 이유가 붕어빵 2개 #shorts #붕어빵 #밈`

## 4. spec.json 형식

`episodes/` 폴더의 예시를 참고하세요. 장면 타입:
- econ: `intro`(items 3개), `card`(num, title, src, label, value, delta, dir up/down/none, sub, bullets, wallet), `outro`
- jjal: `post`(post.board/meta/body, `!`로 시작하면 노란 강조 박스), `big`(text, sub), `dict`(entries)
- 각 장면의 `lines`: `{"say": 낭독, "cap": 자막}`. 텍스트 안 `{단어}`는 강조색.
- 음성(ElevenLabs ChiWoo C): `speed` 1.12~1.18 (최대 1.2), `gap` 0.18~0.22, `tries` 2. 60초가 넘으면 속도 대신 문장을 줄입니다. 크레딧은 월 한도가 있으니 불필요한 재렌더를 피합니다.
- 낭독 문장(`say`)은 아나운서가 읽듯 자연스럽게 씁니다. "20만전자·130만닉스", "닷새", 기호·약어는 낭독에 넣지 말고 자막(`cap`)에만 씁니다. 숫자는 꼭 필요한 것만, 반올림해서 읽습니다 (예: "구천억 원 넘게").
- 렌더할 때 Whisper가 각 문장을 다시 받아 적어 대본과 비교합니다 (최대 3번 재생성, 결과는 `*_work/asr_check.txt`). `!!` 줄은 직접 확인해서, 숫자 표기 차이가 아니라 실제 발음이 틀렸으면 단어를 바꿔 다시 렌더합니다 (예: "국고채"→"국채").
- 렌더 후 길이 확인 (`ffprobe`), 프레임 몇 장 뽑아서 글자 넘침이 없는지 확인합니다.
