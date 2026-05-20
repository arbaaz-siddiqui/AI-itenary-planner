# WhatsApp Setup Guide

End-to-end setup for the WhatsApp integration. Takes ~30 minutes total.

## 1. Create a Twilio account (~5 min)

- Go to https://www.twilio.com/try-twilio and sign up (free trial gives you ~$15 credit, plenty for testing)
- After signing in, you'll land on the Twilio Console
- Find your **Account SID** and **Auth Token** on the dashboard. Save them.

## 2. Activate the WhatsApp Sandbox (~3 min)

- In the Twilio Console, go to: **Messaging > Try it out > Send a WhatsApp message**
- You'll see a sandbox phone number (typically `+1 415 523 8886`) and a join code (e.g. `join coffee-mountain`)
- Open WhatsApp on your phone and send the join code as a message to that number
- You'll get a confirmation that you've joined the sandbox
- Each tester needs to do this with their own phone

## 3. Local testing with ngrok (~5 min)

Before paying for hosting, verify everything works locally:

```bash
# In one terminal - start the service
cd itinerary_planner
pip install -r requirements.txt
export TWILIO_ACCOUNT_SID=ACxxx...
export TWILIO_AUTH_TOKEN=xxx...
uvicorn whatsapp_service:app --reload --port 8000

# In another terminal - tunnel public traffic to localhost
ngrok http 8000
```

ngrok prints a public URL like `https://abc123.ngrok-free.app`. Copy it.

In Twilio Console > **Messaging > Try it out > Sandbox settings**:
- Set "When a message comes in" to: `https://abc123.ngrok-free.app/whatsapp` (POST)
- Save

Now send a WhatsApp message to the sandbox number. You should get a reply.

## 4. Deploy to Render (~10 min)

Once the local flow works:

1. Push your code to GitHub (private repo is fine)
2. Go to https://render.com and sign up
3. Click **New > Blueprint** and connect your GitHub repo
4. Render reads `render.yaml` and proposes the service. Click **Apply**
5. In the service settings, set the env vars marked `sync: false`:
   - `ANTHROPIC_API_KEY`
   - `ACTIVITYLINKER_TOKEN`
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
6. Wait ~5 min for the build
7. Render gives you a URL like `https://itinerary-whatsapp.onrender.com`

In Twilio Console, update the sandbox webhook to:
`https://itinerary-whatsapp.onrender.com/whatsapp`

That's it. Send a WhatsApp message to the sandbox number; the bot will respond.

## 5. Commands users can send

- `reset` (or `new`, `restart`) — clear the conversation
- `help` — see usage instructions
- Anything else — gets routed to the agent

## Cost

- Twilio sandbox: free (testing only)
- Render starter: $7/mo with persistent disk
- Anthropic: ~$0.01-0.05 per agent turn (claude-sonnet-4-5)
- Total for a few testers: ~$10-20/mo

## Going from sandbox to production

The sandbox is fine for demos. For production:
1. Buy a real Twilio WhatsApp number (~$1-5/mo + per-message cost)
2. Get the number approved by Meta (Twilio walks you through this)
3. Set `TWILIO_WHATSAPP_FROM` to your real number
4. No code changes needed