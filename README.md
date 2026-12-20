# Blanket Run

A clean blanket, a safe bed, and someone who notices if you don't come back.

Blanket Run sends blankets and warm clothes to the people in Delhi who need them most tonight, finds free beds that suit them, and checks on anyone who goes missing in between.

Built for Winter Hacks (WeMakeDevs x AWS Builder Center).

**Watch the demo (2 min 40 s): https://youtu.be/qw0eQPQcELk**

| | |
|---|---|
| ![Map of the 12 hubs and how full each is](docs/map.png) | **12 hubs, 197 shelters, 194 street areas.** The admin sees which hub has what, and what to move where |

| Plan a trip | Hub packs a bag for each stop | On the road | No signal |
|---|---|---|---|
| ![Trip plan](docs/plan.png) | ![Hub counter](docs/hub.png) | ![Delivery](docs/deliver.png) | ![Saved on the phone](docs/offline.png) |

## Contents

[The problem](#the-problem) | [Features](#features) | [How it was worked out](#how-it-was-worked-out) | [Architecture](#architecture) | [AWS services](#aws-services-and-why) | [Data](#data-model) | [What makes it work](#what-makes-it-work) | [Privacy](#who-can-see-what) | [Run it](#run-it-on-your-computer-no-aws-needed) | [Deploy it](#put-it-on-aws) | [Tests](#tests) | [Before real use](#before-real-use)

## The problem

In winter, blankets go where it is easy to drop them, not where they are needed.

- Two groups visit the same spot while another gets nobody.
- Stock sits in one place while another runs out.
- A shelter turns people away while another has free beds, and neither knows.
- When someone who always comes stops coming, nobody is told.

Blanket Run is for the people who do this work: **volunteers, hub staff, shelters, safety staff, donors** and an **admin**. Each has their own page.

## Features

| Area | What it does |
|---|---|
| Sharing out | Splits each hub's stock by need, age and how bad conditions are |
| Claims | A volunteer claims, the hub counts out, the delivery is recorded, leftovers come back |
| Trips | Up to 5 small places in one trip, in the shortest order |
| No signal | Deliveries are saved on the phone and sent later, counted once |
| Beds | Finds free beds that suit the person and holds them while the shelter answers |
| Person cards | Needs, never illnesses. Only if the person agrees |
| Safety checks | Open by themselves when someone does not arrive, or a regular stops coming |
| Donations | Anyone can book a pickup without an account |
| End of winter | Shelters give back what nobody needs. It is washed and kept |
| Forecast | Which hub is likely to run out in the next 3 nights |
| Hindi | Every shelter page and error message |

## How it was worked out

One question, again and again: what are we missing?

1. **It began as a plan for Pune,** then moved to Delhi, where the need is larger and a street survey exists.
2. **Blankets alone were not enough.** Children and adults need clothes that fit, so stock is kept by size.
3. **Some people need a bed, not a blanket.** So shelters and volunteers can find a free one.
4. **Some people disappear.** So a missed arrival, or a regular who stops coming, opens a safety check.
5. **A list of vulnerable people is dangerous.** So volunteers never browse personal details, and women-only shelters and children's homes stay unnamed until pickup.
6. **Checking stock first is not enough.** Two people can check at the same moment. So stock, place and run change together in one transaction, or not at all.

## Architecture

```mermaid
flowchart LR
  subgraph People
    V[Volunteer]
    H[Hub]
    S[Shelter]
    F[Safety person]
    A[Admin]
    D[Donor]
  end
  subgraph AWS
    W[Amplify Hosting<br/>website]
    G[API Gateway<br/>HTTP API]
    C[Cognito<br/>accounts and roles]
    L[Lambda<br/>API, Python 3.13]
    T[Lambda<br/>timer jobs]
    E[EventBridge Scheduler<br/>every minute]
    DB[(DynamoDB<br/>12 tables)]
    N[SNS<br/>messages and alerts]
    R[Amazon Location Service<br/>road distances]
    M[CloudWatch<br/>logs and alarms]
  end
  V & H & S & F & A & D --> W
  W --> G
  C -. signs tokens .-> G
  G --> L
  L --> DB
  L --> R
  L --> N
  E --> T
  T --> DB
  T --> N
  L --> M
  T --> M
  M --> N
```

Everything except the website is in one file, `template.yaml`. `deploy.sh` sets it all up and uploads the site.

### One claim, step by step

```mermaid
sequenceDiagram
  participant P as Volunteer's phone
  participant G as API Gateway
  participant L as Lambda
  participant D as DynamoDB
  participant H as Hub
  P->>G: Claim this place, with a key of its own
  G->>G: Check the sign-in token
  G->>L: Pass it on
  L->>D: Read this hub and its places
  L->>L: Work out the fair share again
  L->>D: One transaction: stock, place, run, ledger, key
  alt Nothing changed in between
    D-->>L: Saved
    L-->>P: Held for 20 minutes
    L-->>H: A volunteer is coming
  else Someone was faster
    D-->>L: Refused, nothing saved
    L->>D: Read again and retry
    L-->>P: If it is gone, offer the next place
  end
```

### The life of a run

```mermaid
stateDiagram-v2
  [*] --> CLAIMED: volunteer claims
  CLAIMED --> EXPIRED: not collected in 20 minutes
  CLAIMED --> CANCELLED: volunteer cancels
  CLAIMED --> PICKED_UP: hub counts it out
  PICKED_UP --> DELIVERED: recorded, count or leftovers to come
  PICKED_UP --> CLOSED: recorded, nothing more to do
  DELIVERED --> CLOSED: shelter confirms, hub counts leftovers in
  CLOSED --> [*]
```

### When someone does not arrive

```mermaid
flowchart LR
  A[Shelter asks for a bed] --> B{Other shelter<br/>says yes?}
  B -- no --> A
  B -- yes --> C[Person travels]
  C --> D{Arrived?}
  D -- yes --> E[Checked in]
  D -- no --> F[Safety check opens]
  F --> G[Volunteer visits the hub<br/>and shows ID]
  G --> H[Reports back]
  H --> I[Safety person closes it]
```

## AWS services, and why

| Service | Used for | Why |
|---|---|---|
| **Lambda** | One function for the API, one for timed jobs | Blankets go out in short bursts. No server sits idle |
| **API Gateway** (HTTP API) | Routes, speed limit, checking tokens | Bad requests stop before any code runs |
| **DynamoDB** | All data | Transactions with conditions stop double claims |
| **Cognito** | Accounts and roles | Passwords are never stored by this project |
| **EventBridge Scheduler** | A job every minute | Frees old claims and notices missed arrivals without anyone watching |
| **SNS** | Messages and alerts | One topic, with a filter so each person gets only their own |
| **Amazon Location Service** | Road distances for trips | Looked up once, then kept. Straight lines if it does not answer |
| **CloudWatch** | Logs and three alarms | Says so if the timer fails or stops, or the API keeps failing |
| **Amplify Hosting** | The website | HTTPS without setting up a server |
| **IAM** | Separate permissions for each function | The app cannot delete a ledger line |
| **Systems Manager** Parameter Store | The demo accounts' password | Kept out of the code |

**AWS open source and free tools:** AWS SAM, Boto3, cfn-lint, and DynamoDB Local for the race test.

**The rest of the stack:** Python 3.13, plain JavaScript with no framework and no build step, a service worker for offline use, pytest, moto, GitHub Actions, Docker.

## Data model

| Table | Holds |
|---|---|
| Hubs | Stock ready, stock in washing, position |
| Drops | Every shelter, home and street area: people, needs, what is on the way. Index by hub |
| Private | Exact addresses, kept apart from everything else |
| Runs | Claims, trips, hub-to-hub moves, and each volunteer's lock |
| Ledger | One line for every item in or out. Only added to |
| People | Person cards. Index by shelter. Delete themselves a year after the last visit |
| Moves | Requests for beds and who is travelling |
| Checks | Safety checks |
| Access | Who opened which card, and when |
| Pickups | Donations and things given back |
| Done | Requests already handled, so a repeat is not counted twice. Kept a week |
| Meta | Summaries, forecast history, saved road distances |

Each row that can be changed by two people has a version number. A write names the version it read. If the row has moved on, DynamoDB refuses the whole transaction.

## What makes it work

- **Two volunteers can never get the same blankets, and two groups can never be promised the same bed.** If one trip covers everything a place needs, the first to claim gets it. Otherwise the next volunteer is offered what is still needed. Each change reads, checks and writes in one DynamoDB transaction. If anything changed first, it is redone from fresh data.
- **Need decides the share, not who gets nothing.** People without a blanket x age weight x how cold the place is. A place that one bike can finish is finished in one trip, up to a quarter of the hub's stock. See `backend/allocator.py`.
- **Nothing used goes out unwashed.** Used items wait in washing and cannot be offered until the hub marks them clean.
- **Women are offered women-only shelters first,** then family shelters if they have children or a partner, then mixed shelters with a separate women's room, most women there first. Never a men's shelter.
- **A missed arrival is noticed the same night.** If someone with a card does not reach the next shelter, a safety check opens by itself.
- **One trip can serve five small places.** The app picks places near each other that a vehicle can finish, tries every order (at most 120) and takes the shortest. The whole trip is claimed in one transaction, but each stop is still counted on its own. Distances are by road, from Amazon Location Service. Each is looked up once and kept. If that service does not answer, the app uses straight lines and says so.
- **It works without signal.** A volunteer's run stays on their phone, and what they record is kept there and sent when signal returns, with the same key, so it counts once. Claiming always needs a connection: two offline phones cannot agree who got a place. The address leaves the phone when the run ends.
- **A claim reads one hub, not the city.** Hubs are planned separately, so a claim uses that hub's rows only. Screens share one plan worked out at most every 3 seconds. Claims always work from fresh rows.
- **A repeated tap is never counted twice.** Every change carries a key, saved in the same transaction. If the connection drops and a hub adds 50 blankets again, it gets the first answer back.
- **Nobody who goes quiet can block help.** A run not recorded within 90 minutes (30 more for each extra stop) stops counting as help on the way, and a late delivery still counts. A volunteer who can't deliver says so in one tap, without guessing a headcount. A safety check not finished within 3 hours goes back to other volunteers.
- **Families stay together.** Ticking one person ticks their family, children's ages sit on a parent's card, and a shelter is told when part of a family is elsewhere, without being told where.
- **Every item is accounted for.** Hubs count out, shelters count in, differences are flagged. The app only ever adds ledger lines and has no permission to delete one. (DynamoDB cannot fully stop an overwrite. A locked copy in S3 would.)

- **Things come in as well as go out.** Donors book a time without an account. At the end of winter one switch asks every shelter what it can give back. Volunteers collect, hubs count and wash.
- **Hubs are topped up before they run out.** A plain weighted average of the last two weeks guesses the next 3 nights, and the admin page shows how far off it has been. Tonight's needs always come first.

## Who can see what

| Role | Sees | Never sees |
|---|---|---|
| Public | Totals by hub area | Any place or person |
| Volunteer | Runs, free beds, a donor's name and address once they take that pickup, "a check is needed, visit this hub" | Any name. A women-only shelter's or children's home's name or address until it accepts, or until they have collected its items |
| Hub | Stock at every hub, the name and phone of donors booked with it | Any person in a shelter |
| Donor | Their own booking reference | Who it goes to |
| Safety person | A card, while a check on that person is open at their hub | Other cards |
| Shelter | Cards of people staying there | Other shelters' cards, or whether they exist |
| Admin | Stock, totals, card numbers in the log | Any name. Groups under 10 are left out of movement totals |

A card says what someone needs, never an illness. A name is optional and Aadhaar is never asked for. Cards delete themselves a year after the last visit.

## What is in each file

| Folder | What is in it |
|---|---|
| `backend/allocator.py` | Who gets what, and which hub should help which. Plain Python, no AWS |
| `backend/store.py` | Every change to stock, as transactions |
| `backend/people.py` | Beds, moves, person cards, safety checks |
| `backend/pickups.py` | Donations, and shelters giving back spares |
| `backend/forecast.py` | The next 3 nights |
| `backend/roads.py`, `notify.py`, `accounts.py` | Road distances, messages, signing in |
| `backend/views.py` | What each role is allowed to see |
| `backend/tick.py` | The once-a-minute timer |
| `backend/app.py` | API routes and who may use them |
| `web/` | The site. No build step. `map.js` draws the map, `hindi.js` holds the Hindi, `offline.js` and `sw.js` work without signal |
| `template.yaml` | Every AWS resource except the website |
| `scripts/` | Made-up people and places, demo accounts, website upload |
| `tests/` | `python -m pytest`. GitHub runs them on every push, with the race test also against Amazon's DynamoDB Local |

## Tests

    python -m pytest

105 tests. The ones that matter most:

- **20 people tap the same place at once,** with real threads. One gets it.
- **Random nights** of claims, losses, cancellations and returns. Every item must still be accounted for.
- **The same request sent 10 times at once** counts once.
- **Every role against every route.** Nobody reaches a page that is not theirs.
- **Private places** stay unnamed until pickup.

`.github/workflows/checks.yml` runs them on every push, and repeats the race test against DynamoDB Local. To race the app once it is on AWS: `python3 scripts/race.py`.

## The demo data

**What is real in the demo:** 194 street areas and their head counts, from the Housing and Land Rights Network's Winter Plan (October 2024), and night shelter positions on the map. **Everything else is made up by a program:** shelters, homes, people, stock, needs and conditions. Hub positions are our own proposal.

### The 45,000 made-up people

No one in the demo is real. Names are drawn at random. `scripts/population.py` sets the crowd to match what is known about Delhi:

| | In the demo | What it is matched to |
|---|---|---|
| **Tonight** | | |
| In shelters | 6,733 people in 197 shelters | 6,700 in the [shelter board's report](https://www.delhishelterboard.in/occupancy-report/) for 16 December 2026 |
| Kinds of shelter | 17 for women, 19 for families, most of the rest for men | [Delhi government, winter 2025-26](https://www.tribuneindia.com/news/delhi/govt-sets-up-250-winter-shelters-for-homeless) |
| Children, among people with cards | 8% | Follows from the kinds of shelter |
| Men, among adults with cards | 90% | Follows from the kinds of shelter |
| **The past year** (everyone with a card, 45,000 people) | | |
| Children | 20% | 20.2% of homeless people, [IHRN survey, 2010](http://www.ihrn.org.in/files/editor/Delhi%20Homeless%20Shelter%20Plan_A%20Survey%20of%20the%20Homeless%20in%20Delhi.pdf) |
| Men, among adults | 82% | About 80% male, same survey |
| Aged 19 to 36, among adults | 54% | More than half, [IGSSS study quoted by Mander and Jacob, 2010](https://hlrn.org.in/documents/Homeless_Deaths_Streets.pdf) |
| Family size | 4.7 people, 54% children | 5.4 people, 48% children, [48 families in one Delhi shelter, 2018](https://www.researchgate.net/publication/324844507_Sociodemographic_and_Economic_Characteristics_of_a_Homeless_Community_in_Delhi_India) |

Tonight has fewer women and children than the year because most shelter beds in Delhi are for men only. About 1 person in 8 in a shelter has no card, so the admin page shows 5,980 people with cards tonight, not 6,733.

**Our own guesses:** 45,000 people passing through in a year, how long they stay, how often they move, and how many need medicine or a doctor.

## Run it on your computer (no AWS needed)

    pip install -r requirements-dev.txt
    python local.py

Open http://localhost:8000. Use a private window for each extra person. On the Sign in page, any demo username works with the password `blanket`.

Or with Docker: `docker build -t blanket-run . && docker run -p 8000:8000 blanket-run`

## Put it on AWS

You do everything in the browser. Nothing to install, and no access keys to leak.

An **AWS Builder Center** profile is not enough. It cannot run anything. You need an **AWS account**, which is free to open.

1. **Create an account** at aws.amazon.com. **Sign up for AWS (new)** is the quick way: you can use the login you already have, and everything this project uses is included. It gives your project one region. Use that one. (**Advanced** lets you choose the region, such as Mumbai, but asks for a card and can take longer to activate.)
2. **Protect it.** Turn on MFA in your account settings.
3. **Set a budget alert.** Search "Budgets", create a budget, choose the zero spend template, enter your email.
4. **Open CloudShell**: the `>_` icon in the top bar. It is a terminal inside AWS, already signed in as you.
5. **Run these**, with your own GitHub address:

       git clone https://github.com/YOUR-NAME/blanket-run.git
       cd blanket-run
       bash deploy.sh

   To also get emails about safety checks and failures, use `ALERT_EMAIL=you@example.com bash deploy.sh`, then press Confirm in the email AWS sends you.

6. The last line prints your live site address. Open it on your phone. To keep it like an app, use "Add to Home screen" in the browser menu.
7. **Prove the main claim on real AWS:** `python3 scripts/race.py`. Twenty taps at once, and one claim goes through.

After a change: push to GitHub, then in CloudShell `cd ~/blanket-run && git pull && bash deploy.sh`. Demo mode and the alert email stay as they were. If the demo data is from an older version, it is replaced for you.

Start the demo data again: `python3 scripts/seed.py --reset`

### If something goes wrong

| You see | Do this |
|---|---|
| CloudShell will not open, or "account is being verified" | New accounts can need time to activate. Try again later |
| `AccessDenied` or `not subscribed` | Check the account has finished activating and the region is right |
| `ROLLBACK_COMPLETE` | Run `sam delete --stack-name blanket-run --no-prompts`, then `bash deploy.sh` |
| The site opens but shows an error | Search "CloudWatch", open Log groups, and read the newest entry in the one with `ApiLogs` in its name |

### Remove everything

    sam delete --stack-name blanket-run --region ap-south-1 --no-prompts
    aws ssm delete-parameter --name /blanket-run/demo-password

Then delete the `blanket-run` app in the Amplify console.

## A demo to record

1. **Admin:** the map opens on Azadpur, the emptiest hub. Approve a tempo. Say out loud that the 45,000 people are simulated.
2. **Two phones, Asha and Ravi:** both stay on Bike, then tap Claim on the top run under "Small places" together. Only one gets it. (By tempo the top run is big enough for both.)
3. **Asha again:** choose Kashmere Gate and Car, then "Plan a trip for me". One trip covers several places, and the page shows the distance saved. Claim it and hand it over from the hub.
4. **Full shelter:** tick Kanta, find a bed. Women-only shelters come first. Tick Geeta, and her husband is ticked too, so they are offered family shelters.
5. **Shelter with beds:** say yes, then save the arrival **without** ticking her.
6. **No signal:** with Asha holding a trip, turn on flight mode, record a stop, then turn it off. It sends itself.
7. **Safety person:** the check is already there. Open the card, see that the admin only ever sees a card number.

## Before real use

- Deploy with `DEMO=off bash deploy.sh`. While demo mode is on, anyone with the link can open every portal. Turning it off also turns on backups and delete protection, and later deploys keep it off. Start real use in a fresh project, because made-up people already loaded are not removed.
- Make real accounts with `python3 scripts/add_user.py`. It prints a password that works once.
- People can then ask for their own messages by email or SMS, at the bottom of their page. This is off in the demo, because anyone could use it to pester a stranger. **SMS in India** needs a registered sender, and a paid AWS plan. Email works straight away. WhatsApp needs a business account approved by Meta, and is not built.
- Never enter a real person until a lawyer has checked it against India's data protection law, and shelters, NGOs and people who have been homeless have agreed how it is used.
- The weights, time limits and the order women's shelters are offered are our judgement. Agree them with people who run shelters.
- Have a Hindi speaker from a shelter check `web/hindi.js`. The volunteer, hub and admin pages are in English only.
- The bed count only helps if shelters confirm it every evening.
- Cards are read through an index, but stock, ledger and places are still read whole. Fine for one city's demo, not for years of data.
- The API allows 30 requests a second, about 180 open screens. Raise it for a real city.
- Donor bookings are open to anyone. Each hub takes 25 at a time, but a real launch should add a phone check.
- The forecast learns from what was handed over, so a hub that ran out looks as if it needed less.
- Positions of places on a trip are sent to Amazon Location Service, without names or what they are. Turn it off with the `Roads` setting in `template.yaml`.
- Backups keep 35 days of history, so a removed card can still exist in a backup for that long. Tell people so.

## What's next

Food and ID help, Hindi for volunteers, and other cities.

## Credits

Code written with Claude (Anthropic). Street areas and counts: Housing and Land Rights Network, *Winter Plan*, October 2024. Night shelter positions: Delhi Urban Shelter Improvement Board. District lines: [DataMeet India community](https://github.com/datameet/maps), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), simplified. Fonts: Khand by Indian Type Foundry and Mukta by Ek Type, SIL Open Font License.
