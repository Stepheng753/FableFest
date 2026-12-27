# Frontend

React + TypeScript + Vite. Pages are in `src/pages/`, shared pieces in `src/components/`, state in `src/store.ts`, API calls in `src/api.ts`.

```bash
npm ci
npm run dev     # proxies /api to the backend port in ../config/app.json
npm test        # Vitest + Testing Library; fetch is stubbed (src/test/)
npm run build
```
