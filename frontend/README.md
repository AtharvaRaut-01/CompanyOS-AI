# CompanyOS AI frontend

This React and Vite application provides the CompanyOS AI chat interface. For
installation, backend configuration, and full run instructions, see the
[project README](../README.md).

Run the frontend from this directory:

```powershell
npm install
npm run dev
```

During development, Vite proxies `/api` requests to the FastAPI backend at
`http://127.0.0.1:8000`. Start the backend before sending chat messages.

Available checks:

```powershell
npm run build
npm run lint
```
