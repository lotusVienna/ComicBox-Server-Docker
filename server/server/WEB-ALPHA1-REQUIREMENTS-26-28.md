# ComicBox Server Alpha 1 — Requirements 26–28

## 26. Desktop reader scroll distance
- Up/down keys scroll the current long-form reader view.
- Default step is 72% of the current viewport height.
- Desktop reader toolbar exposes a 30–100% slider.
- The value is applied immediately and persisted in browser localStorage.
- The control is hidden on mobile layouts.

## 27. Folder cover selection
- The server looks only inside the requested folder for a dedicated cover.
- Priority is `cover`, `cover1`, `cover2`, `cover3`, and onward.
- Matching is case-insensitive; supported extensions: JPG/JPEG, PNG, WEBP, GIF, BMP.
- If multiple extensions exist for the same cover number, JPG, JPEG, PNG, WEBP, GIF, BMP is the deterministic preference order.
- If no dedicated cover exists, the Web UI falls back to the first comic's first page.

## 28. CBX volume/chapter sorting
- Web UI sorting reads CBX metadata number fields first (`volume_number`, `volume`, `number`, `chapter_number`, `chapter`).
- If no explicit number exists, it attempts volume/chapter labels in `display_name`, then title/filename numeric suffix.
- Numeric comparison is used, so 2 sorts before 10.
- Missing numbers fall back to natural title sorting.
- This is a Server/Web-only change; CBX archives and the Windows client are not modified.
