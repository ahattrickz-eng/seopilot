# Online payments

Customers pay for a plan with Razorpay on the page **Subscription & Credits**. You follow everything under **Admin > Payments**.

## Set it up

1. Create a Razorpay account. In its dashboard, choose test mode and create API keys.
2. In the app, open **Admin > Settings > Payments**. Save the key ID and the key secret, and press **Test Razorpay**.
3. Choose the currency. For customers in India choose INR, **and change the plan prices too**: the standard prices are 29 and 79, so without a change you would sell a plan for ₹29.
4. Fill in **Company & invoices**: legal name, address, state, and your GSTIN if you have one.
5. In Razorpay, add a webhook. The address and the events are shown under **Admin > Payments**. Type a secret of your own there, and save the same secret in the app. This needs a public server; it does not work with `localhost`.
6. Buy a plan with one of Razorpay's test cards. Check the invoice, then refund it.
7. To go live: replace the keys with live keys, set the mode to **live**, make a new webhook in live mode, and set `ENVIRONMENT=production` on the server.

The checklist under **Admin > Payments** shows what is still missing. Never use test keys on a public server: anyone could get a paid plan with a test card.

## What happens by itself

| When | What the app does |
| --- | --- |
| A customer pays | Checks the payment with Razorpay, switches the plan on, makes the invoice and emails it |
| The customer closes the browser too early | The webhook finishes the order. Without a webhook, the app asks Razorpay itself after 3 minutes, and then less and less often for 3 days |
| A card is refused | The customer sees the failed payment and can try again |
| The same plan is renewed early | The days that are left are added to the new period |
| A paid plan is about to end | Emails 7 days before, 1 day before, and when it ended. You can switch this off in Settings |
| Money is refunded, here or in Razorpay | Makes a credit note and emails it |
| The money came in but the plan could not start, or the customer disputes the payment | Shows it under **Needs a look** |

Plans are not renewed automatically. The customer pays again each time.

## GST

- Prices include GST. The invoice shows how much of the price is tax, so the customer never pays more than the price shown.
- Customer in your state: CGST and SGST. Another state: IGST. No state given: your own state is used.
- Customer outside India: IGST, or no tax when you save an LUT number.
- No GSTIN saved: the invoice shows no GST.
- Numbers start again every April, for example `INV/2627/00001`. Test payments have their own numbers and are marked as a test.
- The app does not make e-invoices (IRN), and it does not file anything.

Ask your accountant to look at one test invoice before you go live, also at the service code (SAC) 997331.

## For developers

- `backend/app/services/payment_service.py`: orders, signature check, switching the plan
- `backend/app/services/payment_followup.py`: open orders, refunds, other webhook events, reminders, background thread
- `backend/app/services/invoice_service.py`: tax, numbers, invoice page, emails
- `backend/app/routers/billing_routes.py`: routes for customers and admins
- `backend/tests/test_billing.py`, `backend/tests/test_payments.py`: tests with a stand-in for Razorpay
