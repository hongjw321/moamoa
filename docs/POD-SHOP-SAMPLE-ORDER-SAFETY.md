# POD SHOP sample order vs API test — MOAMOA operations

## Important distinction

A POD SHOP **sample order is a real supplier order**, not a harmless API sandbox test. If a sample order is placed and its production cost is paid, assume it may enter the supplier's production queue unless POD SHOP confirms otherwise.

An API sandbox/test credential is a separate environment. It must be explicitly issued and documented by POD SHOP. Do not use the sample-order checkout as a substitute for an API test.

## If a sample order was placed by mistake

1. Open the POD SHOP account immediately and locate the sample order detail.
2. Record the order number, placed time, payment state, and current production state.
3. Use an available cancellation action if the order detail provides one.
4. If no cancellation action is visible, contact POD SHOP support immediately and request a production hold and cancellation/refund review.
5. Ask support to confirm in writing whether production has started and whether any production or shipping charge is non-refundable.
6. Do not place another sample order while the first request is being reviewed.

Suggested support message:

> I mistakenly placed and paid for a sample order because I understood it to be an API test order. I have just placed it and would like to request an immediate production hold and cancellation/refund review before production begins. Please confirm the current production status, whether cancellation is still possible, and the refund amount/timing. Order number: [enter order number].

Do not assume a cancellation or refund is approved until POD SHOP confirms it.

## Safe MOAMOA API test sequence

1. Obtain written confirmation that developer/API access is enabled for the MOAMOA account.
2. Obtain the exact API version, development base URL, authentication method, and development credentials.
3. Confirm that the environment is a sandbox and that catalogue/product reads do not create a billable order.
4. Test authentication and read-only catalogue/product/option retrieval first.
5. Test project/design/variant mapping without submitting an order.
6. Only use a supplier-approved test-order endpoint or sandbox fixture for order submission.
7. Keep live production credentials and live order submission disabled until the operator explicitly approves production activation.

## Credential and cost safety

- Never put API secrets, access tokens, refresh tokens, or service-role keys in GitHub, browser JavaScript, the Windows manager settings, screenshots, or chat.
- Store supplier credentials only as Supabase Edge Function secrets after the API version is confirmed.
- A paid sample order, a sandbox API test, and a live customer order are three different things.
- Internal MOAMOA fulfillment-job creation is not proof that an order was sent to POD SHOP.
- Never retry an order submission after an ambiguous timeout until the supplier order can be queried by the same idempotency/order code.

## Current MOAMOA state

As of 2026-12-01, the operator reported account-level approval only. API credentials and the enabled API specification have not been verified. MOAMOA remains in manual supplier handoff mode; no live supplier orders are submitted.
