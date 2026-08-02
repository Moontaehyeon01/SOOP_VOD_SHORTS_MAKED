# 클라우드 루틴용 실행 절차 (Linux 샌드박스)

이 문서는 Anthropic 클라우드 예약 루틴(1시간마다 반복 실행, 매번 새 샌드박스)에서 실행하기 위한
절차다. `PLAYBOOK_LIGHT.md`의 분석 로직은 그대로 재사용하고, 여기서는 **클라우드 특화 준비/정리
단계**만 다룬다. 매번 완전히 새로운 환경에서 시작하므로 이전 실행의 기억이나 로컬 상태에 의존하지
않는다 — 모든 영속 상태는 **git 커밋**으로 관리한다.

## 0. 저장소 클론 및 의존성 설치
```
git clone <REPO_URL> /tmp/soop-watch
cd /tmp/soop-watch
pip install --quiet yt-dlp reportlab
apt-get install -y ffmpeg fonts-noto-cjk 2>/dev/null || sudo apt-get install -y ffmpeg fonts-noto-cjk
```
한글 폰트 경로(Windows의 맑은 고딕 대신): `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`
(또는 `fc-list :lang=ko`로 실제 설치된 경로를 확인). reportlab에서 TTC 컬렉션은 서브폰트 인덱스가
필요할 수 있으니, 등록 실패 시 `fc-list`로 다른 한글 폰트(NanumGothic 등)를 찾아 apt로 설치해서
대체한다.

## 1. 자격증명 파일 생성 (매 실행마다 새로 씀 — 저장소에는 절대 커밋 금지)
아래 값은 이 루틴의 프롬프트 안에 직접 포함되어 있다 (매 실행마다 여기서 전달받음):
```
mkdir -p ~/.config/soop-watch
cat > ~/.config/soop-watch/.env << 'ENVEOF'
SOOP_BJID=mth2909
SOOP_NICK=태리-
GMAIL_ADDR=<프롬프트에서 전달받은 값>
GMAIL_APP_PASSWORD=<프롬프트에서 전달받은 값>
REPORT_TO_EMAIL=<프롬프트에서 전달받은 값>
ENVEOF
```

## 2. 라이브/신규 VOD 확인
```
python /tmp/soop-watch/scripts/check_live.py
```
`check_live.py`의 `STATE_FILE`은 스크립트 위치 기준 상대경로(`../state/state.json`)라 리포지토리
안의 `state/state.json`을 그대로 읽는다 — **클론 직후에는 마지막으로 git에 커밋된 상태**이므로
이전 실행에서 처리한 VOD를 정확히 기억한다.

- `LIVE` / `OFFLINE_IDLE` / `BASELINE_SET:...` 로 시작하면 **할 일 없음, 바로 종료**. (이 경우에도
  `state/state.json`이 갱신됐다면 3번의 커밋 단계까지는 수행한다 — BASELINE_SET이 최초 1회 그렇다.)
- `NEW_VOD_READY:<vod_url>|<video_path>|<work_dir>` 면 3단계 대신 바로 분석 단계로 진행.

## 3. (할 일 없을 때) 상태 커밋만 하고 종료
```
cd /tmp/soop-watch
git add state/state.json
git commit -m "state: poll $(date -u +%Y-%m-%dT%H:%M:%SZ)" --allow-empty-message -q || true
git push -q || true
```
변경 사항이 없으면 커밋할 것도 없으니 조용히 종료해도 된다 (git이 "nothing to commit"이면 에러
없이 넘어가게 `|| true` 처리됨).

## 4. 신규 VOD 발견 시: 경량 분석 실행
`PLAYBOOK_LIGHT.md`의 1~5단계를 그대로 따르되:
- 작업 디렉토리는 `<work_dir>` (이미 `/tmp/soop-watch/downloads/...` 아래에 자동 생성됨)
- PDF 폰트 등록은 위 0단계에서 확인한 Noto Sans CJK 경로 사용
- 하이라이트 클립은 `python /tmp/soop-watch/scripts/extract_highlights.py ...` 그대로 사용
- 대용량 다운로드(수 GB~수십 GB)가 샌드박스 디스크 한도를 초과할 수 있다 — `df -h`로 여유 공간을
  먼저 확인하고, 부족하면 화질을 낮춰서(`hls-hd4k` 등) 재시도

## 5. 이메일 발송
PDF와 하이라이트 클립을 함께 첨부한다 (스크립트가 용량 초과분은 후속 이메일로 자동 분할 발송한다):
```
python /tmp/soop-watch/scripts/send_report_email.py <pdf_path> "<제목>" "<본문>" <clip1_path> <clip2_path> ...
```

## 6. 상태 커밋 (반드시 수행)
```
cd /tmp/soop-watch
git add state/state.json
git commit -m "state: processed VOD <vod_id>"
git push
```
**이 커밋이 없으면 다음 실행이 같은 VOD를 또 처리해서 중복 이메일이 나간다.** 반드시 확인할 것.

## 7. 정리
샌드박스 자체가 실행 종료 후 폐기되므로 별도 삭제 불필요. `.env`는 애초에 git에 포함되지 않으므로
안전.

## 주의사항 요약
- **자격증명은 절대 저장소에 커밋하지 말 것** (공개 저장소임).
- 상태 영속성은 100% git 커밋에 의존한다 — 6단계를 빼먹으면 자동화가 고장난 것처럼 보인다.
- 디스크/대역폭 한도는 처음 몇 번 실행해봐야 실측된다. 다운로드가 계속 실패하면 화질을 낮추거나,
  분석 후 즉시 원본 영상을 삭제하는 타이밍을 앞당길 것.
