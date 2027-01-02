# La Crosse Tribune public records databases

Prepared for the La Crosse Tribune. Updated Jan. 2, 2027.

This repository (`toddc172/lacrosse-permits`) maintains three searchable public records databases for the La Crosse Tribune. Each has a password-protected newsroom uploader, an independent automated publishing workflow and a public reader for embedding on `lacrossetribune.com` through BLOX. The repository retains its original name even though its scope now extends beyond permits.

## Databases and newsroom bookmarks

| Database | Newsroom uploader | Public database | Scheduled import (Central time) | Publishing history |
| --- | --- | --- | --- | --- |
| Building and Zoning Permits Database | [Upload reports](https://lacrosse-permits-upload.rivervalleydata.workers.dev/) | [Search permits](https://lacrosse-tribune-permits.pages.dev/) | 5:17 a.m. daily | [Daily permit import](https://github.com/toddc172/lacrosse-permits/actions/workflows/daily-permits.yml) |
| Property Transfers Database | [Upload reports](https://lacrosse-property-transfers-upload.rivervalleydata.workers.dev/) | [Search transfers](https://lacrosse-property-transfers-search.rivervalleydata.workers.dev/) | 4:37 a.m. daily | [Property transfers D1](https://github.com/toddc172/lacrosse-permits/actions/workflows/property-transfers-d1.yml) |
| La Crosse County restaurant inspections | [Upload reports](https://lacrosse-restaurant-inspections-upload.rivervalleydata.workers.dev/) | [Search inspections](https://lacrosse-restaurant-inspections.pages.dev/) | 5:47 a.m. daily | [Restaurant inspections](https://github.com/toddc172/lacrosse-permits/actions/workflows/restaurant-inspections.yml) |

All schedules use `America/Chicago` and account for daylight saving time. GitHub may delay or occasionally skip a scheduled run. Check Actions for successful daily completion rather than assuming publication occurred at the scheduled minute. The transfers and inspections schedules require their respective enable variables to be `true`.

## Newsroom workflow

Staff do not need GitHub or Cloudflare dashboard access, and routine database updates do not require editing HTML or replacing BLOX assets.

1. Obtain the original source report in the appropriate format. Keep its original filename and contents.
2. Open the appropriate newsroom uploader and sign in with the password supplied by an editor.
3. Select the report(s). For permits, click **Upload reports**. For transfers and inspections, review the file counts and click **Approve for next import**.
4. The uploader stores the original privately. The next successful publishing job validates and imports the data.
5. Refresh the upload history to confirm publication. Stored or queued files have not necessarily been published. Report rejected files or failed imports to an editor; do not rename or alter a rejected file to bypass validation.

An authorized editor can run the appropriate workflow manually from the **Actions** tab on the default branch (`main`). Allow at least 90 seconds after uploads before starting a manual run to account for KV propagation. Review the run summary and public reader before considering a publication complete.

## 1. Building and zoning permits

**Coverage and source reports:** City of La Crosse building permit CSVs and La Crosse County M5 permit report PDFs. County reports may contain additional source departments, which are retained and labeled appropriately. The uploader supports up to five reports per selection, with a 2 MB limit per file as implemented in the upload page.

**Public reader:** [Building and Zoning Permits Database](https://lacrosse-tribune-permits.pages.dev/). Readers can search work addresses, owners, contractors, descriptions, parcel numbers and permit numbers, filter and sort records and open permit details. The reader refreshes saved JSON once a minute while visible, preserving filters and retaining loaded data if a refresh fails. Dataset-update and successful-check timestamps are separate. Preserve the approved public headline exactly as shown; the browser title is `Building and Zoning Permits Database | La Crosse Tribune`.

**Processing:** Parser 1.4.0 separates report extraction, editorial policy, validation and dataset assembly. It supports the verified modern and legacy county report schemas, including explicit permit-number aliases. Work locations derive from the work parcel or address, not an owner's mailing address. Missing values remain unreported; zero costs remain distinct from blank costs. Mixed contractor contact blocks, private contact details and marriage-license records are excluded from the public dataset under the documented editorial rules. County counts, costs, fees and type summaries must reconcile before publication.

Permit identity is based on issuing authority and permit number, with documented rules for legacy or missing identifiers. Newer validated reports update matching permits without discarding historical records. Omission from a newer report does not automatically retract a permit. Failed validation holds the changed batch. The publisher deploys the curated JSON and reader to Cloudflare Pages and verifies the production data; only the already-public `public/permits.json` is committed back to GitHub.

**Technical documentation:** [Publishing and newsroom operations](PUBLISHING.md) · [Parser maintenance and editorial rules](MAINTENANCE.md).

## 2. Property transfers

**Coverage and source reports:** Wisconsin Department of Revenue [real estate transfer returns (RETR)](https://www.revenue.wi.gov/Pages/RETR/Home.aspx) monthly statewide CSV exports. The database retains all transfer types for six counties: Buffalo, Jackson, La Crosse, Monroe, Trempealeau and Vernon. Use the original `RETRHistoricalReportYYYYMM.csv` filename. Staff review one monthly CSV at a time before approval; the browser compresses the original for private storage.

**Public reader:** [Property Transfers Database](https://lacrosse-property-transfers-search.rivervalleydata.workers.dev/). The public Cloudflare Worker serves the reader and a read-only, paginated search API backed by Cloudflare D1. The production search path does not download the complete historical archive to a reader's browser.

**Processing:** The production importer validates source schemas, file hashes and record fingerprints, stages records privately and activates accepted months with their public summary. Repeated accepted sources do not create duplicate records. Changed versions of accepted months require editor review. A rejected source halts its processing run and remains available in private storage. Each run activates up to three new source months, subject to the application's daily usage safeguards. A normal budget pause can produce a successful workflow without activating another month; check the import summary.

The active production workflow is `property-transfers-d1.yml`. Do not restore or run the older static transfers publisher alongside D1. The legacy transfers Pages project and historical KV state may still exist; do not delete them without checking external references and recovery needs.

**Technical documentation:** [Property transfers operations, D1 architecture and recovery](property-transfers/README.md).

## 3. Restaurant inspections

**Coverage and source reports:** Original La Crosse County inspection and violation Excel workbooks (`.xlsx`). Food and recreation reports may be uploaded individually or together, including historic batches. The source reports include restaurants, taverns, lodging, pools and other regulated facilities; all facility types are retained. The uploader accepts up to 25 files per selection, 8 MiB per file and 32 MiB total.

**Public reader:** [La Crosse County restaurant inspections](https://lacrosse-restaurant-inspections.pages.dev/). Readers can search facility names, locations and violation details; use start and end calendar dates; filter by city, facility type, violations and follow-up status; sort results; and expand individual inspection records. The default view shows the 12 most recent report months, sorted by most violations. The database-range summary describes the full historical dataset, not just the filtered results. Violation counts are not a ranking of facility safety.

**Processing:** Each inspection has a stable identity comprising normalized facility name, address, city, facility type, inspection date and inspection type. A later or otherwise distinct inspection remains a separate record. Violation deduplication operates within each inspection, using the code, description, observations and corrective action. Exact repeated uploads are recognized; new conflicting source values require editor review. The source does not provide a separate inspection ID, so otherwise identical same-day inspection identities cannot be distinguished from the available fields.

The publisher rebuilds the curated historical snapshot from accepted original workbooks, checks the previously published baseline and verifies the deployed HTML and JSON. Raw spreadsheets and private import state remain in dedicated KV storage. No D1 database is required for the current implementation. The former local HTML `#admin` updater is retired in the new hosting architecture.

**Historical migration:** The first production publication on Jan. 1, 2027, reconciled 18 original workbooks to 1,124 inspections, 677 facilities and 2,847 violations covering Jan. 2, 2025-Oct. 30, 2026. These figures document the migration baseline, not a fixed requirement for subsequent imports. The initial public 12-month view displayed 540 inspections. The known overlapping-source follow-up discrepancy and blank-field corrections are documented in the database-specific README.

**Technical documentation:** [Restaurant inspections operations, validation and recovery](restaurant-inspections/README.md).

## Shared infrastructure

All three systems use one public GitHub repository and the existing Cloudflare account. Each system has its own upload Worker, private storage namespace and publishing workflow. They share account-level infrastructure without sharing source-file keys, import state or public deployment targets.

| Function | Permits | Property transfers | Restaurant inspections |
| --- | --- | --- | --- |
| Newsroom upload Worker | `lacrosse-permits-upload` | `lacrosse-property-transfers-upload` | `lacrosse-restaurant-inspections-upload` |
| Original reports and import status | Private permits KV | Private transfers KV | Private inspections KV |
| Public storage/search | Static JSON on Pages | D1 and read-only search API | Static JSON on Pages |
| Public hosting project or Worker | `lacrosse-tribune-permits` | `lacrosse-property-transfers-search` | `lacrosse-restaurant-inspections` |
| Production workflow | `daily-permits.yml` | `property-transfers-d1.yml` | `restaurant-inspections.yml` |
| Production code location | Repository root | `property-transfers/` | `restaurant-inspections/` |

The public readers use the existing provider subdomains. BLOX should embed the appropriate public reader URL, never a newsroom uploader or raw storage endpoint. Pages deployments use direct upload by the publisher rather than a separate Git-connected Pages build. Do not enable another publisher for the same resources. The existing embed templates are [permits](blox-embed.html) and [inspections](restaurant-inspections/blox-embed.html); check the deployed host and BLOX preview before changing any embed.

### Cost and capacity policy

The systems are designed for **$0 in new service charges**, using standard GitHub-hosted runners for the public repository and Cloudflare's free offerings. Account-wide quotas are shared; per-application safeguards do not guarantee unused account capacity. Monitor usage, archive growth, deployment size and search performance. Stop and review limits before accepting an upgrade or adding a paid service. See the database-specific documentation for file limits, import limits and recovery procedures.

### Security and data retention

- Keep original reports, credentials, private contact fields and import state outside the public repository and public reader. Publish only validated, approved fields.
- Staff use password-protected uploaders; repository and deployment access is restricted to authorized maintainers. Store passwords and session secrets in Cloudflare Worker secrets and publishing tokens in GitHub Actions secrets. Do not commit actual credential values or share them in screenshots or logs.
- Retain accepted original files and private publication state. Transfers and inspections disable staff deletion; permits have a documented exception for rejected, never-accepted uploads. Follow the specific recovery procedure rather than deleting source or state keys directly.
- Each workflow uses its own concurrency group to serialize production writes. KV is eventually consistent. Do not start an independent publisher or alter production state while a run is active.
- Validate source counts, schemas, record identities and publication results. Investigate rejected files and discrepancies before overriding any safeguards. A deployment followed by failed verification may leave new public content visible but unacknowledged; consult the relevant recovery instructions before retrying.

## GitHub Actions configuration (maintainers)

Configuration is under **Settings > Secrets and variables > Actions**. The following names document the production workflow contracts. Values, especially secrets, must be managed in GitHub or Cloudflare rather than written here.

| Scope | Repository variables | Repository secrets |
| --- | --- | --- |
| Shared | `CLOUDFLARE_ACCOUNT_ID` | `CLOUDFLARE_API_TOKEN` |
| Permits | `CLOUDFLARE_KV_NAMESPACE_ID`, `CLOUDFLARE_PAGES_PROJECT` | Uses shared token |
| Property transfers | `TRANSFERS_KV_NAMESPACE_ID`, `TRANSFERS_D1_DATABASE_ID`, `TRANSFERS_D1_ENABLED` | `TRANSFERS_D1_API_TOKEN` plus shared token |
| Restaurant inspections | `INSPECTIONS_KV_NAMESPACE_ID`, `INSPECTIONS_PAGES_PROJECT`, `INSPECTIONS_ENABLED` | Uses shared token |

`TRANSFERS_D1_ENABLED=true` and `INSPECTIONS_ENABLED=true` enable their scheduled production jobs. Manual runs remain available when those schedules are disabled. Enable inspections only after confirming the live reader and BLOX cutover. The inspection workflow also reads existing resource identifiers to guard against accidental cross-database deployment. Preserve shared settings when maintaining any one database. Historical variables that are no longer required by a production workflow should not be removed without reviewing their external references.

## Repository guide

| Path | Purpose |
| --- | --- |
| [`.github/workflows/`](.github/workflows/) | Three independent scheduled/manual publishing workflows |
| [`PUBLISHING.md`](PUBLISHING.md) | Permits setup, publication and newsroom operations |
| [`MAINTENANCE.md`](MAINTENANCE.md) | Permit parser maintenance, validation and approved headline |
| [`AGENTS.md`](AGENTS.md) | Repository instructions for the approved permit presentation |
| [`publish_permits.py`](publish_permits.py), [`cloudflare_client.py`](cloudflare_client.py) | Permit publisher and shared Cloudflare client |
| [`permit_data.py`](permit_data.py), [`config/`](config/) | Permit parsing entry point, reviewed municipality and report schema configuration |
| [`web/index.html`](web/index.html), [`public/permits.json`](public/permits.json) | Permit reader source and already-public validated data |
| [`cloudflare/`](cloudflare/) | Permit upload page, builder and associated tests; full deployed Worker source is not in this repository snapshot |
| [`property-transfers/`](property-transfers/) | Transfer parsers, staff Worker, D1 schema, publisher, reader/API and tests |
| [`restaurant-inspections/`](restaurant-inspections/) | Inspection parser, historical baseline manifest, publisher, staff Worker, reader and tests |

## Local testing and maintenance

Run the relevant tests before committing code changes. These checks do not require live account credentials.

**Permits** (repository root; install parser requirements first):

```sh
python -m pip install -r requirements-publisher.txt
python -m unittest discover -s tests -p test_publisher.py -q
```

**Property transfers** (from `property-transfers/`):

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
python -m unittest discover -s d1/tests -p test_d1.py -q
node tests/test_worker.mjs
node d1/tests/test_worker.mjs
```

**Restaurant inspections** (from `restaurant-inspections/`):

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node tests/test_worker.mjs
```

Regenerate the appropriate Worker assets when editing their HTML or templates. For transfers, rebuild the generated public reader/Worker with `python d1/build_worker.py` from the transfers directory. For inspections, run `python cloudflare/build_worker.py` from the inspections directory before deploying the updated uploader Worker. For permit schema or upload-page changes, follow `MAINTENANCE.md` and deploy matching components. Never deploy placeholder resource IDs from Wrangler templates.

Keep production changes scoped to the database being maintained. Preserve the public interface and editorial rules unless a change has been approved. Verify the appropriate workflow, upload history, public URL and BLOX embed after deployment. For rollback, source corrections or a failed import, follow the relevant database-specific README or publishing instructions before modifying live resources.
