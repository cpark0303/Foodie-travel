# Inbox 자동 포스팅 폴더

이 폴더(`inbox/`)에 **원본 사진들**과 **`memo.txt`**를 넣고 스크립트를 실행(또는 AI에게 "inbox 정리해서 포스팅 올려줘"라고 요청)하면 아래 작업이 자동으로 수행됩니다.

1. `inbox/` 안의 모든 사진(`.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, `.tiff`)을 EXIF 회전 보정 후 **가로 최대 1200px, WebP 품질 80%**로 자동 압축·변환
2. 변환된 이미지를 `static/images/posts/<슬러그>/` 폴더로 이동
3. `memo.txt` 내용을 분석해 `content/posts/<날짜>-<슬러그>.md` 마크다운 글 자동 생성
4. 원본 파일은 안전하게 `inbox/_archive/`로 보관 (Git에는 커밋되지 않음)
5. 정적 사이트 자동 빌드 (`dist/` 갱신)

## 실행 방법

Windows PowerShell에서:

```powershell
.\publish.ps1
```

또는 Python으로 직접 실행:

```powershell
python scripts/publish_inbox.py
```

### 유용한 옵션
- `--dry-run` : 실제 파일 변경 없이 처리 결과만 미리 확인
- `--keep-inbox` : 변환 후에도 `inbox/`의 원본 파일을 `_archive/`로 옮기지 않고 유지
- `--no-build` : 마크다운과 이미지 변환만 수행하고 HTML 빌드는 건너뜀

`memo.example.txt`를 복사해서 `memo.txt`로 이름을 바꾼 뒤 작성하면 가장 간편합니다.
