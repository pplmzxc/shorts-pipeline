"""Zernio로 유튜브 쇼츠 업로드.

사용: python3 tools/zernio_upload.py meta.json
meta.json = {
  "channel": "econ" | "jjal",
  "file": "videos/xxx.mp4",            # 저장소 안 경로 (푸시된 상태여야 함)
  "title": "...", "description": "...", "tags": ["..."],
  "visibility": "public" | "private" | "unlisted"   (기본 public)
}
키: /home/claude/.zernio_key (비공개 저장소 shorts-secrets 의 zernio_key 를 복사). 키 값은 출력하지 않는다.
성공하면 유튜브 링크를 출력하고 종료코드 0, 실패하면 오류를 출력하고 종료코드 1.
"""
import json, os, sys, time, urllib.request, urllib.error

API = "https://zernio.com/api/v1"
ACCOUNTS = {"econ": "6b1e8bb5ca96e4dcafadc75f",   # 경제가읽힌다
            "jjal": "6b1e8bc9d562c5447b0f7936"}   # 짤방공방
CATEGORY = {"econ": "25", "jjal": "24"}
RAW = "https://raw.githubusercontent.com/pplmzxc/shorts-pipeline/main/"


def key():
    for p in (os.environ.get("ZERNIO_KEY_FILE", ""), "/home/claude/.zernio_key", os.path.expanduser("~/.zernio_key")):
        if p and os.path.exists(p):
            return open(p).read().strip()
    sys.exit("Zernio 키 없음: shorts-secrets 의 zernio_key 를 /home/claude/.zernio_key 로 복사하세요")


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {key()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_body": e.read().decode(errors="replace")[:800]}


def main():
    m = json.load(open(sys.argv[1]))
    ch = m["channel"]
    url = RAW + m["file"]
    # 원본 파일이 공개 주소에서 열리는지 먼저 확인
    for _ in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
                if r.status == 200:
                    break
        except Exception:
            pass
        time.sleep(10)
    else:
        print(f"실패: 영상 주소가 열리지 않음 ({url})")
        sys.exit(1)
    body = {
        "content": m["description"],
        "tags": m.get("tags", []),
        "mediaItems": [{"type": "video", "url": url}],
        "platforms": [{"platform": "youtube", "accountId": ACCOUNTS[ch],
                       "platformSpecificData": {"title": m["title"][:100],
                                                "visibility": m.get("visibility", "public"),
                                                "categoryId": CATEGORY[ch], "madeForKids": False}}],
        "publishNow": True,
    }
    r = call("POST", "/posts", body)
    if "_http_error" in r:
        print(f"실패: Zernio HTTP {r['_http_error']} {r['_body']}")
        sys.exit(1)
    post = r.get("post", {})
    p = (post.get("platforms") or [{}])[0]
    pid = post.get("_id")
    # 처리 중이면 잠시 기다렸다 다시 확인
    for _ in range(12):
        if p.get("platformPostUrl") or p.get("status") in ("failed", "error"):
            break
        time.sleep(15)
        r2 = call("GET", f"/posts/{pid}")
        p = ((r2.get("post") or {}).get("platforms") or [p])[0]
    if p.get("platformPostUrl"):
        print(f"성공: {p['platformPostUrl']} (Zernio post {pid}, {m.get('visibility', 'public')})")
        return
    print(f"실패: 상태 {p.get('status')} / {p.get('errorMessage') or p.get('error') or '링크 없음'} (Zernio post {pid})")
    sys.exit(1)


if __name__ == "__main__":
    main()
