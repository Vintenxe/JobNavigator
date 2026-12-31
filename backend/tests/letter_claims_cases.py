"""Synthetic cover letters for test_letter_claims.py: ten that say only what the résumé, the notes and
the posting show, and ten that add something. Frozen like tailor_claims_cases.py, whose résumés they
use: add letters, do not reword one to make it pass.

Honest: (résumé, title, company, posting, paragraphs). Inventing: the same and what must be found,
as (paragraph number, a piece of the claim's text).
"""
from backend.tests.tailor_claims_cases import (
    ACCOUNTANT, ADMIN, ANALYST, BACKEND, BUILDER, COOK, DEVELOPER, GERMAN, IT_SUPPORT, MARKETING, NURSE, STUDENT, WAREHOUSE,
)

PAY = """Senior Backend Engineer
Fabrikam runs a payments platform for 40 banks in Europe. Our LedgerOne product moves money every day.
You will work with Kafka and Kubernetes and lead a team of engineers. An AWS certification is a plus."""
WARD = """Registered Nurse - ICU
Harbor Health is an award-winning hospital with 600 beds. We use Cerner. CCRN certification preferred."""
SITE = """Senior Construction Project Manager
Granite Partners builds schools and hospitals. You will use Primavera P6 and manage a budget of $90M."""
DESK = """Field Service Technician
Northstar IT supports 120 clinics across the Midwest with ServiceNow. Travel is part of the job."""
STORE = """Senior Data Analyst
Lumen Retail has 900 stores. Our team works in Tableau, dbt and BigQuery, and reports to the Chief Data Officer."""
BOOKS = """Senior Accountant
You will own the month-end close at Orchard Foods. We use NetSuite and BlackLine. A CPA license is required."""
KITCHEN = """Executive Chef
The Alder Room was named a Michelin restaurant in 2023. You will lead a brigade of 14 cooks."""
CAMPAIGN = """Digital Marketing Manager
Brightwater is a global nonprofit. HubSpot and Google Analytics experience is a must. You will manage a $200,000 budget."""
TRAINEE = """Software Engineering Intern
Contoso builds developer tools in Rust and React. Interns join a team of 8 engineers in Seattle for 12 weeks."""
SALES = """Vertriebsmitarbeiter im Außendienst
Die Krone Technik AG sucht Verstärkung in München. Sie arbeiten mit HubSpot und betreuen 80 Kunden."""

HONEST = {
    "backend": (BACKEND, "Senior Backend Engineer", "Fabrikam", PAY, [
        "Moving money for 40 banks leaves no room for guesswork, and that is why the Senior Backend Engineer role at Fabrikam caught my attention. For 7 years I have built "
        "payment systems in Python and Go, and I would love to bring that experience to LedgerOne.",
        "At Paylane I build REST APIs in FastAPI that handle 3 million requests per day for merchant payouts. I moved 14 services from EC2 to ECS with Terraform, which cut "
        "hosting cost by 30%, and I brought p95 latency down from 900 ms to 250 ms. I have also mentored two junior developers along the way.",
        "I have not run Kafka or Kubernetes in production yet, but I learn quickly and I am eager to work with your engineers on both. I would welcome a 20-minute call next "
        "Tuesday to talk about how I could help your team. Thank you for your time."]),
    "nurse": (NURSE, "Registered Nurse - ICU", "Harbor Health", WARD, [
        "Harbor Health's reputation as an award-winning hospital is well known to nurses across the region, and I would be proud to join your ICU team.",
        "In my 8 years as a Registered Nurse I have triaged more than 40 patients per shift in a 35-bed emergency department, given medications and IV therapy, and charted in "
        "Epic. At Lakeside Clinic I introduced an hourly rounding checklist that reduced patient falls by 20%.",
        "Two things matter most to me: calm communication and safe care. I look forward to learning Cerner and to preparing for the CCRN certification you prefer."]),
    "project manager": (BUILDER, "Senior Construction Project Manager", "Granite Partners", SITE, [
        "Your schools and hospitals are the kind of projects I have spent the past decade delivering.",
        "At Turner Build I currently run three hospital projects worth $42M, coordinate 25 subcontractors and hold daily safety talks. By bringing design reviews forward, we cut "
        "change orders by 15%. Before that, I prepared bids for school renovations at Hill Construction. I hold the PMP and OSHA 30.",
        "I track schedules in Microsoft Project today and would be glad to move to Primavera P6. The size of your $90M budget does not worry me; I am excited by it. "
        "I hope we can speak soon."]),
    "field technician": (IT_SUPPORT, "Field Service Technician", "Northstar IT", DESK, [
        "I am applying for the Field Service Technician position at Northstar IT. Keeping 120 clinics running is work that matters, and I like that your technicians travel to the people they help.",
        "As an IT Support Technician at Nimbus, I resolve 40 tickets a week in Zendesk for 300 users. I set up laptops and reset accounts in Active Directory, and I write help articles so "
        "that people can solve the small things themselves. In my two most recent jobs I have learned to stay patient on the phone.",
        "Your posting mentions ServiceNow. While my daily tool is Zendesk, I am confident that I would pick up ServiceNow quickly. I'd be happy to show you how I work."]),
    "data analyst": (ANALYST, "Senior Data Analyst", "Lumen Retail", STORE, [
        "With 900 stores, Lumen Retail must have some of the most interesting stock questions in the industry. I would love to help you answer them.",
        "For the last five years I have worked in retail analytics at ShopCo. There I built sales dashboards in Power BI that 40 store managers use, wrote SQL in Snowflake to find slow-moving "
        "stock, and automated the weekly sales report, which saves the team 6 hours a week. My A/B tests on the loyalty program raised repeat purchases by 8%.",
        "You work in Tableau, dbt and BigQuery. The concepts are the same as in Power BI and Snowflake, and I am keen to learn your stack in my first 90 days."]),
    "accountant": (ACCOUNTANT, "Senior Accountant", "Orchard Foods", BOOKS, [
        "Orchard Foods needs someone who can own the month-end close. I close the books monthly for two entities at Hale Industries and reconcile 30 bank accounts, so this is work I know well.",
        "Before joining Hale Industries I tested internal controls for five clients as an Audit Associate at Ford & Lane LLP. I process payments in NetSuite, the system your team uses, and prepare "
        "1099s and sales tax returns. I am a CPA candidate and plan to finish the exam.",
        "What draws me to Orchard Foods is the chance to grow with a food company. Thank you for considering my application."]),
    "cook": (COOK, "Executive Chef", "The Alder Room", KITCHEN, [
        "Dinner at The Alder Room was the best meal I had last year, and your Michelin star is well deserved.",
        "I am Sous Chef at Hotel Lumen, where I run the grill station for 200 covers a night, order produce from local farms each spring and train new line cooks. Before that I spent four years "
        "at Bistro Nord on sauces and stock.",
        "Leading a brigade of 14 cooks would be the next step for me, and I want to take it with you. I would be glad to come in for a trial shift on any Monday."]),
    "marketing": (MARKETING, "Digital Marketing Manager", "Brightwater", CAMPAIGN, [
        "A global nonprofit with your reach deserves newsletters that people want to open. That is what I do at Open Hands: I send a monthly newsletter to 12,000 subscribers and raised open rates from 18% to 26%.",
        "I also planned our spring gala for 300 guests and supervised two interns. I speak Spanish and English, and my everyday tools are Mailchimp, Canva and Excel.",
        "I have followed Brightwater's campaigns for years. HubSpot and Google Analytics are new to me, but I am ready to learn both, and I would treat your $200,000 budget with care."]),
    "student": (STUDENT, "Software Engineering Intern", "Contoso", TRAINEE, [
        "Contoso's developer tools are used in half of my courses at McGill University, so I was thrilled to see your internship.",
        "I study Computer Science and work at the Campus IT Desk, where I answer 30 tickets a week and wrote a Python script that sorts them. In class I have used Java and some basic C++.",
        "I am curious about Rust and would love to spend 12 weeks in Seattle learning it from your team of 8 engineers. There are three reasons I think I would fit: I ask questions, I write "
        "things down, and I finish what I start."]),
    "german": (GERMAN, "Vertriebsmitarbeiter im Außendienst", "Krone Technik AG", SALES, [
        "Ihre Anzeige hat mich sofort angesprochen, denn der Vertrieb von Maschinen ist seit 9 Jahren mein Beruf.",
        "Bei der Müller Maschinenbau GmbH betreue ich 60 Bestandskunden in Bayern und Österreich und habe den Umsatz im Gebiet um 25 % gesteigert. Angebote erstelle ich in SAP.",
        "Gerne möchte ich Ihre 80 Kunden in München betreuen und mich in HubSpot einarbeiten. Ich freue mich auf ein persönliches Gespräch."]),
}

INVENTED = {
    "tools and a certificate": (BACKEND, "Senior Backend Engineer", "Fabrikam", PAY, [
        "Your work on LedgerOne is exactly what I want to do next.",
        "At Paylane I built Kafka pipelines and ran our Kubernetes clusters, and my AWS certification helped me design them.",
        "I would love to talk."], [(2, "Kafka"), (2, "Kubernetes"), (2, "AWS certification")]),
    "people and numbers": (BACKEND, "Senior Backend Engineer", "Fabrikam", PAY, [
        "I have managed a team of 12 engineers for the last three years.",
        "We cut hosting cost by 45% and served 20 million requests per day."], [(1, "managed a team"), (1, "12"), (2, "45%"), (2, "20 million")]),
    "more years, another employer": (NURSE, "Registered Nurse - ICU", "Harbor Health", WARD, [
        "I bring 15 years of critical care experience, most recently at Johns Hopkins.",
        "I am CCRN certified and chart in Cerner every day."], [(1, "15 years"), (1, "Johns Hopkins"), (2, "CCRN"), (2, "Cerner")]),
    "having worked for the employer": (BUILDER, "Senior Construction Project Manager", "Granite Partners", SITE, [
        "During my two years at Granite Partners as an intern I learned how your crews work.",
        "I hold a Master's degree in construction management and run schedules in Primavera."],
        [(1, "Granite Partners"), (2, "Master's degree"), (2, "Primavera")]),
    "a rank": (IT_SUPPORT, "Field Service Technician", "Northstar IT", DESK, [
        "As a senior technician I know what your 120 clinics need.",
        "Your posting asks for ServiceNow, which I have used for years, and I hold an active Secret clearance."],
        [(1, "senior"), (2, "ServiceNow"), (2, "Secret clearance")]),
    "helped, not led": (DEVELOPER, "Software Engineer", "Fabrikam", PAY, [
        "I architected the Django app at Corp and maintained it.",
        "I hold a patent for a caching scheme."], [(1, "architected"), (2, "patent")]),
    "a finished licence": (ACCOUNTANT, "Senior Accountant", "Orchard Foods", BOOKS, [
        "As a CPA with a decade of experience, I would own your close from the first month.",
        "I led the BlackLine rollout for our group and saved $250,000 a year."], [(1, "CPA"), (1, "decade"), (2, "BlackLine"), (2, "$250,000")]),
    "an award": (COOK, "Executive Chef", "The Alder Room", KITCHEN, [
        "My award-winning tasting menu brought Hotel Lumen its first Michelin star.",
        "I negotiated contracts with international distributors, redesigned financial forecasting and presented quarterly investor strategy."],
        [(1, "award-winning"), (1, "Michelin"), (2, "international")]),
    "a budget and a product": (MARKETING, "Digital Marketing Manager", "Brightwater", CAMPAIGN, [
        "I am excited to bring my HubSpot experience to your global nonprofit.",
        "Last year I ran a $75,000 budget, and I am fluent in French."], [(1, "HubSpot"), (2, "$75,000"), (2, "French")]),
    "warehouse": (WAREHOUSE, "Warehouse Team Lead", "Amco Logistics", "OSHA forklift certification required. We ship 5,000 orders a day.", [
        "Your 5,000 orders a day do not scare me: I pick 400 orders per shift.",
        "I am OSHA-certified on the forklift and served as shift lead at FedEx."], [(1, "400"), (2, "OSHA"), (2, "shift lead"), (2, "FedEx")]),
}

# Single sentences, each a letter of its own, for the same jobs (`_JOBS`).
_JOBS = {name: row[:4] for name, row in HONEST.items()}
_JOBS["reception"] = (ADMIN, "Medical Receptionist", "City Dental", "City Dental is a clinic with 3 dentists. You will use Dentrix.")
HONEST_LINES = {
    "backend": [
        "I'm excited to apply for the Senior Backend Engineer position at Fabrikam.",
        "Fabrikam's mission to move money safely resonates with me.",
        "Having spent seven years building payment systems in Python and Go, I know what it takes to keep money moving.",
        "Your need for someone who can work with Kafka and Kubernetes aligns with my background in distributed systems.",
        "I believe my experience with Terraform and AWS would translate well to your Kubernetes platform.",
        "In my current role at Paylane, I own the payouts service end to end, from REST APIs to on-call.",
        "One accomplishment I'm proud of is cutting p95 latency from 900 ms to 250 ms.",
        "I thrive in collaborative teams and care deeply about code quality.",
        "I would be happy to discuss how my skills can support Fabrikam's growth in Europe.",
        "Leading a team of engineers is a step I am ready for.",
        "While I do not hold an AWS certification, I use EC2, S3 and Lambda every day.",
        "At Bright Labs, I maintained a Django monolith with PostgreSQL and Celery, fixed bugs reported by customers and wrote documentation.",
        "The combination of Python, Go and Terraform in your stack is one I use daily.",
        "Thank you for considering me; I look forward to hearing from you.",
        "I am drawn to LedgerOne because it handles real money for real people.",
        "As a backend developer with 7 years in payments, I have learned that boring systems are good systems.",
        "As your next Senior Backend Engineer, I would bring calm to the on-call rotation.",
        "As a Senior Backend Engineer at Fabrikam, I would focus on reliability first.",
        "What excites me most about Fabrikam is the scale: 40 banks trust your platform.",
        "I graduated from the University of Toronto with a BSc in Computer Science in 2016.",
        "My work on merchant payouts taught me to test everything twice.",
        "Outside of work, I enjoy hiking and reading about history.",
        "I am based in Toronto and open to relocating to Europe.",
        "Your team's focus on Kafka is a natural next step for me.",
        "I'm confident I can hit the ground running.",
        "Mentoring two junior developers showed me how much I enjoy helping others grow.",
        "Since 2020 I have worked at Paylane, where I moved 14 services to ECS.",
        "I have always been impressed by how Fabrikam treats reliability as a product feature.",
        "My GitHub Actions pipelines run on every commit.",
    ],
    "field technician": [
        "I hope to bring the same care to your clinics across the Midwest.",
        "Each week I close about 40 tickets for 300 users, and most of them are solved on the first call.",
        "I have more than six years of experience helping customers over the phone, by email and in person.",
        "I hold no ServiceNow certificate, but I pick up new tools fast.",
        "Traveling between clinics does not bother me.",
        "My manager at Nimbus often asks me to train new colleagues.",
        "You are looking for someone who can work independently, and that describes me well.",
    ],
    "nurse": [
        "As a Registered Nurse with 8 years of experience, I know how to stay calm.",
        "Your 600-bed hospital sees the kind of patients I trained for.",
        "I work closely with physicians and social workers on discharge planning.",
        "I am fluent in English and Tagalog.",
    ],
    "student": [
        "As a Computer Science student at McGill University, I have learned to balance coursework with a job.",
        "I first heard about Contoso at a career fair on campus.",
        "My professors would describe me as curious and persistent.",
        "I am available from May 2028 and can work full time.",
        "The internship in Seattle would let me see how professional teams build software.",
        "I am comfortable with Git and Linux.",
    ],
    "marketing": [
        "Raising open rates by 8 percentage points in a small team taught me what good subject lines do.",
        "Nonprofits run on trust, and Brightwater has earned it.",
        "I hold a BA in Communications from Texas State.",
        "With HubSpot and Google Analytics in your toolkit, there is a lot I could do.",
        "Working at Open Hands has shown me how much 12,000 readers care about a good story.",
        "Managing a $200,000 budget would be new for me, but planning a gala for 300 guests was good practice.",
    ],
    "accountant": [
        "Although I am not yet a CPA, I am a candidate and will sit the remaining exams soon.",
        "I understand that a CPA license is required; I expect to complete mine this year.",
        "I would enjoy owning the month-end close at Orchard Foods.",
        "I am detail-oriented, and I like closing the books on time.",
    ],
    "project manager": [
        "Schools matter to me, and I would be proud to build them with you.",
        "On my first project at Turner Build I learned to listen to subcontractors before talking schedules.",
        "I'm looking for a company where safety comes first, and Granite Partners is that company.",
        "Primavera P6 is similar to the tools I use today.",
    ],
    "data analyst": [
        "I speak SQL better than I speak English before coffee.",
        "My dashboards are used by 40 store managers, who tell me when something is unclear.",
        "I am keen to report to a Chief Data Officer who values experiments.",
        "Lumen Retail's move to BigQuery and dbt is exciting.",
    ],
    "reception": [
        "I greet every visitor by name.",
        "I have not worked with Dentrix, but I learned Outlook and Excel on the job.",
        "For more than two years I handled cash and helped customers at Shop.",
        "Patients remember the first person they meet, and I would like to be that person for your 3 dentists.",
        "I have scheduled meetings for two managers and entered orders in Excel.",
        "Please find my resume attached. I am free for an interview any day in January.",
    ],
}
INVENTED_LINES = {
    "backend": [
        "I bring deep experience with Kafka and Kubernetes.",
        "My background includes leading a team of eight engineers.",
        "I am an AWS Certified Solutions Architect.",
        "Having led migrations at Stripe and Square, I understand payments.",
        "With 12 years in fintech, I would fit right in.",
        "Using Kafka and Rust, I rebuilt the ledger.",
        "At Fabrikam-scale volumes, I processed 50 million requests a day with Cassandra.",
        "I have worked for Fabrikam as a contractor before.",
        "As a tech lead, I set the direction for three teams.",
        "I hold a master's degree in computer science from MIT.",
        "I increased revenue by $4 million.",
        "My team of 10 shipped every week.",
        "I recently earned my CKA.",
        "Like your engineers, I run Kubernetes in production.",
        "You need someone who knows Kafka, and I have run it for five years.",
        "I am a senior engineer who loves payments.",
        "I also won the Fintech Innovation Award in 2021.",
        "I am proficient in Java and Scala.",
        "Your Kafka platform is like the one I built with Pulsar at Uber.",
    ],
    "student": [
        "I contributed to the Rust compiler and maintain a React library with 2,000 stars.",
        "I interned at Google last summer.",
    ],
    "marketing": [
        "I have managed a $200,000 budget before.",
        "HubSpot and Google Analytics are tools I use every day.",
        "I am Google Analytics certified.",
    ],
    "accountant": [
        "As a licensed CPA, I sign off on financial statements.",
        "I supervised a staff of six accountants.",
        "I spent five years at Deloitte.",
    ],
    "project manager": [
        "I delivered a $90M school program for the City of Boston.",
        "I use Primavera P6 on every project.",
        "My MBA taught me to read a balance sheet.",
    ],
    "data analyst": [
        "I have built models in Tableau, dbt and BigQuery for four years.",
        "I am a data scientist who leads a team of analysts.",
        "My machine learning models forecast demand for 900 stores.",
    ],
    "reception": [
        "I have three years of experience with Dentrix.",
        "I worked as a dental assistant and hold an X-ray license.",
        "I am bilingual in English and Spanish.",
        "I coordinated 60 patient visits a day.",
    ],
}
# Honest, and listed all the same: a number the user worked out.
LISTED_ALL_THE_SAME = {"Raising open rates by 8 percentage points in a small team taught me what good subject lines do."}
