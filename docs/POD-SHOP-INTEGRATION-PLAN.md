# POD SHOP integration plan for MOAMOA

Status: preparation only. No live supplier orders are sent by this document or by the current application.

## 1. Official API facts verified

Official developer guide: https://podshop.oopy.io/guide/dev

- Live API domain: `https://api.pod.shop`
- Development API domain: `https://dev-api.pod.shop`
- Admin API supports Basic authentication with Client ID / Client Key and Bearer access tokens.
- Admin token endpoint: `POST /ac/oauth/ext/token`
- Admin token refresh endpoint: `POST /ac/oauth/ext/token/refresh`
- Channel product list: `GET /ac/api/external/channel-products`
- Channel product detail: `GET /ac/api/external/channel-products/{channelProductId}`
- Design templates: `GET /ac/api/external/channel-products/{channelProductId}/design-templates`
- Option variants: `GET /ac/api/external/{channelProductId}/{designTemplateId}/variants`
- Option detail: `GET /ac/api/external/{channelProductId}/{designTemplateId}/options`
- Admin order submission: `POST /ac/api/external/orders`
- Order lookup: `GET /ac/api/external/orders/{orderCode}`
- Order list: `GET /ac/api/external/orders`
- Customer-specific User API token: `POST /ac/oauth/external/{storeCustomerId}`

The order API expects a unique MOAMOA `orderCode`, a unique `storeCustomerId`, shipping address, and one or more order entries. Each entry requires a POD SHOP `projectId` and quantity. The guide describes projectId as the unique product/cart item obtained using channel product, design template, and option variant identifiers.

Documented order states include RECEIVED, IN_PRODUCTION, WAITING_FOR_SHIPPING, SHIPPED, IN_DELIVERY, DELIVERY_COMPLETED, and CANCELLED. Item entries also expose per-item status and may expose carrier / invoice information.

## 2. Credential handling

Required after POD SHOP approves the self-built mall integration and issues credentials:

- Client ID
- Client Key / Client Secret
- Confirmed development and production access
- Confirmed channel identifier / account binding
- Any IP allowlist, callback, webhook signing, rate-limit, or payment-balance requirements

Secrets must be stored only as Supabase Edge Function secrets. Never put Client Key, access token, refresh token, or service-role key in GitHub files, website JavaScript, manager app settings, or customer-visible data.

The manager app must never display or export supplier credentials.

## 3. Product mapping required

MOAMOA products will need an explicit mapping to the supplier's product configuration:

- MOAMOA product UUID and SKU
- POD SHOP channelProductId
- POD SHOP designTemplateId
- POD SHOP option variant identifiers / selected option mapping
- POD SHOP projectId for the configured design/customer project, where the API workflow requires one
- Supplier unit cost and currency
- Mapping verification timestamp and active state

Do not assume MOAMOA's current free-form option names map directly to POD SHOP option variants. Resolve and validate each selected combination against POD SHOP's returned variant data before any order can be submitted.

## 4. Order submission safeguards

The future adapter must:

1. Accept only a MOAMOA order whose payment state is confirmed as paid.
2. Require an assigned active supplier and complete product/variant mapping for every item.
3. Require complete recipient name, phone, postcode, address, and address detail.
4. Use a deterministic supplier order code derived from the MOAMOA order/job identifier.
5. Persist a submission attempt and idempotency key before the network call.
6. Never retry an ambiguous timeout blindly. First query POD SHOP by the same orderCode to avoid duplicate production.
7. Store POD SHOP order IDs/references and raw status snapshots with sensitive address fields excluded from logs.
8. Move the internal fulfillment job to submitted only after POD SHOP confirms order acceptance.
9. Keep failed or ambiguous submissions in an issue/reconciliation state for manual review.
10. Never submit a real order until the operator explicitly enables live mode and confirms the supplier's production/payment terms.

## 5. Status synchronization

Use both webhook notifications and scheduled order polling. The official guide warns that webhook delivery can be missed, so webhook-only synchronization is insufficient.

| POD SHOP | MOAMOA |
|---|---|
| RECEIVED | submitted |
| IN_PRODUCTION | producing |
| WAITING_FOR_SHIPPING | ready_to_ship |
| SHIPPED / IN_DELIVERY | shipped |
| DELIVERY_COMPLETED | delivered |
| CANCELLED | issue / manual cancellation review |

For split shipments, update per-item fulfillment jobs and only advance the customer-facing order when every item has reached the corresponding milestone.

## 6. Questions to confirm with POD SHOP before implementation

- Is the submitted self-built mall application approved, and is API access enabled?
- Are development credentials available, and can they be tested without creating a paid production order?
- What exact API sequence creates or resolves the `projectId` for a fixed design and selected option variant?
- Does `productSellPrice` accept a number or array in the order-entry payload? The guide's parameter table and example are inconsistent.
- What is the exact webhook event schema, signature/authentication method, retry policy, and event identifier?
- Can order status and tracking be polled by MOAMOA orderCode?
- How are supplier production cost, shipping cost, and required account balance/payment handled?
- What are rate limits, cancellation cutoffs, and address-change rules?


## 8. Current onboarding status (2026-12-01)

- MOAMOA operator reports that POD SHOP account approval was received.
- This is currently treated as account approval only. Developer API access, API credentials, and development/production environment permissions have not yet been verified.
- The live Supabase project currently has no rows in `moamoa_suppliers`; the POD SHOP supplier record has not yet been registered in the manager.
- Do not mark the supplier as `approved_dev`, `test_passed`, or `production_approved` until the corresponding access and tests are independently confirmed.

### Important API documentation discrepancy to resolve

The current public POD SHOP shop-integration page advertises a simplified D2C flow using:
- Bearer API key
- `POST /v1/orders`
- `POST /webhooks/register`
- `order.fulfilled` and `shipment.updated` webhook events

The detailed developer guide currently documents a different Admin API flow using:
- Basic Client ID / Client Key to obtain an access token
- `/ac/api/external/channel-products`
- `/ac/api/external/orders`
- a separate User API token flow

These must not be mixed. Before writing the production adapter, POD SHOP must confirm which API specification and base URL are enabled for this approved MOAMOA account, and provide the matching development API reference. The public overview is not sufficient to infer request schemas or authentication details.

### Immediate onboarding checklist

1. Sign in to the approved POD SHOP admin account.
2. Look for Developer / API / 자사몰 연동 settings and check whether a development key can be issued.
3. Record the API product/version, development base URL, credential type, and channel/store identifier.
4. Ask POD SHOP whether API access is enabled by the account approval or requires a separate developer/API approval.
5. Confirm a read-only product catalogue test is available without creating a billable production order.
6. Store issued credentials only in Supabase Edge Function secrets; never paste secret values into GitHub or chat.
7. Register POD SHOP as an active supplier in MOAMOA only after the operator confirms the supplier contact and account details.

No real order submission, production charge, or live-mode activation is permitted until the operator explicitly approves it.

## 9. Release gates

- Gate A: supplier account approval and written API access confirmed.
- Gate B: the API specification/version and development credentials are confirmed and stored as Supabase secrets; read-only product discovery tested.
- Gate C: product mappings verified and projectId workflow tested in development.
- Gate D: order submission tested only with a supplier-approved test/sandbox order.
- Gate E: webhook + polling reconciliation and duplicate-submission tests pass.
- Gate F: operator explicitly approves production mode.

Until all applicable gates pass, MOAMOA remains in manual supplier handoff mode. Internal fulfillment job creation is not the same as an order being transmitted to POD SHOP.
