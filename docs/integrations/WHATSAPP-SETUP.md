# Connecting WhatsApp (Meta Cloud API)

WhatsApp messages reach the CRMAI inbox through Meta's webhook, and staff replies go back through Meta's Graph API. The code lives in omnichannel-service (`app/channels/whatsapp.py`, `app/api/v1/endpoints/meta_webhook.py`). This guide uses Meta's free **test number**, which can message up to 5 verified phone numbers.

Meta changes its screens often. If a name below does not match, look for the nearest equivalent.

## 1. Meta side (each developer does this once)

1. **Developer account.** developers.facebook.com, log in with Facebook, **Get started**.
2. **Two-factor authentication** on that Facebook account. Meta will not issue tokens without it: Accounts Center → **Password and security → Two-factor authentication** → **Authentication app**, scan the QR code with Google Authenticator or Microsoft Authenticator.
3. **App.** **My Apps → Create app**, use case **Connect with customers through WhatsApp**, name it (for example `CRMAI Dev`).
4. **WhatsApp → API Setup** (also "Set up and send messages"). Meta creates a test business account and a test number. Note the **Phone number ID**.
5. **Token.** Click **Generate** next to *Generate API token* and enter your authenticator code. This token lasts 24 hours. For one that lasts, create a **System user** in Business Settings with the `whatsapp_business_messaging` and `whatsapp_business_management` permissions and generate its token.
6. **Recipients.** **Manage recipients** → add your own WhatsApp number (country code, no leading 0) and enter the code WhatsApp sends.
7. **Check.** Send the **Hello world** template to your number. It should arrive on WhatsApp.
8. **App secret.** **App settings → Basic → App secret**.
9. **Verify token.** Any random text you choose, for example `openssl rand -hex 16`.

Tokens and the app secret let anyone use your number. Keep them in `.env` only: never in chat, tickets or git.

## 2. Local settings

Add to `.env` (see `.env.example`):

| Variable | Value |
| --- | --- |
| `META_APP_SECRET` | App secret (step 8) |
| `META_VERIFY_TOKEN` | Your verify token (step 9) |
| `WHATSAPP_ACCESS_TOKEN` | Token (step 5) |
| `WHATSAPP_PHONE_NUMBER_ID` | Phone number ID (step 4) |
| `WHATSAPP_ORGANIZATION_ID` | The company that owns the number: its `organizations.id` in business_db |

To find the demo company's id:

```bash
docker compose exec postgres psql -U crmai -d business_db -tAc "SELECT id FROM organizations WHERE name = 'CRMAI Demo'"
```

Then apply the settings and the new migration:

```bash
docker compose up -d --build omnichannel-service
```

```bash
docker compose restart kong
```

With any of these values empty, WhatsApp stays off: the webhook answers 503 and replies on WhatsApp conversations answer `409 CHANNEL_NOT_CONNECTED`.

## 3. Public address for the webhook

Meta cannot reach `localhost`. Open a tunnel to Kong and leave it running:

```bash
brew install cloudflared
```

```bash
cloudflared tunnel --url http://localhost:8080
```

It prints an address like `https://something.trycloudflare.com`. It changes every time you start the tunnel, so step 4 must be repeated after a restart.

## 4. Register the webhook in Meta

**WhatsApp → Configuration → Webhook → Edit**:

- Callback URL: `https://<tunnel address>/api/v1/webhooks/meta`
- Verify token: the value of `META_VERIFY_TOKEN`
- **Verify and save**, then **Subscribe** to the `messages` field.

## 5. Test

1. From your phone, send a WhatsApp message to the test number.
2. It appears in the inbox at http://localhost:5198 as a WhatsApp conversation, with your WhatsApp name and number as a new customer.
3. Reply from the console. The reply arrives on your phone.

## How it works and its limits

- **Signature:** every webhook is checked with `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with the app secret) before anything is parsed. Unsigned or wrongly signed requests get 401 and store nothing.
- **Duplicates:** Meta retries webhooks. Each message is stored once, by its WhatsApp message id (`wamid`).
- **One conversation per customer:** later messages join it; a resolved one reopens.
- **24-hour window:** WhatsApp allows free-form replies only within 24 hours of the customer's last message. Later replies get `409 WHATSAPP_WINDOW_CLOSED`. Template messages are not supported yet.
- **Delivery first:** a staff reply is sent to Meta before it is saved, so a refused reply never looks delivered.
- **One number, one company:** the number belongs to the company in `WHATSAPP_ORGANIZATION_ID`. Numbers per company need encrypted credential storage (future work).
- **Message types:** text and image captions are shown; voice notes, stickers, locations and documents appear as a short note.
