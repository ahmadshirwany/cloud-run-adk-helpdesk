# IT Helpdesk Agent on Google Cloud

A small AI helpdesk agent that answers support questions from company guides and can propose support tickets. **A person must approve every ticket before it is created.**

> **This is a learning project.** I built it to learn how AI agents work on Google Cloud: ADK, RAG, MCP, human approval and secure deployment. All companies, people and tickets are made up. It is a demo, not production software.

## How it works

```mermaid
flowchart TD
    user([Employee])
    boss([Approver])

    subgraph run["Cloud Run: private services"]
        agent["helpdesk-agent<br/>router + 2 specialist agents"]
        mcp["ticket-mcp<br/>MCP server with ticket tools"]
        web["ticket-approval<br/>approval web page"]
    end

    gemini["Gemini<br/>answers and embeddings"]

    subgraph fs["Firestore"]
        guides[("guides")]
        pending[("pending_tickets")]
        tickets[("tickets")]
    end

    user -->|asks a question| agent
    agent -->|calls the model| gemini
    agent -->|searches| guides
    agent -->|uses tools| mcp
    mcp -->|proposes| pending
    mcp -->|reads| tickets
    boss -->|approves or rejects| web
    web -->|reads and updates| pending
    web -->|creates after approval| tickets
```

**What happens when someone asks for a ticket:**

```mermaid
sequenceDiagram
    actor E as Employee
    participant A as Agent
    participant M as MCP server
    participant F as Firestore
    actor P as Approver

    E->>A: Open a ticket, my laptop is broken
    A->>M: propose_ticket
    M->>F: Save in pending_tickets
    A-->>E: Proposed, waiting for approval
    P->>F: Approves on the approval page
    Note over F: Ticket is created in tickets
    E->>A: What tickets do I have open?
    A->>M: list_tickets
    M->>F: Read tickets
    A-->>E: Shows the approved ticket
```

## What I used

| Part | Technology | What it does here |
|---|---|---|
| Agent | Google ADK, Gemini | A router sends each question to a guides agent or a tickets agent |
| Guide search (RAG) | Gemini embeddings, Firestore vector search | Finds the 3 guide passages closest to the question |
| Ticket tools | MCP server | `list_tickets` and `propose_ticket` |
| Approval page | FastAPI, plain HTML and JavaScript | A person approves or rejects each proposal |
| Hosting | Cloud Run | Three private services that scale to zero |
| Security | IAM, Secret Manager | One service account per service, PIN stored as a secret |

## Project structure

```text
helpdesk/          The agent: router, guides agent, tickets agent
ticket_mcp/        MCP server with the ticket tools
ticket_approval/   Approval page, API and tests
scripts/           Loads the guides into Firestore
data/kb_docs/      12 sample support guides
seed_ticket.py     Adds 6 sample tickets
```

The other files in `data/` are extra sample data that the code doesn't use yet.

---

## Deploy it to your own Google Cloud

**You need:**
- A Google Cloud project with billing turned on, where you are the Owner
- [Python 3.12 or newer](https://www.python.org/downloads/)
- The [Google Cloud CLI](https://cloud.google.com/sdk/docs/install)

The commands are for **Bash** (macOS, Linux, or Git Bash on Windows). Run them all from the project folder, in the **same terminal**, because later steps use the variables from step 1.

**Cost:** the services scale to zero, so a small demo should cost very little. Set a [budget alert](https://cloud.google.com/billing/docs/how-to/budgets) first. It warns you but does not stop spending.

### 1. Set your project

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
export REGION="europe-north1"

gcloud auth login
gcloud auth application-default login
gcloud config set project "$GOOGLE_CLOUD_PROJECT"
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
```

### 2. Turn on the services

```bash
gcloud services enable aiplatform.googleapis.com run.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com
```

### 3. Create the database and the search index

The database name `hepdeskdemo` is the default in the code, so keep this spelling.

```bash
gcloud firestore databases create --database=hepdeskdemo \
  --location="$REGION" --type=firestore-native

gcloud firestore indexes composite create --database=hepdeskdemo \
  --collection-group=guides --query-scope=COLLECTION \
  --field-config=vector-config='{"dimension":"768","flat":"{}"}',field-path=embedding
```

The index can take a few minutes.

### 4. Load the sample data

```bash
python -m venv .venv
source .venv/bin/activate        # Git Bash on Windows: source .venv/Scripts/activate
pip install -r helpdesk/requirements.txt

python scripts/seed_firestore.py
python seed_ticket.py            # run once, each run adds the tickets again
```

### 5. Create one service account per service

```bash
for SA in agent-sa mcp-sa approval-sa; do
  gcloud iam service-accounts create "$SA"
done

grant() {
  gcloud projects add-iam-policy-binding "$GOOGLE_CLOUD_PROJECT" \
    --member="serviceAccount:$1@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
    --role="$2" --condition=None
}

grant agent-sa    roles/aiplatform.user     # call Gemini
grant agent-sa    roles/datastore.viewer    # read the guides
grant mcp-sa      roles/datastore.user      # read tickets, save proposals
grant approval-sa roles/datastore.user      # approve or reject
```

If a `grant` says the account does not exist, wait a minute and run it again.

### 6. Deploy the MCP server

```bash
gcloud run deploy ticket-mcp --source ./ticket_mcp --region "$REGION" \
  --service-account "mcp-sa@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
  --no-allow-unauthenticated --max-instances 2 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$GOOGLE_CLOUD_PROJECT"
```

Let only the agent call it, and save its address:

```bash
gcloud run services add-iam-policy-binding ticket-mcp --region "$REGION" \
  --member="serviceAccount:agent-sa@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
  --role="roles/run.invoker"

MCP_URL=$(gcloud run services describe ticket-mcp --region "$REGION" --format="value(status.url)")
echo "$MCP_URL"
```

### 7. Deploy the agent

```bash
gcloud run deploy helpdesk-agent --source ./helpdesk --region "$REGION" \
  --service-account "agent-sa@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
  --no-allow-unauthenticated --max-instances 1 --memory 1Gi \
  --set-env-vars "GOOGLE_GENAI_USE_ENTERPRISE=TRUE,GOOGLE_CLOUD_PROJECT=$GOOGLE_CLOUD_PROJECT,GOOGLE_CLOUD_LOCATION=global,MCP_URL=$MCP_URL/mcp"
```

### 8. Deploy the approval page

Choose a PIN. It stays hidden while you type:

```bash
read -rs -p "Approval PIN: " PIN; echo
printf '%s' "$PIN" | gcloud secrets create approver-pin --data-file=-
unset PIN

gcloud secrets add-iam-policy-binding approver-pin \
  --member="serviceAccount:approval-sa@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

gcloud run deploy ticket-approval --source ./ticket_approval --region "$REGION" \
  --service-account "approval-sa@$GOOGLE_CLOUD_PROJECT.iam.gserviceaccount.com" \
  --no-allow-unauthenticated --max-instances 1 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$GOOGLE_CLOUD_PROJECT" \
  --set-secrets "APPROVER_PIN=approver-pin:latest"
```

### 9. Open it

The services are private, so their `run.app` links return a 403. Use the Cloud Run proxy instead, with each command in its own terminal:

```bash
gcloud run services proxy helpdesk-agent --region europe-north1 --port 9090
```

```bash
gcloud run services proxy ticket-approval --region europe-north1 --port 9091
```

- **Agent:** http://localhost:9090 (choose `helpdesk`)
- **Approval page:** http://localhost:9091

Keep the agent on port 9090. It is the only port allowed in `helpdesk/Dockerfile`.

## Try it

1. Ask the agent: *"Why does my password reset link say it has expired?"* It should answer and name the guide it used.
2. Ask: *"What tickets do I have open? My email is matti.virtanen@nordicdemo.fi"*
3. Ask: *"Open a ticket for me. My email is matti.virtanen@nordicdemo.fi. Title: Laptop will not start. Description: The screen stays black. Category: hardware."* It should say the ticket is waiting for approval.
4. Open the approval page, enter your email and PIN, and approve it.
5. Ask question 2 again. The new ticket should be in the list.

## Run it on your computer

Do steps 1 to 4 above first. Your local copy uses the **real** Firestore database in your project.

Create `helpdesk/.env`:

```text
GOOGLE_GENAI_USE_ENTERPRISE=1
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=global
```

Then use three terminals. In each one, activate `.venv` and set `GOOGLE_CLOUD_PROJECT` as in step 1:

```bash
# Terminal 1: MCP server on port 8000
python ticket_mcp/server.py

# Terminal 2: agent, open the address it prints
adk web --port 9090

# Terminal 3: approval page on http://localhost:9091
pip install -r ticket_approval/requirements.txt
cd ticket_approval
APPROVER_PIN=1234 uvicorn main:app --port 9091
```

**Run the tests.** They use a fake database, so they don't touch Google Cloud:

```bash
pip install -r ticket_approval/requirements.txt -r ticket_approval/requirements-dev.txt
python -m pytest ticket_approval/tests
```

## Design choices

- **The agent can only propose.** Its ticket tool writes to `pending_tickets`, never to `tickets`.
- **Approval is a separate service.** The agent has no access to it, so it can't approve its own proposals.
- **Each service has its own account** with only the roles it needs.
- **No keys in the code.** Services use IAM to talk to each other, and the PIN is in Secret Manager.

## What I learned

- **Check and write together.** Two approvals at the same moment could create two tickets. One Firestore transaction fixed it.
- **Login tokens expire.** The agent first made its token once at startup, and tokens last about an hour. Now it gets a fresh one when it connects.
- **Cloud Run instances don't share memory.** MCP sessions could break with two instances, so I made the server stateless.
- **Three agents are more than this needs.** With three tools, one agent would be simpler, faster and cheaper. I used a router and two specialists to learn the pattern.

## Known limits

| In this demo | In a real project |
|---|---|
| The user types their own email, so anyone can ask for anyone's tickets | Company login, with the server checking who is asking |
| One shared PIN for approvers | Google login (IAP) with an approver role |
| Chat history is lost when the instance stops | A persistent session service |
| `ticket-mcp` stays out of `tickets` only because of its code | Separate databases, or an API in front of the ticket system |
| Embeddings use `us-central1` | An EU region, if the data must stay in the EU |

## Next steps

- [ ] Log every tool call
- [ ] Write an evaluation set, and use it to compare one agent with three
- [ ] Run tests and deploy with GitHub Actions

## If something goes wrong

| Problem | Try this |
|---|---|
| The build fails with a permission error | Give the build service account named in the error the role `roles/run.builder` |
| `bind` error when starting the proxy | The port is in use. For the agent, also change the port in `helpdesk/Dockerfile` and deploy again |
| `origin not allowed` in the agent chat | Open it on port 9090 |
| Guide search fails with a missing index | Wait for the index from step 3 to finish |
| The approval page returns 503 | The PIN secret isn't connected. Repeat step 8 |

See the logs of any service:

```bash
gcloud run services logs read helpdesk-agent --region europe-north1 --limit 50
```

## Clean up

Delete the three services:

```bash
for S in helpdesk-agent ticket-mcp ticket-approval; do
  gcloud run services delete "$S" --region europe-north1
done
```

The database, secret and container images stay. If you made a project only for this demo, deleting the whole project removes everything.
