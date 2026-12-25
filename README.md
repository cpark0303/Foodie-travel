# 미식여정 (Foodie Travel)

모바일과 PC에서 편안하게 읽을 수 있는 **화이트 톤 미니멀 맛집·여행 블로그**입니다.
Node.js 없이 Python만으로 빠르게 빌드되며, **Cloudflare Pages**에 바로 배포할 수 있도록 구성되어 있습니다.

## 주요 기능

1. **미니멀 화이트 톤 카드 목록 & 상세 포스팅**
   - 반응형 1~3열 카드 그리드, 카테고리(`맛집`·`카페`·`여행기`) 및 도시 필터, 실시간 검색
   - **맛집 별점(맛 평가) 표시**: 소수점 단위 별표 SVG, 한줄평, 추천 메뉴, 가격대, 주소, 미니 지도 제공
   - 상단 읽기 진행률 바 & 사진 클릭 시 라이트박스(확대 보기) 지원
2. **인터랙티브 여행·맛집 지도 (`/map/`)**
   - 무료 **Leaflet + OpenStreetMap** 기반 (API 키 불필요)
   - 미니멀 화이트 지도(Carto Positron) / 기본 OpenStreetMap 타일 전환 가능
   - 지역·카테고리별 필터링, 커스텀 별점 핀, 클릭 시 썸네일 팝업 및 포스팅 바로가기
3. **`inbox/` 사진 자동 최적화 & 포스팅 생성 스크립트**
   - `inbox/` 폴더에 원본 사진과 `memo.txt`를 넣고 실행하면:
     - EXIF 회전 자동 보정
     - **가로 최대 1200px, WebP 품질 80%**로 자동 압축·변환 후 `static/images/posts/<슬러그>/`로 이동
     - `content/posts/<날짜>-<슬러그>.md` 마크다운 글 자동 생성
     - 원본 파일은 `inbox/_archive/`로 안전하게 보관(Git 제외)
     - 정적 사이트(`dist/`) 자동 빌드
4. **Cloudflare Pages 즉시 배포 설정**
   - `scripts/build.py`는 Python 표준 라이브러리만 사용하므로 별도 패키지 설치 없이 초고속 빌드
   - `wrangler.toml` 및 `static/_headers`(이미지 장기 캐싱 + 보안 헤더) 기본 포함

---

## 사용 방법

### 1. 새 글 작성 (Inbox 자동화)

1. `inbox/memo.example.txt`를 참고해 `inbox/memo.txt`를 작성합니다.
2. 함께 올릴 원본 사진들을 `inbox/` 폴더에 넣습니다.
3. PowerShell에서 아래 명령을 실행하거나, AI에게 *"inbox 폴더 사진과 메모로 새 글 올려줘"*라고 요청합니다.

```powershell
.\publish.ps1
```

### 2. 로컬 미리보기

```powershell
.\preview.ps1
```

브라우저에서 `http://127.0.0.1:8000`으로 접속해 모바일·PC 화면을 바로 확인할 수 있습니다.

### 3. 데스크탑 ↔ 여행용 노트북 자동 연동 & 원클릭 배포

데스크탑과 노트북이 항상 같은 상태를 유지하도록 전용 스크립트 2개를 포함했습니다:

- **노트북(또는 데스크탑)을 켰을 때 최신 내용 받아오기**:
  ```powershell
  .\sync.ps1
  ```
  GitHub(`origin/main`)에서 다른 PC가 올린 모든 글·사진·설정을 자동으로 받아오고 로컬 빌드까지 최신화합니다.

- **여행지에서 `inbox/`에 사진 + `memo.txt` 넣고 원클릭 발행 + 배포 + 동기화**:
  ```powershell
  .\deploy.ps1
  ```
  ① 최신 내용 `git pull` → ② `inbox/` 사진 1200px WebP(80%) 변환 & 마크다운 생성 → ③ `git commit` → ④ `git push` (Cloudflare Pages 자동 배포 + 다른 PC에서도 `.\sync.ps1`로 바로 동기화!)

*(Antigravity에게 "sync 해줘" 또는 "deploy 해줘"라고 말씀하셔도 동일하게 실행됩니다.)*

---

## Cloudflare Pages 연결 가이드

1. [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages** → **Create** → **Pages** → **Connect to Git** 선택
2. GitHub 저장소 `cpark0303/Foodie-travel` 선택
3. 빌드 설정 입력:
   - **Framework preset**: `None`
   - **Build command**: `python3 scripts/build.py`
   - **Build output directory**: `dist`
4. **Save and Deploy** 클릭 → 이후 `main` 브랜치에 푸시할 때마다 자동으로 최신 블로그가 배포됩니다.

---

## 폴더 구조

```text
├── config.json              # 사이트 제목, 소개, 기본 지도 중심 좌표
├── wrangler.toml            # Cloudflare Pages 설정
├── inbox/                   # 원본 사진 + memo.txt 넣는 폴더 (원본은 Git 제외)
│   └── memo.example.txt     # 메모 작성 템플릿
├── content/posts/           # 마크다운 포스팅 원본
├── static/
│   ├── _headers             # Cloudflare Pages 캐싱/보안 헤더
│   ├── assets/              # CSS, JS, favicon
│   └── images/posts/        # 1200px WebP(80%)로 변환된 블로그용 사진
├── scripts/
│   ├── build.py             # 정적 사이트 빌더 (Python 표준 라이브러리 전용)
│   └── publish_inbox.py     # inbox 자동 변환·포스팅 스크립트
├── publish.ps1              # Windows용 inbox 자동 발행 실행기
└── preview.ps1              # Windows용 로컬 미리보기 실행기
```
