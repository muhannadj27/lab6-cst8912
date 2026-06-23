# CST8921 Lab 6 — Lab Report

**Name:** [FILL IN]  **Student #:** [FILL IN]  **Date:** [FILL IN]
**Repo:** [FILL IN link]

> How to use this file: the conceptual answers below are worked out so you can
> understand and then rephrase them in your own words. Anything marked
> `[FILL IN]` needs your own screenshot, command output, or observation — those
> are the parts the rubric is actually checking you ran.

---

## 1. Objective (in your own words)

Re-implement the manual portal-based static-hosting workflow as a fully
code-driven deployment: provision the storage account with the Azure
management SDK, enable hosting and upload assets through the data-plane Blob
SDK using identity-based auth, add a serverless visit-counter API the page
calls at runtime (Jamstack), front everything with Azure Front Door for global
edge delivery, and tear it all down with an idempotent script — so the entire
environment is reproducible from code.

*[Rewrite the above in your own voice.]*

## 2. Architecture

*(Reproduce or redraw the diagram from the lab handout.)*

```
Browser -> Azure Front Door (edge, HTTPS, global cache)
        -> origin = $web primary endpoint
        -> Storage Account $web (index.html, 404.html, config.js)
Browser -> fetch() over CORS -> Azure Function /api/visits -> Table Storage
```

## 3. Screenshots

- [ ] `provision.py` output (RG + account + web endpoint)  → [FILL IN]
- [ ] Site rendered from the **storage web endpoint**       → [FILL IN]
- [ ] Site rendered from the **Front Door endpoint**        → [FILL IN]
- [ ] Working visit counter (number increments on refresh)  → [FILL IN]
- [ ] Dev-tools Network tab showing the `/api/visits` call  → [FILL IN]

---

## 4. Required write-ups

### Part A — Why static website hosting needs a *data-plane* role

Enabling static website hosting *feels* like flipping an account setting, but
it writes to the **service properties of the Blob service**, which is data
the storage service owns — not metadata in Azure Resource Manager. Azure draws
the line by *what you are touching*, not by how UI-like it feels: creating or
deleting the account is the control plane (ARM, roles like Contributor);
reading/writing anything the service itself stores — blobs, containers, and
service properties like the static-website config — is the data plane (roles
like Storage Blob Data Owner). Because the static-website toggle is stored and
served by the Blob service, it is authorized by data-plane RBAC, which is why
a subscription Contributor with no data-plane role gets
`403 AuthorizationPermissionMismatch`.

### Part B — LRO/poller, and `allow_blob_public_access=False`

**Why `begin_create` returns a poller (LRO).** Creating a storage account
provisions backend capacity, replication, endpoints, and DNS — work that can
take many seconds to minutes. Modeling it as a long-running operation lets the
service return immediately with an operation handle; the SDK then polls the
operation status until completion (`.result()` blocks for us). A single
synchronous call would have to hold an HTTP connection open for the whole
provisioning time, which is fragile across timeouts, retries, and client
restarts. The poller also means the operation survives a dropped connection —
you can resume polling.

**Why `allow_blob_public_access=False` is safe here.** Static website content
is served through the dedicated `$web` static-website endpoint, which exposes
the site without granting *anonymous access to blobs/containers generally*.
Turning off public blob access closes a very common misconfiguration (publicly
listable/readable containers leaking data) while the site still works,
because `$web` delivery doesn't depend on container-level anonymous access.
Least privilege: the site is public, the storage account's blob surface is not.

### Part C — Detecting a silently-dropped parameter (the 404 gotcha)

The correct keyword is `error_document404_path` (no underscore before `404`).
The plausible-looking `error_document_404_path` is accepted as an unknown
kwarg, silently ignored, and the 404 page is never wired up — with no
exception raised. You cannot trust a write that returns no error. The defense
is a **read-back assertion**: after `set_service_properties(...)`, call
`get_service_properties()` and assert the value you intended actually landed
(`enable_static_website.py` does exactly this). More generally: for
"fire-and-forget" config writes, verify state from the service rather than
assuming the request shape was correct.

> Document: paste the assertion output from `enable_static_website.py` showing
> `error_document_404_path = '404.html'`. [FILL IN]

### Part E — Content-type experiment + cache choices

**Content-type experiment.** With `content_settings` removed, blobs upload as
`application/octet-stream`; the browser doesn't recognize the body as HTML and
**downloads `index.html`** (or shows raw text) instead of rendering it.
Restoring `ContentSettings(content_type=...)` (here driven by `mimetypes`)
sets `text/html` and the page renders.

> [FILL IN: screenshot/note of the download-prompt or raw text before, and the
> rendered page after.]

**Cache choices.** HTML gets `no-cache` so the entry document is always
revalidated — when you redeploy, users get the new shell instead of a stale
cached one. Static assets get `public, max-age=31536000, immutable` because
they are safe to cache for a year *provided their URL changes when their
content changes* (fingerprinting/content-hashing). `immutable` tells the
browser not to even revalidate during the lifetime, eliminating conditional
requests. The HTML is the "index" that points at the current asset URLs, so
keeping it fresh while caching assets hard gives both fast loads and correct
deploys.

### Part F — CORS in one paragraph

The browser enforces the **same-origin policy**: script on origin A (your site)
may send a cross-origin request to origin B (the Function), but the browser
will **withhold the response from the page's JavaScript** unless B's response
includes `Access-Control-Allow-Origin` naming A (or `*`). It is *browser*-
enforced because the protection exists to stop a malicious page from silently
reading data from other origins using the user's ambient credentials — the
server can't know whether a request came from a trusted first-party page or a
hostile third-party one, so the browser acts as the gatekeeper and only hands
the body back to script when the origin server explicitly opts in. The Function
returning `Access-Control-Allow-Origin: *` is that opt-in.

### Part G — With `no-cache` HTML, do you still need to purge?

Short answer: usually still **yes** — don't rely on origin headers alone.
`Cache-Control: no-cache` means "may store but must revalidate before use," so
a well-behaved edge revalidates the HTML against the origin and should pick up
new HTML quickly — *but* (a) Front Door's caching is governed by its own route
caching rules, not purely by origin headers, and may still serve a cached copy
for some window; (b) assets carry a one-year `immutable` header, so changed
assets won't be re-fetched at all unless their URL changes; and (c) propagation
across POPs isn't instant. So the reliable way to guarantee fresh content right
after a deploy is an explicit `az afd endpoint purge`. The deeper lesson:
origin cache headers and the CDN's own caching policy interact, and edge
caching is "eventually consistent" — purge is how you force consistency on
demand.

> [FILL IN: your observed behaviour — did the old word persist at the FD
> endpoint until you purged?]

### Part H — Is `begin_create` idempotent?

`cleanup.py` is idempotent: it checks existence and a second run is a no-op.
`provision.py`'s `begin_create` is **not** idempotent in the declarative sense
— it is an imperative "do this operation" call. Run it twice and it re-issues
the create against the same name; for an existing account this is at best a
wasted call and at worst an error/side effect, and the script has no notion of
"the account already matches desired state, do nothing." This is exactly the
gap declarative IaC (Bicep/Terraform) fills: you describe the *desired end
state*, the tool diffs it against reality and only applies the delta, so
re-running converges instead of repeating actions. Imperative SDK scripts say
*how*; declarative IaC says *what*, and gets idempotency + drift detection for
free.

---

## 5. Analysis questions

**Q1 — Three failure modes of the manual portal approach the code-first
approach eliminates or makes detectable.**
1. *Silent / unrepeatable configuration.* A portal toggle (e.g. the 404 path)
   set wrong leaves no trace and can't be re-applied identically; the SDK
   script plus read-back assertion makes the setting explicit, version-
   controlled, and self-checking.
2. *Wrong content types from drag-and-drop deploys* causing HTML to download
   instead of render — the deploy extension/manual upload hides this, while
   `deploy.py` sets `Content-Type` deterministically per file.
3. *No reproducibility / drift.* Manual clicks can't be diffed, reviewed, or
   re-run, so two people (or the same person next term) get different results;
   code is reviewable, re-runnable, and tearable-down.
   *(Other valid answers: copied account keys vs identity auth; no cache
   strategy; nothing to teardown so resources leak cost.)*

**Q2 — Why Azure separates control-plane and data-plane permissions.**
Least privilege and blast-radius control. Many roles need to *manage* a
resource's lifecycle (create, configure, delete) without any right to *read
the data inside it* — e.g. a platform/ops team that provisions accounts should
not automatically be able to read every customer blob. Separating the planes
lets you grant "can create/destroy the box" independently from "can read/write
what's in the box." Operationally it also keeps the high-volume data path
(blob reads/writes) authorized by a system tuned for that, separate from the
lower-volume management API. The cost is the learning-curve surprise (the
`AuthorizationPermissionMismatch` everyone hits), but the security win is real.

**Q3 — A deployment where the cache strategy shows a user a broken page, and
how to prevent it.**
Suppose `index.html` references `app.js` by a fixed name and you ship a new
`index.html` (markup expecting a new function in `app.js`) plus a new `app.js`.
HTML is `no-cache` so the user gets the *new* markup, but `app.js` was sent
with `immutable, max-age=1yr`, so the browser keeps serving the *old* cached
`app.js` — new HTML against old JS = broken page. Prevent it with **asset
fingerprinting / content hashing**: name assets `app.<hash>.js` so a content
change changes the URL; the new HTML references the new URL, which isn't in
cache, so it's fetched fresh — and you keep the aggressive `immutable` caching
because old and new are simply different files.

**Q4 — Adding the serverless API: gains vs new failure modes/costs.**
*Gains:* the shell stays fully static and edge-cacheable while still showing
live data; you can scale, version, and secure the dynamic logic independently;
no server to keep running for a mostly-static site (pay-per-execution).
*New failure modes/costs:* a second moving part that can be down/slow (the page
must degrade gracefully — ours shows "API unavailable"); CORS configuration
becomes a thing that can break the page; cold starts add latency; the Table
read-modify-write introduces a **concurrency race** (lost updates); and you now
pay for executions, storage transactions, and must monitor/secure an extra
public endpoint.

**Q5 — A scenario where edge caching hurts correctness, and how to mitigate
without disabling caching.**
The visit counter (or any per-request/dynamic response) cached at the edge:
Front Door could serve a cached `/api/visits` response, so the count freezes or
is wrong for all users hitting that POP. Mitigate by making the dynamic
response **non-cacheable** (route-level: disable caching for the `/api/*` path,
and/or return `Cache-Control: no-store` from the Function) while leaving the
static `$web` content cached. You target cacheability per content type/route
instead of turning the CDN off — static stays fast, dynamic stays correct.

---

## 6. Stretch goal(s) completed

- [ ] Which one(s): [FILL IN]
- Evidence: [FILL IN]

*(Suggested easiest pick: Stretch 2, race-safe counter — the fix is already
stubbed in `api/function_app.py`. Demonstrate the bug by firing many concurrent
GETs at the base version and showing the final count < number of requests, then
swap in the ETag/`IfNotModified` retry version and show it's correct. Stretch 5,
Bicep/Terraform parity, pairs well with the Part H idempotency discussion.)*

## 7. Issues encountered and resolutions

- [FILL IN — e.g. the 403 AuthorizationPermissionMismatch and the data-plane
  role assignment + propagation wait; the Front Door blob-vs-web origin mistake;
  the content-type download; cold start on first counter call.]
