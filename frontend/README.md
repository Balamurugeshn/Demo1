# Eden web app

Follow the [full setup guide](../README.md) to prepare the API. From `frontend/`, copy [.env.example](.env.example) to `.env.local` once. Set `VITE_API_BASE_URL` to the backend origin without `/api`. The optional `VITE_GOOGLE_CLIENT_ID` must match the backend Google web client ID. All Vite variables exposed to the browser are public.

```sh
npm install
npm run build
npm run dev -- --port 5173 --strictPort
```

Open [Eden](http://localhost:5173). Restart Vite after changing local values. See [Google Sign-In](../README.md#7-add-google-sign-in) and [Vercel deployment](../README.md#10-deploy-the-frontend-to-vercel).
