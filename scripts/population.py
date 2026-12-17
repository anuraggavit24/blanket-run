"""Makes up the people in the demo. Nobody here is real: names are drawn at random.

What the numbers are set to match (so they look like Delhi, without describing anyone):
  * 6,700 people in night shelters: the shelter board's report for 16 December 2026.
  * 197 shelters, 17 for women and 19 for families: Delhi government, winter 2025-26.
  * Adults about 80% men; most aged 19 to 36, average mid-thirties: IHRN survey 2010, IGSSS 2010.
  * Families of about 5, close to half of them children, average age 6 to 7: study of 48 sheltered families, 2018.
What is our own guess: how long people stay, how often they move, how many need medicine, and the total number of cards.
"""
DAY, HOUR = 86400, 3600
CARD = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"

MEN = """Raju Suresh Ramesh Mukesh Dinesh Rakesh Mahesh Naresh Ganesh Umesh Rajesh Santosh Manoj Vinod Pramod Arvind Sanjay Ajay Vijay Anil Sunil
Pappu Guddu Munna Chhotu Bablu Pintu Sonu Monu Golu Kallu Lallan Bhola Shankar Ram Shyam Mohan Sohan Gopal Kishan Krishna Hari Om Prakash Deepak
Ashok Kailash Jagdish Harish Girish Satish Ravi Amit Sumit Rohit Mohit Vikas Vikram Arjun Karan Nandu Birju Chandan Kundan Dhiraj Niraj Pankaj
Upendra Surendra Narendra Mahendra Jitendra Dharmendra Shiv Lakhan Budhram Ramu Shambhu Bhagwan Tulsi Ghanshyam Radhe Babulal Motilal Hiralal""".split()
MEN_2 = """Salim Imran Irfan Aslam Akram Rashid Javed Firoz Nasir Wasim Shakil Jamal Kamal Iqbal Anwar Asif Arif Yusuf Yunus Ismail Ibrahim Rafiq
Shafiq Sajid Majid Zakir Shahid Khalid Naseem Guddan Mustafa Murtaza Parvez Sarfaraz Tanveer Zubair""".split()
WOMEN = """Sunita Anita Kavita Savita Babita Sangeeta Geeta Seeta Rekha Radha Meena Reena Leela Sheela Kamla Vimla Nirmala Urmila Sharda Shanti
Laxmi Parvati Durga Saraswati Ganga Jamuna Gauri Asha Usha Nisha Pushpa Champa Rani Munni Guddi Chanda Phoolmati Sumitra Savitri Gayatri Kiran
Suman Poonam Neelam Pinki Rinki Mamta Manju Madhu Sudha Maya Basanti Dulari Kanti Bimla Ramkali Sarita Lalita Malti Janki""".split()
WOMEN_2 = """Salma Shabana Rukhsana Farzana Rehana Nasreen Yasmin Parveen Shahnaz Noor Zeenat Hasina Amina Fatima Saira Najma Razia Tabassum
Shabnam Zarina Mumtaz Nagma Afsana Roshan Jameela""".split()
LAST, LAST_2 = ["Kumar", "Kumar", "Lal", "Singh", "Prasad", "Ram", "Das"], ["Khan", "Ali", "Sheikh", "Ahmed"]
LAST_W, LAST_W2 = ["Devi", "Devi", "Devi", "Kumari", "Bai"], ["Khatoon", "Bano", "Begum"]
LOOKS = """Tall|Short|Thin|Broad shoulders|Grey hair|White beard|Moustache|Curly hair|Long hair, tied back|Shaved head|Wears glasses|Walks slowly|Walks with a stick|Limps slightly|Quiet, speaks softly|Talks a lot""".split("|")
WEARS = """grey shawl|brown shawl|red cap|woollen cap|blue jacket|black jacket|green sweater|checked shirt|yellow sari|green sari|purple shawl|old army jacket|blue bag|cloth bag|small steel trunk""".split("|")
WHERE = """Tea stall near the bus stand|Labour corner by the crossing|Outside the temple lane|Near the gurdwara kitchen|Cycle stand by the market|Under the flyover|Vegetable market, loading side|Outside the station gate|Near the hospital gate|Park bench by the main road|Rickshaw stand|Wholesale market, night shift|Near the dargah lane|Footpath by the bank""".split("|")
SIZES = {"men": ("as", "am", "am", "al", "al"), "women": ("as", "as", "am", "am", "al")}


class People:
    def __init__(self, now, rnd):
        self.now, self.rnd, self.used, self.rows = now, rnd, set(), []

    def card(self):
        while True:
            n = "".join(self.rnd.choices(CARD, k=8))
            if n not in self.used:
                self.used.add(n)
                return n

    def years(self, low=18):
        top = self.rnd.choices((24, 36, 45, 59, 82), (19, 37, 22, 15, 7))[0]
        bottom = {24: 18, 36: 25, 45: 37, 59: 46, 82: 60}[top]
        return max(low, self.rnd.randint(bottom, top))

    def name(self, sex, group=None):
        r = self.rnd
        if r.random() < .03:
            return ""                                              # some people would rather not say
        second = r.random() < .22 if group is None else group
        first = r.choice((MEN_2 if second else MEN) if sex == "men" else (WOMEN_2 if second else WOMEN))
        if r.random() < .45:
            return first
        last = (LAST_2 if second else LAST) if sex == "men" else (LAST_W2 if second else LAST_W)
        return f"{first} {r.choice(last)}"

    def household(self, kind):
        """Adults as (sex, years, name), and the children's ages. They arrive, stay and move together."""
        r = self.rnd
        if kind == "men":
            return [("men", self.years(), self.name("men"))], []
        group = r.random() < .22
        if kind == "women" and r.random() < .68:
            return [("women", self.years(), self.name("women", group))], []
        parent = r.randint(21, 43)
        adults = [("women", parent, self.name("women", group))]
        if kind == "family" and r.random() < .74:
            adults.append(("men", min(60, parent + r.randint(0, 8)), self.name("men", group)))
        if kind == "family" and r.random() < .2:
            adults.append(("women", r.randint(60, 76), self.name("women", group)))
        count = r.choices((1, 2, 3, 4, 5), (22, 30, 26, 15, 7) if kind == "family" else (45, 35, 15, 5, 0))[0]
        oldest = min(17, parent - 18)
        return adults, sorted(min(oldest, int(r.triangular(0, 17, 4))) for _ in range(count))

    def stays(self, last_shelter, others, ended):
        """Where they stayed before, oldest first. Most people circle between a few nearby shelters."""
        r = self.rnd
        length = r.choices((r.uniform(.3, 7), r.uniform(7, 30), r.uniform(30, 90), r.uniform(90, 500)), (30, 36, 20, 14))[0] * DAY
        out, start = [], int(ended - length)
        out.append((last_shelter, start, 0 if ended >= self.now - DAY else int(ended)))
        for _ in range(r.choices((0, 1, 2, 3, 4, 5), (34, 27, 17, 11, 7, 4))[0]):
            end = start - r.choice((0, 0, r.uniform(1, 12), r.uniform(5, 60))) * DAY
            start = int(end - r.uniform(1, 45) * DAY)
            out.insert(0, (r.choice(others) if others and r.random() < .75 else last_shelter, start, int(end)))
        return out

    def add(self, shelter, others, adults, ages, status="here", ended=None, family="", apart=0, hospital=.02):
        """One household, all on the same path. Returns the cards made."""
        r, now = self.rnd, self.now
        path = self.stays(shelter, others, ended or now)
        numbers = [self.card() for _ in adults]
        family = family or (numbers[0] if len(adults) + apart > 1 else "")
        visits = [s[1] for s in path]
        seen = now - int(r.uniform(.2, 17) * HOUR) if status == "here" else path[-1][2]
        if status == "here" and r.random() < .003:
            seen = now - int(r.uniform(3.1, 6) * DAY)
        if status == "out" and len(visits) >= 3:                   # nearly everyone's absence is ordinary
            odd, quiet = max(2 * DAY, 1.5 * max(b - a for a, b in zip(visits, visits[1:]))), now - seen
            if odd < quiet < odd + 30 * DAY and r.random() < .985:
                visits = visits[-2:]
        near_hospital, leave = r.random() < hospital, r.random() < .08
        cards = []
        for n, ((sex, years, name), number) in enumerate(zip(adults, numbers)):
            old = years >= 60
            needs = [k for k, chance in (("medicine_daily", .3 if old else .06), ("doctor_due", .12 if old else .04), ("no_stairs", .28 if old else .02),
                                         ("wheelchair", .03 if old else .005), ("health_worker", .03)) if r.random() < chance]
            kids = ages if n == 0 else []                          # on one parent's card only, so no child is counted twice
            known, phone = r.random() < .7, r.random() < .16
            cards.append(dict(
                person_id=number, name=name, stays=sex, years=years, age="senior" if old else "adult", child_ages=kids, children=len(kids),
                needs=sorted(needs + ["near_hospital"] * near_hospital), size=r.choice(SIZES[sex]) if r.random() < .8 else "",
                looks=f"{r.choice(LOOKS)}, {r.choice(WEARS)}" if known else "", usual_spot=r.choice(WHERE) if known else "",
                contact=dict(name=r.choice(("Brother", "Sister", "Friend", "Mother", "Cousin", "Employer")), phone="00000 00000", safe=r.random() < .75) if phone
                else dict(name="", phone="", safe=False), dont_look=r.random() < .04, check_id="", shelter_id=shelter["drop_id"], shelter_name=shelter["name"],
                status=status, counted=status == "here", since=path[-1][1], last_seen=seen, visits=visits,
                leave_by=now + r.randint(1, 12) * DAY if leave and status == "here" else 0, family_id=family, family_adults=len(adults) + apart,
                history=[{"shelter": s["name"], "area": s["area"], "from": a, "to": b} for s, a, b in path], delete_after=seen + 365 * DAY, version=1))
        self.rows += cards
        return cards
