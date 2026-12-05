# Connecting Amazon's Selling Partner API (SP-API)

SP-API is Amazon's own data service for sellers. Once you have an Amazon.in seller account it costs nothing
(Amazon dropped its planned SP-API fees in May 2026), and the app uses it for live data straight from Amazon:

| What the app gets | Where it shows |
|---|---|
| Title, brand, photo, package size and weight | Discovery, product pages |
| Best Seller Rank (overall and in the subcategory) | Discovery, scores, trends |
| Buy Box price and number of sellers | Discovery, competition, scores |
| Amazon's own fee estimate for an ASIN at your price | Profitability → **Use Amazon's fee estimate** |

What SP-API does **not** give, so Keepa stays useful as an optional extra:

- **No history.** Each call is one reading. The app keeps every reading, so price and rank trends build up each
  time you click **Refresh tracked products** (Phase 7 will do this on a schedule). Keepa has years of history at once.
- **No best-seller lists or category tree.** You search by keyword (optionally inside one Amazon category ID).
- **No review counts or star ratings.**

The app never scrapes Amazon. Until the three keys below are set, SP-API stays off and the app keeps using Keepa
(if you have a key) or the simulated demo data.

---

## Step 1: register as an Amazon.in seller

1. Go to https://sell.amazon.in and click **Start selling**. Sign up with a new or existing Amazon account.
2. Keep these ready: your **PAN**, **GSTIN** (needed for most product categories), a **bank account** for payouts,
   your address, and a phone number for OTPs.
3. Fill in your business details, store name and tax details, then complete identity verification.
4. Amazon.in charges no monthly subscription for a seller account; you pay fees only when you sell.

You don't need any products listed to use SP-API for research.

## Step 2: register as a private SP-API developer

This tells Amazon you are building a tool for your own business only ("private developer"), which is the
simplest kind of access.

1. Sign in to **Seller Central** (https://sellercentral.amazon.in).
2. Open the menu → **Apps and Services** → **Develop Apps**.
3. Fill in the developer profile:
   - **Data access:** choose *Private Developer: I build application(s) that integrate my own company with Amazon Services APIs*.
   - **Roles:** tick **Product Listing** (catalogue data) and **Pricing** (prices and fee estimates).
     No roles with customers' personal data are needed.
   - **Use case:** for example, *"Internal product research tool for my own Amazon.in seller account. Reads catalogue
     details, competitive prices and fee estimates for ASINs I am considering selling. No customer data."*
   - **Security controls:** answer honestly. The app stores keys only as encrypted Vercel environment variables and
     keeps no customer data.
4. Accept the policies and click **Register**. Amazon reviews it and replies by email, usually within a few days.
   If they ask for more information, reply within 5 days or the request closes.

## Step 3: create the app and get your three keys

1. When the profile is approved, go back to **Develop Apps** and click **Add new app client**.
2. Name it, for example `Opportunity Intelligence`, choose **API type: SP API**, tick the same roles
   (**Product Listing**, **Pricing**) and save.
3. Next to the app, click **View** under *LWA credentials*. Copy the **Client identifier** and **Client secret**.
4. Click the arrow next to **Edit App** → **Authorize**, then **Authorize app**. Amazon shows a **refresh token**
   (it starts with `Atzr|`). Copy it now. This is "self-authorisation": your app reading your own account.

Treat all three like passwords: anyone with them can read your seller data.

## Step 4: add the keys to Vercel

1. In Vercel, open the **aoi-backend** project → **Settings** → **Environment Variables**.
2. Add these three (Environment: Production, and Preview if you want previews to use live data):

   | Name | Value |
   |---|---|
   | `SP_API_CLIENT_ID` | The Client identifier from Step 3 (starts with `amzn1.application-oa2-client.`) |
   | `SP_API_CLIENT_SECRET` | The Client secret from Step 3 |
   | `SP_API_REFRESH_TOKEN` | The refresh token from Step 3 (starts with `Atzr|`) |

   These are already set correctly for Amazon.in and normally need no change:
   `SP_API_MARKETPLACE_ID` = `A21TJRUUN4KGV` and `SP_API_ENDPOINT` = `https://sellingpartnerapi-eu.amazon.com`
   (Amazon serves India from its Europe endpoint).
3. Redeploy the backend (Deployments → **⋯** → **Redeploy**).
4. In the app, open **Data sources**: *Amazon Selling Partner API* should say **Connected**.

## Using it

- **Discovery → Data source → Amazon SP-API.** Use *Keyword search*, or *Product finder* with search words plus
  price, rank, seller and weight limits. Optionally limit to one Amazon category ID (the number after `node=` in an
  Amazon.in category link).
- **Refresh tracked products** with SP-API selected takes a new reading of every product found through SP-API.
  Each refresh adds a point to its price and rank history.
- **Profitability → pick a product → Use Amazon's fee estimate** fills the fee boxes with Amazon's own referral,
  closing and (for FBA) fulfilment fees for that ASIN, price and channel. For Easy Ship and Self Ship Amazon's estimate
  covers referral and closing fees; delivery charges still come from your fee schedule. Ask again after changing the price.

## If something goes wrong

| Message | What it means |
|---|---|
| *Login with Amazon rejected the SP-API credentials* | One of the three keys is wrong or has a space at the end. A refresh token stops working if you remove the app's authorisation; authorise again to get a new one. |
| *SP-API refused access (HTTP 403)* | The app is missing the **Product Listing** or **Pricing** role. Add it to the developer profile and app, then authorise again and use the new refresh token. |
| *SP-API rate limit reached* | Amazon limits calls per second. The app spaces its calls, but a very large run can still hit it. Wait a minute and try a smaller run. |
| *Amazon could not estimate fees* | Amazon has no fee data for that ASIN (for example, it is not sold on Amazon.in). |

Official guides: [Register as a private developer](https://developer-docs.amazon.com/sp-api/docs/register-as-a-private-developer) ·
[Self-authorisation](https://developer-docs.amazon.com/sp-api/docs/self-authorization) ·
[Endpoints](https://developer-docs.amazon.com/sp-api/docs/sp-api-endpoints) ·
[Marketplace IDs](https://developer-docs.amazon.com/sp-api/docs/marketplace-ids)
