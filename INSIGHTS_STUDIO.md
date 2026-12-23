# Insights Studio

Interactive dashboards from files, Google Sheets, web APIs, MySQL, Google Analytics, Google Ads, Search Console, Tag Manager and the SEO audits of this app. Open it from the left menu, or at `/insights`.

## Use it

1. **Data sources → Add data source.** Choose a type, fill in the form, preview the data and save.
2. Open a data source to rename fields, correct types, or add a **calculated field**, for example `SUM(Revenue) / SUM(Orders)`.
3. Choose **Create a dashboard** on a data source to get a first dashboard from it, or **Blend** to join two to five data sources on a shared field.
4. **Dashboards → New dashboard.** Start empty, from a ready-made dashboard, or from a design file.
5. Choose **Edit** to add charts and filters, drag and resize them, and change their settings. Changes save by themselves.
6. Use **PDF**, **Share** and **Email** at the top. The menu of each chart exports CSV, Excel or PNG.

The PDF shows the page as it is on screen, so a long table shows only its visible rows. Use CSV or Excel for all rows.

## What each connection needs

| Data source | Needs |
|---|---|
| SEO Pilot data, file upload | Nothing |
| Google Sheet | A sheet that anyone with the link can view |
| Web address or API | An address on the public internet |
| MySQL | A read-only user. Private addresses are refused unless `ANALYTICS_ALLOW_PRIVATE_DATABASES=true` |
| Google Analytics, Google Ads, Search Console, Tag Manager | **Sign in with Google** (set it up once, see below), or a service account key |
| Scheduled email | SMTP settings |

Passwords and keys are stored encrypted and are never sent back to the browser.

## Set up Sign in with Google (once, by the administrator)

1. Open https://console.cloud.google.com and create a project.
2. Under **APIs & Services > Library**, enable: Google Analytics Data API, Google Analytics Admin API, Google Ads API, Google Search Console API, Tag Manager API.
3. Under **Google Auth Platform**, fill in the app name and your email address. While the app is in **Testing**, add the Google address of every person who will connect under **Audience > Test users**.
4. Under **Clients**, create a client of the type **Web application**. Add this authorized redirect URI: `http://localhost:5173/insights/google`. On a live website, use its own address: `https://YOUR-SITE/insights/google`, the same as `FRONTEND_ORIGIN` in `backend/.env`.
5. Copy the client ID and client secret. Paste them in the admin panel under **Platform settings > Google sign-in**.

For Google Ads, also open the **Google Ads API Overview** page of the project in Google Cloud and apply for **Explorer access**. Without it, Google only lets the project read test accounts. A developer token is no longer needed.

While the app is in Testing, Google ends each sign-in after 7 days, so people must sign in again. To remove that limit and open it to all customers, publish the app and pass Google's verification.

## Add a data source type

Put a module in `backend/app/analytics/connectors/` and restart. It is found by itself, and its form is built from `config_fields`.

```python
from app.analytics.connectors.base import ConfigField, Connector, register, safe_get
from app.analytics.types import Table

@register
class Orders(Connector):
    id = "orders"
    name = "Orders"
    description = "Orders from our shop."
    config_fields = [ConfigField("key", "API key", "password", secret=True)]

    def fetch(self, config, ctx):
        return Table(["Day", "Total"], [["2026-01-01", 10]])
```

Use `safe_get` for every address that a user can enter. It blocks private networks.

## Add a chart type

Call `registerChart()` in `frontend/src/components/insights/charts.jsx`, and add its id to `CHARTS` in `backend/app/analytics/widgets.py`.

## Online payments

See [PAYMENTS.md](PAYMENTS.md).
