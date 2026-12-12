# ComicBox Web Alpha 1

This increment adds a browser-based ComicBox library and reader to the existing read-only Server Alpha 1.

## Included

- Same-origin web UI served at `/`
- Library grid with title, format, and page count
- Search, sort, and format filtering
- Comic detail view
- Single-page reader with previous/next controls and keyboard arrows
- Continuous-scroll reader mode
- Responsive desktop/mobile layout

## API compatibility

The web client uses the existing endpoints only:

- `GET /api/health`
- `GET /api/library`
- `GET /api/comics/{comic_id}`
- `GET /api/comics/{comic_id}/pages/{page_number}`

Path segments are URL-encoded individually so Chinese names and spaces work correctly. The NAS mount remains read-only.

## Deploy on iStoreOS

First back up the existing project directory and keep the existing Docker volume. Do not run `docker compose down -v`.

After this code has been pushed to the existing `feature/server-alpha1` branch:

```sh
cd /opt/ComicBox
git status
git fetch origin
git pull --ff-only origin feature/server-alpha1
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=80 comicbox-server
```

Open `http://192.168.100.1:8780/`.

## Tests

From the `server` directory:

```sh
pip install -r requirements-dev.txt
pytest -q
```
