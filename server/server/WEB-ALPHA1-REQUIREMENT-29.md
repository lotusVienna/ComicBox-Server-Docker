# ComicBox Web Alpha 1 — Requirement 29

## Boundary navigation between comics

- Desktop and mobile both show translucent navigation controls when the reader reaches a comic boundary.
- At the first page, `‹ 上一本` appears when another comic exists in the same folder.
- At the last page, `下一本 ›` appears when another comic exists in the same folder.
- Buttons use the same CBX volume/chapter natural ordering as the library.
- Controls remain hidden when there is no adjacent comic or the reader is away from the relevant boundary.
- Navigation opens the adjacent comic through the existing reader flow; no NAS, database, or Windows client behavior is changed.
