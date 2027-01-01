# La Crosse Tribune restaurant inspections | Install and operate

This is an **additive** integration for `toddc172/lacrosse-permits`, using the supplied Jan. 1, 2027 repository snapshot. Existing permit and property transfer files, workflows, resources and URLs must remain intact. This integration has been tested locally, not deployed to the live account.

## Architecture

- Shared public GitHub repository; new `restaurant-inspections/` directory and `.github/workflows/restaurant-inspections.yml` only.
- Existing Cloudflare account and API token (KV Edit and Pages Edit), if still authorized. No additional D1 database is needed: the existing reader searches a complete, currently 1.8 MB public JSON snapshot. This follows the permits static Pages architecture, rather than the transfers D1 architecture designed for much larger records.
- New dedicated private KV namespace `lacrosse-restaurant-inspections-files` (original XLSX bytes, upload metadata, accepted source order, publication digest and status). Do not bind either existing namespace to this Worker.
- New staff Worker `lacrosse-restaurant-inspections-upload` with `FILES` binding, `UPLOAD_PASSWORD` and `SESSION_SECRET`. This follows the property transfers password and session conventions. Staff review and approve original workbooks, and never edit HTML or use GitHub.
- New direct-upload static Pages project `lacrosse-restaurant-inspections`; expected public URL `https://lacrosse-restaurant-inspections.pages.dev/` if available. Do not deploy into the permits Pages project. Staff URL is expected to be `https://lacrosse-restaurant-inspections-upload.rivervalleydata.workers.dev/` if available.
- One independent GitHub workflow; daily schedule at 5:47 a.m. Central (actual start may be delayed). Manual initial run allowed on main; schedule disabled until the `INSPECTIONS_ENABLED` variable is set to `true`.
- No raw source files, private audit contents, credentials or synthetic data included in the repository patch. The source manifest contains filenames, byte lengths, SHA-256 digests, reconciled totals, and fingerprints of known conflicts. Only the viewer, curated public JSON and security headers deploy to Pages. Existing public design, filters, date range, violation badge and sort behavior retained. No extra paid service is required by this design; account-wide quotas and current plan limits must still be checked.

## Installation (one time, editor only)

Do not change the current BLOX embed until the new host has been verified. The suggested names are not live URLs until created. Do not share passwords, session secrets or API tokens in chat, screenshots or source code.

### 1. Add repository files

Extract the **repository-additions ZIP** on your computer. At the repository root, add the entire `restaurant-inspections/` directory and the single `.github/workflows/restaurant-inspections.yml` file, preserving the paths. Commit to the default branch (`main`). Do not replace the repository, its existing `.github` directory or its existing `cloudflare_client.py`. The restaurant publisher imports the existing root Cloudflare client. If uploading via GitHub's browser file upload, make sure the workflow is actually located under `.github/workflows/`, not at root or in the restaurant directory. If needed, use Add file > Create new file at the workflow path and paste its content.

### 2. Create the private KV namespace

Cloudflare dashboard > Storage & databases > Workers KV. Create `lacrosse-restaurant-inspections-files`. Copy its namespace ID. Do not reuse the permit or transfer namespace. Original reports must be retained; this is the authoritative archive.

### 3. Create the public Pages project

Cloudflare > Workers & Pages > Create application > Pages > Upload assets (direct upload). Create `lacrosse-restaurant-inspections` and upload **only the separate Pages starter ZIP**. This contains a simple awaiting-first-import page, not the data, source code or example inspections. Copy its actual Pages project name and live URL. Do not create a Git-integrated Pages project: the GitHub workflow uses Wrangler direct upload. Do not change existing Pages projects. If Cloudflare chooses another available name, use that actual project name and URL in later steps.

### 4. Create and configure the newsroom Worker

Cloudflare > Workers & Pages > Create Worker. Name it `lacrosse-restaurant-inspections-upload`. In Edit code, replace the new Worker's example code with **`restaurant-inspections/cloudflare/worker.js`** and deploy it. This generated single-file Worker is intended for the Cloudflare dashboard editor. In the new Worker's Settings/Bindings, add a KV namespace binding with variable name `FILES` and select the new inspection namespace. Add two encrypted secret variables under Settings > Variables and Secrets:

- `UPLOAD_PASSWORD`: at least 16 characters, a strong newsroom-only password. You may use the existing newsroom password if permitted by your policy, but never copy it into the code.
- `SESSION_SECRET`: a new independently generated random secret at least 32 characters. Do not reuse either other Worker's session secret.

Deploy any changes and verify the new Worker URL. A 503 setup error means a required binding or secret is missing/too short. The `wrangler.toml` file is only an alternative CLI configuration template; never deploy its placeholder namespace ID. Consider applying your existing account's login rate limits/access safeguards to the new uploader. Do not make the private KV namespace public.

### 5. Add GitHub Actions configuration

Repository > Settings > Secrets and variables > Actions. Leave all existing settings alone. Under **Variables**, add:

| Variable | Value |
| --- | --- |
| `INSPECTIONS_KV_NAMESPACE_ID` | ID from step 2 |
| `INSPECTIONS_PAGES_PROJECT` | Actual Pages project name from step 3 (not a URL) |
| `INSPECTIONS_ENABLED` | `false` until the first live test is complete |

Existing `CLOUDFLARE_ACCOUNT_ID` and secret `CLOUDFLARE_API_TOKEN` are reused. The existing token must have Workers KV Storage Edit and Pages Edit for this same account; do not request broader privileges or create a paid service. If the token is restricted to the existing resources, use an editor-approved scoped credential update without breaking the other two systems. Existing `CLOUDFLARE_KV_NAMESPACE_ID`, `CLOUDFLARE_PAGES_PROJECT`, and `TRANSFERS_KV_NAMESPACE_ID` are read only to ensure restaurant resources are distinct. The workflow does not use the transfer D1 API token.

### 6. Seed the historical archive through the newsroom uploader

Extract the original user-supplied `Inspection reports xlsx files.zip` on your computer. Open the new Worker URL, sign in, select all 18 `.xlsx` files (not the ZIP), click **Review selected files**, verify the displayed counts, then **Approve for next import**. The browser sends the originals to private KV. Original filenames and bytes must match the archive that was reconciled. Do not resave or rename files. All 18 are required for the first publication. Wait at least 90 seconds after the final approval before running the workflow. Partial upload retries are safe; exact duplicates are recognized. Each upload may be up to 8 MiB; one browser selection supports 25 files/32 MiB total.

In GitHub Actions, select **Restaurant inspections > Run workflow > main**. Check the logs and refresh the uploader history after completion. Expect exactly **1,124 inspections, 677 facilities, 2,847 violations**, dated Jan. 2, 2025-Oct. 30, 2026, if only the 18 original reports were submitted. The initial window should show **540 inspections** from Nov. 1, 2025-Oct. 30, 2026. November and December 2026 were not supplied. The workflow verifies exact production HTML and JSON before marking sources published. If the workflow fails after deployment, the new Pages site might already be live, but the uploader will not acknowledge new reports as published; retry after reviewing the log.

### 7. Verify and switch BLOX once

Open the actual Pages URL. Check total counts, title, date pickers, default date range, search, city/type filters, violation ordering, expandable cards, and narrow mobile width. In a BLOX test page, embed the Pages address using `blox-embed.html`, replacing the sample URL with your actual host. The iframe is sized like the existing permit embed; it scrolls independently. The Pages CSP allows the Tribune site and its subdomains, plus the known admin preview host `admin-chicago2.bloxcms.com`; any other ancestor host needs deliberate review and adjustment. Test the actual production template before replacing the existing asset. Keep a backup of the current cumulative HTML and the original ZIP. Once the live reader and uploader are verified, set `INSPECTIONS_ENABLED=true`. Future updates will publish to this same host; no more monthly BLOX HTML replacement.

## Routine newsroom operation

1. Receive original county inspection `.xlsx` file(s). Food and recreation workbooks may be uploaded separately or together. Do not rename or modify them.
2. Open the staff uploader, sign in, select file(s), review counts and approve for next import. Counts at review are per workbook, not new database records. Exact existing uploads are duplicates.
3. The daily workflow validates all original sources, preserves historical records, updates the public viewer and records status. Staff can refresh history to see published, stored, failed import or editor-excluded status. An editor can manually run the workflow after the settling period. Staff never download or edit HTML.

## Validation, retention and recovery

- Inspection identity: normalized name, address, city, facility type, inspection date and inspection type. A different date or different inspection/facility type produces a separate inspection. The source does not supply a separate inspection ID; same-day identical identities cannot be disambiguated by the available fields. Violation identity is code, description, observations and corrective action within the inspection. All facility types remain included.
- The historical manifest enforces the 18 original workbook hashes, their original precedence, counts and exact normalized record fingerprint. The known Super Buffet Jan. 7, 2026 follow-up disagreement remains at the prior published value, No; confirm with the county. The original 237 blank-value artifacts represented as `10` are corrected to null, including one ZIP. Later reports follow durable accepted upload order. Previously published snapshot is reconstructed and checked before publishing; new data cannot reduce totals or silently change historic fields. No automatic overwriting of corrected same-name reports. New conflicting nonblank values stop the batch for editor review rather than silently choosing a correction.
- A new rejected file is retained and named in the authenticated uploader with its upload ID. It blocks new publication until the editor resolves it. To exclude an erroneous *unpublished* file without deleting its original, disable the schedule or wait for a run to finish, open the inspection KV namespace, and create/update the JSON value at `control:excluded` with `{"schema_version":1,"ids":["EXACT_64_CHARACTER_UPLOAD_ID"]}`. Preserve previously excluded IDs. Never exclude baseline or accepted files; the publisher rejects that. Wait for KV propagation, then run again. A corrected file that changes prior accepted inspection fields requires an explicit, reviewed reconciliation change; do not rename it to circumvent review. Worker staff deletion is disabled. Don't delete source keys or the `state:current` key.
- `uploads/*` values are original XLSX bytes; their immutable metadata includes SHA-256, size, original filename and upload timestamp. `state:current` retains accepted source ordering and exact public/HTML hashes; `control:status` retains staff-facing results. KV is eventually consistent, not a transaction lock. Keep exactly one production writer; the GitHub concurrency group serializes it. Separate account-level quotas are shared with other Tribune systems. Keep original county files backed up outside Cloudflare as well.
- With this snapshot architecture a monthly run rebuilds the complete archive from original files, with bounds of 500 files, 128 MiB aggregate compressed inputs, 8 MiB per file, 200 MiB uncompressed per workbook, and 16 MiB curated JSON. These are application limits, not provider quotas. Monitor growth; if performance or capacity approaches these limits, plan a D1-backed reader migration. Current 18 inputs total less than 1 MiB and current public JSON is approximately 1.8 MB. No need to pay for a database to run this version.
- If a Pages deployment must be rolled back, turn off `INSPECTIONS_ENABLED` before rolling back via the Pages deployment history and review private state versus the restored snapshot. Do not erase accepted data or run a second publisher. A later workflow expects the most recently accepted snapshot and will detect divergence. Failed validation does not deploy a new site; failed production verification does not acknowledge a new source, and may be retried. If a transport error occurs, inspect the Actions log before retrying.

## Local tests and maintenance

From `restaurant-inspections/` within the existing repository:

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node tests/test_worker.mjs
```

If changing the uploader HTML or Worker template, run `python cloudflare/build_worker.py` and deploy the resulting `worker.js` to the restaurant Worker only. The public viewer source is `web/index.html`; changes will be deployed by the next successful workflow. Do not manually change the production Pages files or use the old `#admin` feature. The legacy styling code is retained where harmless so the public presentation stays unchanged.

Local checks: 12 automated publisher tests; Worker authentication, origin check, duplicate upload, private status and deletion protection tests; complete real 18-workbook rebuild with reconciled counts and exact historical record digest; unchanged import no redeployment; synthetic subsequent follow-up added in simulation only; Chromium test selected, reviewed and submitted all 18 actual files through a mocked staff endpoint. Cloudflare credentials, API transport, live Pages deployment, actual scheduled execution and BLOX framing still require owner-led setup. No live resources have been modified.
