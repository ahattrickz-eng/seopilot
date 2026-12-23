# SEO Pilot Frontend

React + Vite frontend for the AI-powered SEO analysis platform.

## 1. Requirements
- Node.js 18 or later
- npm
- FastAPI backend running at `http://localhost:8000`

## 2. Install
Open a terminal in this `frontend` folder:

```bash
npm install
```

## 3. Configure the backend URL
Copy `.env.example` to `.env`:

```env
VITE_API_BASE_URL=http://localhost:8000/api
```

Restart Vite after changing `.env`.

## 4. Run
```bash
npm run dev
```
Open `http://localhost:5173`.

## 5. Build
```bash
npm run build
```

## API contract expected by this frontend

The backend should expose these endpoints. Adjust the service files under `src/services/` if your FastAPI route names differ.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Register user |
| POST | `/api/auth/login` | Login; returns `access_token` or `token` and optional `user` |
| GET | `/api/websites` | List current user's websites |
| POST | `/api/websites` | Add website; JSON `{ "url": "...", "name": "..." }` |
| DELETE | `/api/websites/{website_id}` | Remove website |
| POST | `/api/crawler/start` | Start crawl; JSON `{ "website_id": "..." }` |
| GET | `/api/seo/report/{website_id}` | Latest SEO report |
| GET | `/api/seo/issues/{website_id}` | Issues for website |
| GET | `/api/reports/history` | Past reports |
| POST | `/api/ai/recommendations` | Generate AI recommendations; JSON `{ "website_id": "..." }` |
| GET | `/api/fixes/{website_id}` | List proposed fixes |
| POST | `/api/fixes/{fix_id}/apply` | Apply an approved fix |

The UI displays useful empty states if a report or list is empty. Authentication expects a bearer token.

## Important
The frontend is not a replacement for backend validation. Keep URL validation, crawl limits, authentication, authorisation, and SSRF protections in FastAPI. Never apply a live website change unless the signed-in user is authorised and has explicitly approved the change.
