# Blanket Run

A clean blanket, a safe bed, and someone who notices if you don't come back.

Blanket Run sends blankets and warm clothes to the people in Delhi who need them most tonight, finds free beds that suit them, and checks on anyone who goes missing in between.

Built for Winter Hacks (WeMakeDevs x AWS Builder Center).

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

## What makes it work

- **Two volunteers can never get the same blankets, and two groups can never be promised the same bed.** If one trip covers everything a place needs, the first to claim gets it. Otherwise the next volunteer is offered what is still needed. Each change reads, checks and writes in one DynamoDB transaction. If anything changed first, it is redone from fresh data.
- **Need decides the share, not who gets nothing.** People without a blanket x age weight x how cold the place is. A place that one bike can finish is finished in one trip, up to a quarter of the hub's stock. See `backend/allocator.py`.
- **Nothing used goes out unwashed.** Used items wait in washing and cannot be offered until the hub marks them clean.
- **Women are offered women-only shelters first,** then family shelters if they have children or a partner, then mixed shelters with a separate women's room, most women there first. Never a men's shelter.
- **A missed arrival is noticed the same night.** If someone with a card does not reach the next shelter, a safety check opens by itself.
- **One trip can serve five small places.** The app picks places near each other that a vehicle can finish, tries every order (at most 120) and takes the shortest. The whole trip is claimed in one transaction, but each stop is still counted on its own. Distances are straight lines, not roads.
- **A repeated tap is never counted twice.** Every change carries a key, saved in the same transaction. If the connection drops and a hub adds 50 blankets again, it gets the first answer back.
- **Nobody who goes quiet can block help.** A run not recorded within 90 minutes (30 more for each extra stop) stops counting as help on the way, and a late delivery still counts. A volunteer who can't deliver says so in one tap, without guessing a headcount. A safety check not finished within 3 hours goes back to other volunteers.
- **Families stay together.** Ticking one person ticks their family, children's ages sit on a parent's card, and a shelter is told when part of a family is elsewhere, without being told where.
- **Every item is accounted for.** Hubs count out, shelters count in, differences are flagged. The app only ever adds ledger lines and has no permission to delete one. (DynamoDB cannot fully stop an overwrite. A locked copy in S3 would.)

## Who can see what

| Role | Sees | Never sees |
|---|---|---|
| Public | Totals by hub area | Any place or person |
| Volunteer | Runs, free beds, "a check is needed, visit this hub" | Any name. A women-only shelter's or children's home's name or address until it accepts, or until they have collected its items |
| Hub | Stock at every hub | Any person |
| Safety person | A card, while a check on that person is open at their hub | Other cards |
| Shelter | Cards of people staying there | Other shelters' cards, or whether they exist |
| Admin | Stock, totals, card numbers in the log | Any name. Groups under 10 are left out of movement totals |

A card says what someone needs, never an illness. A name is optional and Aadhaar is never asked for. Cards delete themselves a year after the last visit.

## How it fits together

    Browser -> Amplify Hosting (website)
            -> API Gateway -> checks the Cognito sign-in -> Lambda (Python) -> DynamoDB
    EventBridge Scheduler -> a second Lambda, every minute -> frees claims and beds, notices missed arrivals,
                             reopens stuck checks -> SNS emails the safety person (no personal details)
    CloudWatch alarms -> email if the timer fails or stops, or the API keeps failing

| Folder | What is in it |
|---|---|
| `backend/allocator.py` | Who gets what, and which hub should help which. Plain Python, no AWS |
| `backend/store.py` | Every change to stock, as transactions |
| `backend/people.py` | Beds, moves, person cards, safety checks |
| `backend/views.py` | What each role is allowed to see |
| `backend/tick.py` | The once-a-minute timer |
| `backend/app.py` | API routes and who may use them |
| `web/` | The site. No build step. `map.js` draws the map, `hindi.js` holds the Hindi |
| `template.yaml` | Every AWS resource except the website |
| `scripts/` | Made-up people and places, demo accounts, website upload |
| `tests/` | `python -m pytest` |

## Run it on your computer (no AWS needed)

    pip install -r requirements-dev.txt
    python local.py

Open http://localhost:8000. Use a private window for each extra person.

## Put it on AWS

You do everything in the browser. Nothing to install, and no access keys to leak.

1. **Create an account** at aws.amazon.com. Pick the **Free plan**. If offered "new" or "advanced" sign-up, choose **advanced**, because it lets you pick the Mumbai region.
2. **Protect it.** Click your account name (top right), Security credentials, and turn on MFA.
3. **Set a budget alert.** Search "Budgets", create a budget, choose the zero spend template, enter your email.
4. **Choose the region** at the top right: Asia Pacific (Mumbai), `ap-south-1`.
5. **Open CloudShell**: the `>_` icon in the top bar. It is a terminal inside AWS, already signed in as you.
6. **Run these**, with your own GitHub address:

       git clone https://github.com/YOUR-NAME/blanket-run.git
       cd blanket-run
       bash deploy.sh

   To also get emails about safety checks and failures, use `ALERT_EMAIL=you@example.com bash deploy.sh`, then press Confirm in the email AWS sends you.

7. The last line prints your live site address. Open it on your phone.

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
6. **Safety person:** the check is already there. Open the card, see that the admin only ever sees a card number.

## Before real use

- Deploy with `DEMO=off bash deploy.sh`. While demo mode is on, anyone with the link can open every portal. Turning it off also turns on backups and delete protection, and later deploys keep it off. Start real use in a fresh project, because made-up people already loaded are not removed.
- Add a normal sign-in page. Only the one-click demo accounts exist today.
- Never enter a real person until a lawyer has checked it against India's data protection law, and shelters, NGOs and people who have been homeless have agreed how it is used.
- The weights, time limits and the order women's shelters are offered are our judgement. Agree them with people who run shelters.
- Have a Hindi speaker from a shelter check `web/hindi.js`. Error messages are still in English.
- The bed count only helps if shelters confirm it every evening.
- Cards are read through an index, but stock, ledger and places are still read whole. Fine for one city's demo, not for years of data.
- The API allows 30 requests a second, about 180 open screens. Raise it for a real city.
- All alerts go to one email address. Each hub's safety person should get their own.
- Backups keep 35 days of history, so a removed card can still exist in a backup for that long. Tell people so.

## What's next

Returning spare stock at the end of winter, real road distances for trips, food and ID help, and other cities.

## Credits

Code written with Claude (Anthropic). Street areas and counts: Housing and Land Rights Network, *Winter Plan*, October 2024. Night shelter positions: Delhi Urban Shelter Improvement Board. District lines: [DataMeet India community](https://github.com/datameet/maps), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), simplified. Fonts: Khand by Indian Type Foundry and Mukta by Ek Type, SIL Open Font License.
