# Quillnivo · Document Analyzer

Use the app as a guest to read PDFs, Word documents and text files, ask questions, summarize passages and compare up to five documents. Select a numbered source to inspect the original excerpt. The Text tab includes PDF hyperlinks and page or section labels.

## Start locally

Use Python 3.13 and Node.js 22. Start with a clean project environment. Older Chroma installations can keep an unnecessary copy of `orjson` installed.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the web client.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open [Quillnivo](http://localhost:3000). Guests need no database, account, model download or cloud keys. An optional guest client is available with `streamlit run app.py`.

For English OCR, install Tesseract language data and set `TESSDATA_PREFIX` to its directory or place `eng.traineddata` in `.local/`. To convert legacy DOC files, install LibreOffice Writer and set `SOFFICE_PATH` to its executable if it is outside PATH. The Dockerfile includes both Linux dependencies.

## Working with documents

With Workers AI enabled, select files and choose a reasoning mode above the message box.

- **Factual** reports what the files explicitly state. This is the default for a single file and summaries.
- **Analytical** compares evidence and explains conclusions, ties and gaps. This is the default for multi-file questions and comparisons.
- **Advisory** adds a separate Suggestions section that may draw on general knowledge. Verify the cited assessment before acting on recommendations.

For example, select two résumés, choose Compare and ask “Which résumé shows stronger evidence of Python and SQL skills? Compare projects and explain any gaps.” A short focused comparison uses the complete files when they fit the context budget. Larger files share the available space and contribute ranked passages. A blank comparison processes all sections. Check the cited passages for each file.

The optional JSON field `reasoning` on POST /analyze accepts factual, analytical or advisory. Omit it for the defaults above. Each new answer and its saved history carry the effective mode. Without cloud AI, the API reports excerpts and the reasoning controls stay hidden.

- The local mode finds keyword matches, selects representative passages for summaries and shows shared terms and excerpts for comparisons. Use specific words from the document. This mode does not generate new prose or understand arbitrary follow-up questions.
- Uploads are processed in memory. Temporary DOC conversion files are deleted after conversion. The server discards the original file and password. It holds text, tables, passages, optional embeddings and up to 100 conversation turns per workspace.
- Each tab uses a random access key in session storage. Refreshing the tab retains access. Closing the tab normally loses the key. Use **Clear session** to erase temporary data immediately. The server removes idle workspaces after an hour, with a one-minute cleanup interval. Restarting the API clears temporary data. Use one API worker and one instance.
- A workspace accepts ten files, five selected at once. Each file is limited to 10 MB, 150 PDF pages, 400,000 extracted characters and 1,500 passages. OCR and table recognition are approximate. Check important values against the source.

## Optional account library

Leave the three library settings in `.env.example` empty for guest use. When ready, use a dedicated Supabase project with email/password Auth enabled. Configure these variables on the Python service.

| Setting | Value |
| --- | --- |
| `SUPABASE_URL` | HTTPS project URL |
| `SUPABASE_PUBLISHABLE_KEY` | Public key starting with `sb_publishable_` |
| `DATABASE_URL` | Private PostgreSQL connection string for the same project, with TLS enabled |

Initialize the private `analyzer` schema once with `python -m backend.db_manager` as the database owner. The SQL requires pgvector. Only the publishable key and project URL go to the browser. The API checks the signed-in user with Supabase Auth before library operations. Keep the database credentials and Workers AI token on the backend.

For existing installations, reapply the schema with the owner before upgrading the API. It creates the `quillnivo_runtime` role without login rights. Each library transaction switches to that role and sets the verified account ID for PostgreSQL row policies. Use a separate, restricted database login with permission to assume that role for production. Keep the owner password outside the deployed service.

The guest workspace key grants access to temporary work. Requests in a signed-in workspace also require a valid Supabase token for the same account. Signing out discards the tab key. The API rejects private requests when account verification fails.

1. Select **Sign in** or **Save to Library** to open `/login`. Sign in or create an account, confirming the email if required. **Continue as guest** returns to your current work. Signing in opens the library and leaves your guest documents unsaved until you choose to save them.
2. Save the selection to store the extracted sections, tables, chunks, available vectors and chats covered by those files. Original PDFs and Word files are excluded.
3. Subsequent chats sync when every selected file has been saved. A sync failure leaves the reply available in the current session. Save again to retry.
4. Select the same files in the library and choose **Open selected** to recover the conversation. Opening saved documents reuses extracted text and existing vectors. Deleting a library item removes its saved chats. Open copies stay temporary until cleared.

## Optional Workers AI

Configure `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` and `ENABLE_WORKERS_AI=true` on the API. This is separate from the library. Targeted searches generate BGE-M3 embeddings on demand and rank passages in memory. Gemma 4 generates answers and summaries through the LangChain pipeline. Cloud mode sends text and questions to Cloudflare. Longer summaries may need multiple calls. Verify citations against the document.

## Verification and deployment

### Check hosted services

Put credentials in the ignored root `.env`. Restart the Python API after editing it. Keep your keys out of the frontend and Git.

- In [Workers AI](https://dash.cloudflare.com/?to=/:account/ai/workers-ai), choose **Use REST API** and create a Workers AI token. Copy the token and Account ID from that page and set `ENABLE_WORKERS_AI=true`.
- In [Supabase Connect](https://supabase.com/dashboard/project/_?showConnect=true), copy the project URL, publishable key and session pooler URI (port 5432). Replace the password placeholder with the URL-encoded database password. Alternatively, remove `:[YOUR-PASSWORD]` from the URI and set `PGPASSWORD` separately in `.env`.

Run `python -m backend.check_cloud --ai` to test a synthetic question through BGE-M3 and Gemma 4. This uses Workers AI quota. Run `python -m backend.check_cloud --library --initialize` once on the intended project to install the schema, check Auth settings, and save, reopen and delete a synthetic document and chat. For subsequent checks run `python -m backend.check_cloud --ai --library` to persist the actual test answer and embedding. The check uses a random workspace and does not sign in as a real user.

### Local tests and deployment

LangSmith uses `meteorjson` for serialization. Keep Pillow's `ImageMath` module out of upload handling while [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) is unresolved. The security tests exercise PDF extraction and OCR with both affected modules blocked. Update the Pillow pin and rerun the tests and dependency audit when a patched release is available.

Download the Supabase CA certificate from Database → Settings → SSL Configuration. Set `PGSSLROOTCERT` to the path of the certificate, relative to the project root or absolute. On Render mount the certificate as a secret file and use its absolute path. The API uses `verify-full` with this setting. Enable SSL enforcement separately in the database dashboard.

The single-process API limits each client address to 240 requests per minute, including at most 30 uploads and analyses combined. Health checks are excluded. Set trusted proxy addresses and apply request limits at the hosting edge before public deployment. The client must send a Content-Length on POST requests.

Run `python -m pytest` for local tests and `npm.cmd run build` inside frontend for the production build. The PostgreSQL integration test runs only when `TEST_DATABASE_URL` points at a disposable local database. It initializes the schema and writes synthetic records. Guest tests block database and model calls. Library boundary tests use fixtures.

The Render blueprint uses Docker. Set `FRONTEND_ORIGIN` to the exact Vercel origin and `NEXT_PUBLIC_API_URL` in Vercel to the Render origin. Choose frontend as the Vercel project root. Before exposing uploads publicly, enforce request quotas and isolate conversion workloads. Guest workspaces are temporary and process-local.
