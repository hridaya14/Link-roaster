# Link Roaster — Frontend

React + Vite frontend for the Link Roaster app. Paste any URL to get an AI-generated summary and roast. Displays a live feed of past roasts on the homepage.

## Requirements

- Node.js 18+
- A running Link Roaster backend

## Setup

**1. Enter the directory**

```bash
cd frontend
```

**2. Install dependencies**

```bash
npm install
```

**3. Configure environment**

```bash
cp .env.example .env
```

Edit `.env` and point it at your backend:

```env
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

**4. Start the dev server**

```bash
npm run dev
```

The app will be available at `http://localhost:5173`.

## Build for Production

```bash
npm run build
```

Output goes to `dist/`. Serve it with any static host (Vercel, Netlify, Cloudflare Pages, etc.).

```bash
# Preview the production build locally
npm run preview
```

## Deploying to Vercel / Netlify

1. Set the build command to `npm run build` and the publish directory to `dist`.
2. Add the environment variable `VITE_API_BASE_URL` pointing to your deployed backend URL.

## Environment Variables

| Variable | Description |
|----------|-------------|
| `VITE_API_BASE_URL` | Base URL of the backend API, e.g. `https://your-api.com/api/v1` |

> In local development, the Vite dev server proxies `/api` requests to avoid CORS issues, so you can also leave `VITE_API_BASE_URL` blank and let the proxy handle it.
