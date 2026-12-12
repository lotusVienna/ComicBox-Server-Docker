# ComicBox Server v1.9.2 — Desktop sidebar footer visibility fix

## Root cause
The desktop sidebar height was set to 100vh even though the global header occupies 62px above the admin grid. The sidebar therefore extended below the available viewport. The sidebar itself also scrolled while its bottom status area used sticky positioning, allowing the footer and navigation scroll regions to conflict.

## Fix
- Set desktop sidebar height to `calc(100dvh - 62px)` to account for the global header.
- Keep the sidebar as a vertical flex container with overflow clipped at its outer boundary.
- Make the navigation the independently scrollable flex region.
- Keep the service-status footer as a non-scrolling, non-overlay flex item at the bottom.
- Preserve the existing mobile horizontal navigation overrides.

## Validation
- Pytest: 64 passed; 2 existing FastAPI deprecation warnings.
- ZIP integrity verified.
- Live browser/iStoreOS visual validation not performed.
