#!/bin/sh
set -eu

# Start the original C# downloader as a private in-container worker.
# It listens on loopback only; users access all features through ComicBox:8780.
dotnet /opt/gallery/GalleryToCbxWeb.dll &
GALLERY_PID=$!
API_PID=""
cleanup() {
  if [ -n "$API_PID" ]; then kill -TERM "$API_PID" 2>/dev/null || true; fi
  kill -TERM "$GALLERY_PID" 2>/dev/null || true
  wait "$GALLERY_PID" 2>/dev/null || true
  if [ -n "$API_PID" ]; then wait "$API_PID" 2>/dev/null || true; fi
}
trap cleanup INT TERM EXIT

# Give the worker a short startup window, but keep ComicBox available if the
# downloader fails; the Admin page will show a clear worker-unavailable state.
i=0
while [ "$i" -lt 20 ]; do
  if ! kill -0 "$GALLERY_PID" 2>/dev/null; then
    echo "[ComicBox] Gallery worker exited during startup; API will still start." >&2
    break
  fi
  if python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8781/api/state", timeout=1)' >/dev/null 2>&1; then
    echo "[ComicBox] Built-in gallery worker is ready on loopback." >&2
    break
  fi
  i=$((i + 1))
  sleep 1
done

uvicorn app.main:app --host 0.0.0.0 --port 8780 &
API_PID=$!
wait "$API_PID"
