# CST8921 Lab 6 — Code-First Static Web Delivery on Azure

Reproducible, code-driven deployment of a static site with a serverless API
(Jamstack) fronted by Azure Front Door Standard. Infrastructure, deployment,
and teardown are all done in code (Azure SDK for Python) using identity-based
auth (`DefaultAzureCredential`) — no portal clicks, no copied account keys.

## Files

| File | Purpose | Plane |
|---|---|---|
| `provision.py` | Create resource group + storage account | control / management |
| `enable_static_website.py` | Turn on static website hosting (with read-back assert) | data |
| `deploy.py` | Upload `site/` to `$web` with correct content types + cache | data |
| `cleanup.py` | Idempotent teardown of the whole resource group | control |
| `site/` | `index.html`, `config.js`, `404.html` | — |
| `api/` | Azure Functions HTTP API (`/api/visits`) backed by Table Storage | — |

## Prerequisites

- Azure subscription (Contributor/Owner), Python 3.10+, Azure CLI,
  Azure Functions Core Tools v4.

## One-time setup

```bash
az login
az account set --subscription "<YOUR_SUBSCRIPTION_ID>"

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export AZURE_SUBSCRIPTION_ID="<YOUR_SUBSCRIPTION_ID>"
export STORAGE_ACCOUNT_NAME="cst8921lab6<initials><digits>"   # 3-24 chars, lowercase, globally unique
export AZURE_RG="cst8921-lab6-rg"
export AZURE_LOCATION="canadacentral"
```

(Windows PowerShell: `$env:STORAGE_ACCOUNT_NAME="..."` etc.)

## Exact run order

```bash
# 1. Provision the account (note the WEB endpoint it prints).
python provision.py

# 2. Grant yourself the DATA-PLANE role (control-plane Contributor is NOT enough).
#    Wait 1-2 min for propagation before the next step.
az role assignment create \
  --assignee "$(az ad signed-in-user show --query id -o tsv)" \
  --role "Storage Blob Data Owner" \
  --scope "/subscriptions/$AZURE_SUBSCRIPTION_ID/resourceGroups/$AZURE_RG/providers/Microsoft.Storage/storageAccounts/$STORAGE_ACCOUNT_NAME"

# 3. Enable static website hosting (asserts the 404 path actually stuck).
python enable_static_website.py

# 4. Deploy the site. Open the WEB endpoint — counter shows "API unavailable" until step 6.
python deploy.py
```

### Serverless API (Part F)

```bash
cd api
cp local.settings.json.template local.settings.json   # uses Azurite by default
pip install -r requirements.txt
func start                                             # serves http://localhost:7071
```

`site/config.js` already points at `http://localhost:7071`. Serve the site
locally (or open the deployed page) and refresh — the counter increments.

To deploy the Function to Azure:

```bash
func azure functionapp publish <your-function-app-name>
# then set site/config.js -> https://<your-function-app>.azurewebsites.net and:
python deploy.py
```

### Front Door (Part G)

```bash
WEB_HOST="<account>.z13.web.core.windows.net"   # the WEB host from provision.py (no scheme/slash)

az afd profile create -g "$AZURE_RG" --profile-name cst8921-afd --sku Standard_AzureFrontDoor
az afd endpoint create -g "$AZURE_RG" --profile-name cst8921-afd --endpoint-name lab6site
az afd origin-group create -g "$AZURE_RG" --profile-name cst8921-afd \
    --origin-group-name og --probe-request-type GET --probe-protocol Https \
    --probe-interval-in-seconds 120 --probe-path / \
    --sample-size 4 --successful-samples-required 3 --additional-latency-in-milliseconds 50
az afd origin create -g "$AZURE_RG" --profile-name cst8921-afd \
    --origin-group-name og --origin-name storage-web \
    --host-name "$WEB_HOST" --origin-host-header "$WEB_HOST" \
    --https-port 443 --priority 1 --weight 1000 --enabled-state Enabled
az afd route create -g "$AZURE_RG" --profile-name cst8921-afd \
    --endpoint-name lab6site --route-name default \
    --origin-group og --supported-protocols Https --https-redirect Enabled \
    --forwarding-protocol HttpsOnly --link-to-default-domain Enabled

az afd endpoint show -g "$AZURE_RG" --profile-name cst8921-afd --endpoint-name lab6site   # prints the host
```

Purge the edge cache after a redeploy:

```bash
az afd endpoint purge -g "$AZURE_RG" --profile-name cst8921-afd \
    --endpoint-name lab6site --content-paths '/*'
```

## Teardown (do this — Front Door bills hourly)

```bash
python cleanup.py
# also delete the separate Function app / its resource group if you published one
```

## Origin gotcha

Front Door origin host **must** be the static website endpoint
(`<account>.z##.web.core.windows.net`), **not** the blob endpoint
(`<account>.blob.core.windows.net`). The `$web` routing only lives on the web
endpoint.
