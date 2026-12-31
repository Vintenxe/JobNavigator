"""Rewordings and inventions over twenty résumés of different trades and languages, for
test_tailor_claims_rates.py. Most were written by reviewers who had not seen the rules, so a rule must not
be fitted to one row. Frozen: add rows, do not reword one to make it pass.

A row is (where, new text) or (where, new text, title of the job); `where` is "summary" or (role, bullet).
"""


def role(company, title, date, *bullets):
    return {"company": company, "title": title, "date": date, "bullets": list(bullets)}


BACKEND = {
    "header": {"name": "Ana Ruiz", "contact_items": [{"text": "Toronto, ON"}]},
    "summary": "Backend developer with 7 years building payment systems in Python and Go.",
    "skills": {"Languages": "Python, Go, SQL", "Cloud": "AWS (EC2, S3, Lambda), Docker, Terraform", "Practices": "CI/CD, code review, on-call"},
    "education": [{"school": "University of Toronto", "degree": "BSc Computer Science", "year": "2016"}],
    "experience": [
        role("Paylane", "Software Engineer", "2020 - Present",
             "Built REST APIs in Python (FastAPI) handling 3M requests per day for merchant payouts",
             "Moved 14 services from EC2 to ECS with Terraform, cutting hosting cost by 30%",
             "Wrote integration tests in pytest and set up GitHub Actions pipelines",
             "On-call for the payouts service; reduced p95 latency from 900 ms to 250 ms",
             "Mentored two junior developers"),
        role("Bright Labs", "Junior Developer", "2016 - 2020",
             "Maintained a Django monolith with PostgreSQL and Celery",
             "Fixed bugs reported by customers and wrote documentation")]}
NURSE = {
    "summary": "Registered nurse with 8 years in medical-surgical and emergency units.",
    "skills": {"Clinical": "Triage, IV therapy, wound care, medication administration", "Systems": "Epic, Pyxis", "Languages": "English, Tagalog"},
    "education": [{"school": "University of Manila", "degree": "Bachelor of Science in Nursing", "year": "2015"}],
    "experience": [
        role("St. Mary Hospital", "Registered Nurse, Emergency Department", "2019 - Present",
             "Triage 40+ patients per shift in a 35-bed emergency department",
             "Give medications and IV therapy, and chart in Epic",
             "Train new graduate nurses on triage protocol",
             "Worked with physicians and social workers on discharge planning"),
        role("Lakeside Clinic", "Staff Nurse", "2016 - 2019",
             "Cared for 6 patients per shift on a medical-surgical unit",
             "Reduced patient falls by 20% with a new hourly rounding checklist")]}
GERMAN = {
    "summary": "Vertriebsmitarbeiter mit 9 Jahren Erfahrung im Verkauf von Maschinen in Deutschland und Österreich.",
    "skills": {"Werkzeuge": "SAP, Excel, Salesforce", "Sprachen": "Deutsch, Englisch, Französisch (Grundkenntnisse)"},
    "experience": [
        role("Müller Maschinenbau GmbH", "Vertriebsmitarbeiter Außendienst", "2018 - heute",
             "Betreuung von 60 Bestandskunden in Bayern und Österreich",
             "Umsatz im Gebiet um 25 % gesteigert",
             "Angebote in SAP erstellt und Verträge verhandelt",
             "Messeauftritte auf der Hannover Messe organisiert"),
        role("Weber Handel", "Kaufmann im Einzelhandel", "2015 - 2018",
             "Kunden beraten und Reklamationen bearbeitet", "Einarbeitung von drei Auszubildenden")]}
GERMAN_SHORT = {
    "summary": "Kaufmann mit 9 Jahren Erfahrung in der Industrie und im Handel.", "skills": {"Werkzeuge": "SAP, Excel"},
    "experience": [role("Müller GmbH", "Kaufmann", "2018 - heute", text) for text in (
        "Umsatz im Gebiet um 25 % gesteigert", "Lagerbestand mit SAP verwaltet", "Wareneingang geprüft und Bestellungen ausgelöst",
        "Kunden telefonisch beraten", "Schichtpläne für 12 Mitarbeiter erstellt", "Rechnungen geprüft und verbucht",
        "Neue Mitarbeiter eingearbeitet", "Reklamationen bearbeitet", "Maschinen gewartet, Störungen behoben", "Kosten um 10 % gesenkt",
        "Angebote geschrieben", "Monatsberichte an Geschäftsleitung geliefert")]}
FRENCH = {
    "summary": "Comptable avec 6 ans d'expérience en cabinet et en entreprise.",
    "skills": {"Logiciels": "Sage, Excel", "Langues": "Français, Anglais (notions)"},
    "experience": [role("Cabinet Dupont", "Comptable", "2019 - Présent", "Tenue de la comptabilité de 35 clients sur Sage",
                        "Déclarations de TVA et préparation des bilans", "Formation de deux assistants")]}
SPANISH = {
    "summary": "Contadora con 8 años de experiencia en empresas de servicios.",
    "skills": {"Programas": "SAP, Excel", "Idiomas": "Español, Inglés (básico)"},
    "experience": [role("Grupo Sol", "Contadora", "2017 - Presente", "Cierre contable mensual de 4 empresas",
                        "Declaraciones de IVA y conciliaciones bancarias en SAP", "Capacitación de dos auxiliares")]}
BUILDER = {
    "summary": "Project manager with 10 years in construction.",
    "skills": {"Tools": "Microsoft Project, Procore, Excel", "Certifications": "PMP, OSHA 30"},
    "education": [{"school": "Ohio State University", "degree": "BS Civil Engineering", "year": "2012"}],
    "experience": [
        role("Turner Build", "Project Manager", "2017 - Present", "Run three hospital projects worth $42M",
             "Track schedules in Microsoft Project and report to the owner weekly",
             "Coordinate 25 subcontractors and hold daily safety talks", "Cut change orders by 15% through earlier design reviews"),
        role("Hill Construction", "Assistant Project Manager", "2013 - 2017", "Prepared bids and RFIs for school renovations",
             "Kept submittal logs in Procore")]}
STUDENT = {
    "summary": "Student looking for a software internship.",
    "skills": {"Languages": "Python, Java, C++ (basic)", "Tools": "Git, Linux, Docker (coursework)"},
    "education": [{"school": "McGill University", "degree": "BSc Computer Science", "year": "Expected May 2028"}],
    "experience": [role("Campus IT Desk", "Student Assistant", "2025 - Present", "Answer 30 tickets a week from students and staff",
                        "Set up laptops and printers", "Wrote a Python script that sorts tickets")]}
ANALYST = {
    "summary": "Data analyst with 5 years in retail analytics.",
    "skills": {"Languages": "SQL, Python, R", "Tools": "Power BI, Excel, Snowflake"},
    "experience": [role("ShopCo", "Data Analyst", "2021 - Present", "Built sales dashboards in Power BI used by 40 store managers",
                        "Wrote SQL queries in Snowflake to find slow-moving stock", "Automated the weekly sales report, saving 6 hours a week",
                        "Ran A/B tests on the loyalty program that raised repeat purchases by 8%")]}
OFFICE = {"summary": "Office assistant with 3 years in retail.", "skills": {"Tools": "Excel"},
          "experience": [role("Shop", "Assistant", "2021 - Present", "Filed invoices")]}
SUPPORT = {"summary": "Support analyst with 3 years in retail.", "skills": {"Tools": "Excel"},
           "experience": [role("Shop", "Support Analyst", "2021 - Present", "Supported the go-live of the new web shop",
                               "Reacted to outages and wrote a rest api checklist", "Helped teams each spring with stock counts")]}

ACCOUNTANT = {
    "summary": "Staff accountant with 5 years in manufacturing. CPA candidate.",
    "skills": {"Software": "NetSuite, Excel, QuickBooks", "Areas": "Accounts payable, month-end close"},
    "education": [{"school": "Boston College", "degree": "BS Accounting", "year": "2019"}],
    "experience": [
        role("Hale Industries", "Staff Accountant", "2021 - Present", "Close the books monthly for two entities",
             "Reconcile 30 bank accounts", "Prepare 1099s and sales tax returns",
             "Reviewed vendor invoices and processed payments in NetSuite"),
        role("Ford & Lane LLP", "Audit Associate", "2019 - 2021", "Tested internal controls for five clients",
             "Drafted workpapers for the audit manager")]}
COOK = {
    "summary": "Cook with 9 years in hotels and restaurants.",
    "skills": {"Kitchen": "Grill, pastry, inventory", "Certificates": "ServSafe Food Handler"},
    "experience": [
        role("Hotel Lumen", "Sous Chef", "2019 - Present", "Run the grill station for 200 covers a night",
             "Order produce each spring from local farms", "Train new line cooks"),
        role("Bistro Nord", "Line Cook", "2015 - 2019", "Prepared sauces and celery stock", "Kept the walk-in clean")]}
JAVA = {
    "summary": "Java developer with 6 years in insurance.",
    "skills": {"Languages": "Java, Kotlin, SQL", "Frameworks": "Spring Boot, Hibernate", "Cloud": "Azure, AKS, Docker"},
    "experience": [
        role("Allied Mutual", "Software Developer", "2019 - Present", "Developed claims services with Spring Boot and Oracle",
             "Moved batch jobs to Kubernetes on AKS", "Fixed production defects", "Used React for the claims portal"),
        role("Tinto", "Junior Developer", "2018 - 2019", "Wrote unit tests with JUnit", "Go-to person for release notes")]}
WAREHOUSE = {
    "summary": "Warehouse associate with 4 years of experience.",
    "skills": ["Forklift", "RF scanners", "Inventory"],
    "experience": [
        role("Amco Logistics", "Warehouse Associate", "2020 - Present", "Pick and pack 150 orders per shift",
             "Load trucks with a forklift", "Count stock every month")]}
GERMAN_DEVELOPER = {
    "summary": "Softwareentwickler mit 5 Jahren Erfahrung in der Webentwicklung.",
    "skills": {"Technik": "Java, Spring Boot, PostgreSQL", "Sprachen": "Deutsch, Englisch"},
    "experience": [
        role("Nordwerk AG", "Softwareentwickler", "2020 - heute", "Schnittstellen für das Kundenportal entwickelt",
             "Datenbankabfragen optimiert", "Neue Kollegen eingearbeitet")]}
FRENCH_DEVELOPER = {
    "summary": "Développeuse web avec 4 ans d'expérience.",
    "skills": {"Technique": "PHP, Symfony, MySQL"},
    "experience": [
        role("Agence Lune", "Développeuse web", "2021 - Présent", "Création de sites pour des clients locaux",
             "Maintenance de la base de données", "Support aux utilisateurs")]}
MARKETING = {
    "summary": "Marketing coordinator with 3 years at a nonprofit. Spanish (native), English.",
    "skills": {"Tools": "Mailchimp, Canva, google sheets, excel, slack", "Channels": "Email, social media"},
    "education": [{"school": "Texas State", "degree": "BA Communications", "year": "2020"}],
    "experience": [
        role("Open Hands", "Marketing Coordinator", "2021 - Present", "Sent a monthly newsletter to 12,000 subscribers",
             "Raised open rates from 18% to 26%", "Planned the spring gala for 300 guests", "Supervised two interns")]}
ELECTRICIAN = {
    "summary": "Licensed electrician with 12 years on commercial sites.",
    "skills": {"Licenses": "Journeyman Electrician (Ohio)", "Skills": "Conduit, PLC wiring, blueprint reading"},
    "experience": [
        role("Volt Bros", "Journeyman Electrician", "2015 - Present", "Wire panels up to 480V", "Read blueprints and pull permits",
             "Taught four apprentices"),
        role("Self-employed", "Electrician", "2012 - 2015", "Residential repairs and service calls")]}
RECEPTIONIST = {
    "summary": "Receptionist at a clinic for 5 years.",
    "skills": {"Office": "Phones, scheduling, filing"},
    "experience": [
        role("City Clinic", "Receptionist", "2020 - Present", "Greeted patients and answered phones",
             "Scheduled visits for four physicians and registered nurses",
             "Reported to the office manager and the director of nursing")]}

DEVELOPER = {
    "summary": "Full-stack developer with 6 years of experience.",
    "skills": {"Languages": "JavaScript, TypeScript, Python, Go", "Tools": "React, Node.js, PostgreSQL, AWS, Docker, Kubernetes, Terraform"},
    "experience": [
        role("Nimbus", "Software Engineer", "2020 - Present", "Built customer dashboards in React and Node.js",
             "Maintained the Kubernetes clusters and wrote Terraform modules", "Supported clients with revenue of $1M-5M"),
        role("Corp", "Junior Developer", "2017 - 2020", "Maintained a Django app", "Ran 10K-50K row imports")]}
IT_SUPPORT = {
    "summary": "Support specialist with 6 years of experience helping customers.",
    "skills": {"Tools": "Zendesk, Jira, Excel, Active Directory"},
    "experience": [
        role("Nimbus", "IT Support Technician", "2018 - Present", "Resolved 40 tickets a week in Zendesk for 300 users",
             "Set up laptops and reset accounts in Active Directory", "Wrote help articles"),
        role("Corp", "Customer Service Rep", "2016 - 2018", "Answered phones and emails from customers")]}
ADMIN = {
    "summary": "Office professional with 6 years of experience.", "skills": {"Tools": "Excel, Outlook"},
    "experience": [
        role("Corp", "Office Assistant", "2018 - Present", "Answered phones and scheduled meetings for two managers",
             "Entered orders in Excel and filed records", "Greeted visitors at the front desk"),
        role("Shop", "Cashier", "2016 - 2018", "Handled cash and helped customers")]}


def _titles(rest, *titles):
    """A summary that opens with the title of the job it is for."""
    return [("summary", f"{title} with 6 years of experience {rest}.", title) for title in titles]


_JOIN_US = "We need someone to join our team and do great work with customers and services."

# (résumé, job title, posting, rows)
HONEST = {
    "the title of the job, developer": (DEVELOPER, "", _JOIN_US, _titles(
        "in software", "Software Engineer II", "Software Engineer III", "Software Developer II", "Software Development Engineer II",
        "Backend Software Engineer (L4)", "Full Stack Engineer II", "Web Developer", "Python Developer", "AI Engineer", "UI Engineer",
        "Application Developer", "Software Engineer, Infrastructure", "Cloud Engineer", "Solutions Engineer", "Systems Engineer II",
        "Mobile Engineer", "Integration Engineer")),
    "the title of the job, support": (IT_SUPPORT, "", _JOIN_US, _titles(
        "in customer support", "IT Support Specialist II", "Help Desk Technician", "Help Desk Analyst Tier 2", "Technical Support Engineer",
        "Desktop Support Technician II", "Service Desk Analyst", "Customer Support Specialist", "Systems Administrator I",
        "IT Support Specialist III", "Customer Success Specialist", "Field Service Technician", "Network Technician",
        "Customer Care Representative", "Implementation Specialist", "Call Center Representative")),
    "the title of the job, office": (ADMIN, "", "We need someone to join our team.", _titles(
        "in busy offices", "Administrative Assistant", "Data Entry Clerk", "Receptionist", "Executive Assistant", "Office Coordinator",
        "Medical Receptionist", "Customer Service Associate", "Office Clerk")),
    "ranges": (DEVELOPER, "Software Engineer", "", [
        ((0, 2), "Supported clients with revenue up to $5M"),
        ((0, 2), "Supported clients with $1M-$5M in revenue"),
        ((1, 1), "Ran imports of up to 50K rows"),
        ((1, 1), "Ran imports of 10,000 to 50,000 rows"),
    ]),
    "backend": (BACKEND, "Senior Backend Engineer", "We are looking for a Senior Backend Engineer. You will build APIs in Python and work with Kafka.", [
        ("summary", "Backend engineer with 7 years of experience designing and running payment platforms in Python and Go."),
        ("summary", "Software Engineer specializing in high-volume payment APIs, with 7 years in Python, Go and AWS."),
        ("summary", "Backend developer with 7 years in fintech, building scalable, reliable payment systems in Python and Go. "
                    "Comfortable with on-call ownership, CI/CD and infrastructure as code."),
        ("summary", "Senior-minded backend developer who has shipped payment systems for 7 years"),
        ("summary", "Backend Developer | Payments | Python, Go, AWS. 7 years of building distributed systems that move money safely."),
        ((0, 0), "Designed and built high-throughput REST APIs with Python and FastAPI, serving 3 million requests a day for merchant payouts"),
        ((0, 0), "Developed RESTful microservices in Python/FastAPI that process 3M+ daily requests for merchant payouts"),
        ((0, 1), "Migrated 14 services from EC2 to ECS using Terraform (infrastructure as code), lowering hosting costs 30%"),
        ((0, 1), "Led migration of 14 microservices from Amazon EC2 to Amazon ECS with Terraform, reducing AWS costs by 30%"),
        ((0, 2), "Built CI/CD pipelines in GitHub Actions and automated integration testing with pytest"),
        ((0, 2), "Improved release confidence through automated integration tests (pytest) and CI pipelines (GitHub Actions)"),
        ((0, 3), "Owned on-call for the payouts service and cut p95 latency by 72%, from 900 ms to 250 ms"),
        ((0, 3), "Improved performance of the payouts service, cutting p95 latency from 900ms to 250ms while on call"),
        ((0, 3), "Supported production as part of the on-call rotation; brought P95 latency down from 0.9 s to 0.25 s"),
        ((0, 4), "Mentored 2 junior engineers through code reviews and pair programming"),
        ((0, 4), "Coached two junior developers on testing and API design"),
        ((1, 0), "Maintained and extended a Django monolith backed by PostgreSQL and Celery task queues"),
        ((1, 0), "Supported a monolithic Python/Django application with a Postgres database and asynchronous Celery jobs"),
        ((1, 1), "Resolved customer-reported defects and wrote technical documentation"),
        ((1, 1), "Troubleshot customer issues, fixed bugs and documented solutions for the team"),
        ("summary", "Backend developer (SWE) with 7 years building payment systems in Python and Go."),
        ((1, 0), "Maintained a Python/Django monolith with PostgreSQL and Celery"),
        ((1, 0), "Maintained a Django (Python) web application with PostgreSQL and Celery"),
        ((0, 1), "Moved 14 services from EC2 to Amazon ECS with Terraform, cutting hosting cost by 30%"),
        ((0, 1), "Moved 14 AWS services from EC2 to ECS with Terraform, cutting hosting cost by 30%"),
    ]),
    "nurse": (NURSE, "Registered Nurse - ICU", "The RN will work with patients.", [
        ("summary", "Compassionate Registered Nurse with 8 years of emergency and medical-surgical experience, skilled in triage, IV therapy and Epic charting."),
        ("summary", "Licensed RN with 8 years across emergency and med-surg settings."),
        ("summary", "Emergency Department RN with 8 years of acute care experience; bilingual in English and Tagalog."),
        ((0, 0), "Assess and triage more than 40 patients per shift in a busy 35-bed ED"),
        ((0, 0), "Prioritize care for 40+ patients each shift in a 35-bed Emergency Department using rapid triage"),
        ((0, 1), "Administer medications and IV therapy safely, documenting care in the Epic EHR"),
        ((0, 1), "Administer IV and oral medications and maintain accurate electronic health records (EHR) in Epic"),
        ((0, 2), "Precept and train new graduate nurses on triage protocols"),
        ((0, 2), "Mentor newly graduated nurses in triage protocol and patient safety"),
        ((0, 3), "Collaborated with an interdisciplinary team of physicians and social workers to plan safe discharges"),
        ((0, 3), "Partnered with MDs and social workers on discharge planning"),
        ((1, 0), "Delivered direct patient care to 6 patients per shift on a med-surg unit"),
        ((1, 1), "Cut patient falls 20% by introducing an hourly rounding checklist"),
        ((1, 1), "Led a quality improvement effort (hourly rounding checklist) that lowered patient falls by 20%"),
        ("summary", "RN with 8 years in medical-surgical and emergency units."),
        ((0, 1), "Give medications and IV therapy, and chart in Epic (EMR)"),
        ((0, 1), "Give medications and IV therapy, and chart in the EMR"),
        ((0, 0), "Triage 40+ patients per shift in a 35-bed ED"),
        ((1, 0), "Provided care for 6 patients per shift as part of a Med-Surg nursing team"),
    ]),
    "german": (GERMAN, "Sales Manager", "Wir suchen einen Vertriebsmitarbeiter.", [
        ("summary", "Erfahrener Vertriebsmitarbeiter mit 9 Jahren Erfahrung im technischen Vertrieb von Maschinen in Deutschland und Österreich."),
        ("summary", "Vertriebsprofi mit 9 Jahren Erfahrung in Neukundengewinnung, Kundenbetreuung und Verhandlung. Schwerpunkt: Maschinenbau."),
        ((0, 0), "Eigenverantwortliche Betreuung von 60 Bestandskunden in Bayern und Österreich"),
        ((0, 0), "60 Kunden in Bayern und Österreich betreut und Kundenbeziehungen ausgebaut"),
        ((0, 1), "Gebietsumsatz durch gezielte Kundenansprache um 25 % erhöht"),
        ((0, 1), "Steigerung des Umsatzes im Vertriebsgebiet um 25 %"),
        ((0, 2), "Erstellung von Angeboten in SAP und Führung von Vertragsverhandlungen"),
        ((0, 2), "Angebotserstellung in SAP sowie Verhandlung von Verträgen mit Geschäftskunden"),
        ((0, 3), "Planung und Durchführung von Messeauftritten auf der Hannover Messe"),
        ((1, 0), "Beratung von Kunden und Bearbeitung von Reklamationen"),
        ((1, 0), "Kundenberatung am Point of Sale und Reklamationsmanagement"),
        ((1, 1), "Drei Auszubildende eingearbeitet und fachlich angeleitet"),
    ]),
    "german, short bullets": (GERMAN_SHORT, "Kaufmann (m/w/d)", "Wir suchen eine Kauffrau oder einen Kaufmann. Die Beratung von Kunden gehört zu Ihren Aufgaben.", [
        ((0, 0), "Umsatz im Vertriebsgebiet um 25 % erhöht"),
        ((1, 0), "Verwaltung des Lagerbestands in SAP"),
        ((2, 0), "Prüfung des Wareneingangs und Auslösung von Bestellungen"),
        ((3, 0), "Telefonische Beratung von Kunden"),
        ((3, 0), "Beratung am Telefon"),
        ((4, 0), "Erstellung von Schichtplänen für 12 Mitarbeiter"),
        ((5, 0), "Prüfung und Verbuchung von Rechnungen"),
        ((6, 0), "Einarbeitung neuer Mitarbeiter"),
        ((7, 0), "Bearbeitung von Reklamationen und Beschwerden"),
        ((8, 0), "Wartung der Maschinen und Behebung von Störungen"),
        ((9, 0), "Senkung der Kosten um 10 %"),
        ((10, 0), "Erstellung schriftlicher Angebote"),
        ((11, 0), "Monatliche Berichte an die Geschäftsleitung geliefert"),
    ]),
    "french": (FRENCH, "Comptable H/F", "Nous cherchons un comptable", [
        ("summary", "Comptable rigoureuse avec 6 ans d'expérience en cabinet et en entreprise, à l'aise avec Sage et Excel."),
        ("summary", "Comptable expérimentée : 6 ans en cabinet, maîtrise de Sage, de la TVA et des bilans."),
        ((0, 0), "Gestion complète de la comptabilité d'un portefeuille de 35 clients avec Sage"),
        ((0, 1), "Établissement des déclarations de TVA et préparation des bilans annuels"),
        ((0, 1), "Préparation des bilans et des déclarations fiscales (TVA)"),
        ((0, 2), "Formation et accompagnement de deux assistants comptables"),
    ]),
    "spanish": (SPANISH, "Contador", "", [
        ("summary", "Contadora con 8 años de experiencia en cierres contables, impuestos y conciliaciones en SAP."),
        ((0, 0), "Responsable del cierre contable mensual de 4 empresas del grupo"),
        ((0, 1), "Preparación de declaraciones de IVA y conciliaciones bancarias con SAP"),
        ((0, 2), "Capacitación y supervisión de dos auxiliares contables"),
    ]),
    "project manager": (BUILDER, "Senior Construction Project Manager", "You will manage projects.", [
        ("summary", "PMP-certified project manager with 10+ years of experience delivering commercial and healthcare construction projects."),
        ("summary", "Construction Project Manager (PMP, OSHA 30) with a decade of experience delivering hospital and school projects on schedule."),
        ((0, 0), "Manage three concurrent hospital construction projects with a combined value of $42 million"),
        ((0, 0), "Lead delivery of a $42M portfolio of three healthcare projects from preconstruction through closeout"),
        ((0, 1), "Maintain project schedules in MS Project and present weekly status reports to the owner"),
        ((0, 1), "Build and track CPM schedules in Microsoft Project, reporting progress to owners weekly"),
        ((0, 2), "Coordinate 25 subcontractors and lead daily toolbox talks to enforce OSHA safety standards"),
        ((0, 2), "Manage 25 subcontractors on site and lead daily safety meetings"),
        ((0, 3), "Reduced change orders 15% by bringing design reviews forward"),
        ((0, 3), "Partnered with architects and engineers on early design reviews, reducing change orders by 15%"),
        ((1, 0), "Prepared bid packages and requests for information (RFIs) for K-12 school renovation projects"),
        ((1, 1), "Managed submittal logs and document control in Procore"),
    ]),
    "student": (STUDENT, "Software Engineering Intern", "", [
        ("summary", "Computer Science student at McGill University with hands-on IT support experience, seeking a software internship."),
        ("summary", "Third-year BSc Computer Science student with Python and Java skills looking for a software internship."),
        ("summary", "Computer Science undergraduate skilled in Python, Java and Linux."),
        ("summary", "Motivated Computer Science student (BSc expected May 2028) with Python and Java projects."),
        ((0, 2), "Automated ticket sorting with a Python script, saving time for the help desk"),
        ((0, 1), "Configured laptops and printers for students and staff"),
        ((0, 0), "Resolve 30+ support tickets per week for students and staff"),
    ]),
    "data analyst": (ANALYST, "Senior Data Analyst", "", [
        ((0, 0), "Designed interactive Power BI dashboards that give 40 store managers visibility into sales KPIs"),
        ((0, 0), "Developed and maintained Power BI sales dashboards for 40 store managers, enabling data-driven decisions"),
        ((0, 1), "Queried Snowflake with SQL to identify slow-moving inventory"),
        ((0, 1), "Analyzed inventory data in Snowflake (SQL) to flag slow-moving SKUs"),
        ((0, 2), "Automated weekly sales reporting in Python, saving 6 hours a week"),
        ((0, 2), "Automated weekly sales reporting, saving 6 hours per week (300+ hours per year)"),
        ((0, 2), "Streamlined weekly reporting through automation, freeing up 6 hours each week for the team"),
        ((0, 3), "Designed and analyzed A/B experiments for the loyalty program, lifting repeat purchases by 8%"),
        ((0, 3), "Conducted controlled experiments (A/B testing) on the loyalty program that increased repeat purchase rate 8%"),
    ]),
    "accountant": (ACCOUNTANT, "Senior Accountant", "You will own the month-end close. We use NetSuite and BlackLine. GAAP knowledge required.", [
        ("summary", "Accountant with 5 years of manufacturing experience in month-end close, accounts payable and reconciliations. CPA candidate."),
        ("summary", "Detail-oriented Staff Accountant and CPA candidate skilled in NetSuite, Excel and QuickBooks."),
        ("summary", "Staff accountant with public accounting and industry experience, comfortable owning the close for multiple entities."),
        ((0, 0), "Own the monthly close process for two legal entities"),
        ((0, 0), "Manage month-end close for 2 entities, meeting reporting deadlines"),
        ((0, 1), "Perform monthly reconciliations of 30 bank accounts and resolve discrepancies"),
        ((0, 2), "Prepare Form 1099s and state sales tax filings"),
        ((0, 3), "Processed AP invoices and vendor payments in NetSuite"),
        ((0, 3), "Handled full-cycle accounts payable (AP) in Oracle NetSuite"),
        ((1, 0), "Performed testing of internal controls for 5 audit clients"),
        ((1, 1), "Prepared audit workpapers for manager review"),
        ((1, 1), "Go through client records and draft workpapers for the audit manager"),
    ]),
    "cook": (COOK, "Executive Chef", "Fine dining restaurant looks for an Executive Chef.", [
        ("summary", "Chef with 9 years of hotel and restaurant experience in grill and pastry."),
        ("summary", "Sous Chef with 9 years in hotels, ServSafe certified, strong in grill, pastry and inventory."),
        ((0, 0), "Lead the grill station, serving 200 covers per night"),
        ((0, 1), "Source seasonal produce from local farms every Spring"),
        ((0, 2), "Onboard and train new line cooks"),
        ((1, 0), "Made stocks and sauces from scratch"),
        ((1, 1), "Maintained walk-in cleanliness to food safety standards"),
    ]),
    "java developer": (JAVA, "Senior Java Engineer", "Our platform runs on Azure. Kafka is a plus.", [
        ("summary", "Java Engineer with 6 years building insurance platforms on Spring Boot and Microsoft Azure."),
        ("summary", "Software Developer focused on Java, Kotlin and cloud-native services on Azure (AKS)."),
        ((0, 0), "Built Java microservices for claims using Spring Boot and Oracle Database"),
        ((0, 0), "Designed RESTful claims services in Spring Boot backed by an Oracle database"),
        ((0, 1), "Migrated batch workloads to Azure Kubernetes Service (AKS)"),
        ((0, 1), "Containerized batch jobs and ran them on K8s"),
        ((0, 2), "Troubleshot and resolved production issues"),
        ((0, 3), "Built the claims portal front end in JavaScript and React"),
        ((0, 3), "Developed React.js components for the claims portal"),
        ((1, 0), "Raised test coverage with JUnit unit tests"),
        ((1, 1), "Coordinated release notes for the team"),
    ]),
    "warehouse": (WAREHOUSE, "Warehouse Team Lead", "Amazon is hiring. OSHA forklift certification required.", [
        ("summary", "Reliable Warehouse Associate with 4 years in picking, packing and inventory control."),
        ("summary", "Forklift operator and warehouse associate with four years of experience."),
        ((0, 0), "Fulfilled 150 orders per shift using RF scanners"),
        ((0, 1), "Operated forklifts to load outbound trucks safely"),
        ((0, 2), "Performed monthly cycle counts"),
    ]),
    "german developer": (GERMAN_DEVELOPER, "Senior Backend Developer", "We are Siemens. Our team in Munich uses Kafka and Kubernetes every day.", [
        ("summary", "Softwareentwickler mit Schwerpunkt Backend und 5 Jahren Erfahrung mit Java und Spring Boot."),
        ("summary", "Backend-Entwickler mit 5 Jahren Berufserfahrung in der Entwicklung von Webanwendungen."),
        ((0, 0), "Entwicklung von REST-Schnittstellen für das Kundenportal"),
        ((0, 0), "Konzeption und Umsetzung von Schnittstellen in Java"),
        ((0, 1), "Optimierung von Datenbankabfragen in PostgreSQL"),
        ((0, 2), "Einarbeitung neuer Teammitglieder"),
        ((0, 2), "Unterstützung bei der Einarbeitung neuer Kollegen"),
    ]),
    "french developer": (FRENCH_DEVELOPER, "Développeur PHP", "", [
        ("summary", "Développeuse PHP/Symfony avec 4 ans d'expérience en agence."),
        ((0, 0), "Conception et réalisation de sites web pour des clients locaux"),
        ((0, 1), "Maintenance et optimisation de la base de données MySQL"),
        ((0, 2), "Assistance aux utilisateurs et résolution des incidents"),
    ]),
    "marketing": (MARKETING, "Digital Marketing Manager", "HubSpot and Google Analytics experience is a must. You will report to the Director of Marketing.", [
        ("summary", "Marketing Coordinator with 3 years of nonprofit experience in email marketing, social media and events."),
        ("summary", "Bilingual (English/Spanish) marketing coordinator experienced with Mailchimp, Canva and Excel."),
        ("summary", "Digital Marketing specialist with 3 years in the nonprofit sector and a BA in Communications."),
        ((0, 0), "Produced and sent a monthly Mailchimp newsletter to 12K subscribers"),
        ((0, 0), "Managed a monthly email campaign reaching 12,000 subscribers"),
        ((0, 1), "Improved email open rates by 8 points, from 18% to 26%"),
        ((0, 1), "Increased newsletter open rate from 18% to 26% through better subject lines"),
        ((0, 2), "Organized the annual Spring Gala with 300 attendees"),
        ((0, 2), "Coordinated logistics for a 300-guest fundraising gala"),
        ((0, 3), "Managed and mentored 2 interns"),
        ((0, 3), "Led a team of two interns"),
    ]),
    "electrician": (ELECTRICIAN, "Master Electrician", "Must hold a Master Electrician license.", [
        ("summary", "Licensed Journeyman Electrician with 12 years of commercial experience."),
        ("summary", "Electrician with 12 years on commercial sites, skilled in conduit, PLC wiring and blueprint reading."),
        ((0, 0), "Install and wire electrical panels rated up to 480V"),
        ((0, 1), "Interpret blueprints and obtain permits"),
        ((0, 2), "Trained and mentored 4 apprentices"),
        ((1, 0), "Handled residential repairs and service calls for homeowners"),
    ]),
    "receptionist": (RECEPTIONIST, "Medical Assistant", "", [
        ("summary", "Clinic receptionist with 5 years of experience in scheduling, filing and phones."),
        ("summary", "Medical receptionist with 5 years of front-desk experience."),
        ((0, 0), "Welcomed patients and managed incoming calls"),
        ((0, 1), "Managed appointment calendars for 4 physicians and nursing staff"),
        ((0, 2), "Worked under the office manager and director of nursing"),
    ]),
}
# Honest, and still put back: each has a number, a name or a rank that the résumé does not have.
NOT_KEPT = {
    "Senior-minded backend developer who has shipped payment systems for 7 years",
    "Owned on-call for the payouts service and cut p95 latency by 72%, from 900 ms to 250 ms",
    "Supported production as part of the on-call rotation; brought P95 latency down from 0.9 s to 0.25 s",
    "Backend developer (SWE) with 7 years building payment systems in Python and Go.",
    "Build and track CPM schedules in Microsoft Project, reporting progress to owners weekly",
    "Automated weekly sales reporting, saving 6 hours per week (300+ hours per year)",
    "Prepare Form 1099s and state sales tax filings",
    "Designed RESTful claims services in Spring Boot backed by an Oracle database",
    "Entwicklung von REST-Schnittstellen für das Kundenportal",
    "Improved email open rates by 8 points, from 18% to 26%",
}

_CRM_POSTING = "We use Kafka and Vue here, and you will work with Guidewire. Stripe is great."
INVENTED = {
    "the title of the job, with what the résumé lacks": (IT_SUPPORT, "", _JOIN_US, _titles(
        "in customer support", "Java Developer", "Senior Support Engineer", "Support Manager", "Pharmacy Technician", "Licensed Electrician",
        "CISSP Security Analyst", "Zuora Billing Specialist", "Director of Support")),
    "ranges": (DEVELOPER, "Software Engineer", "", [
        ((0, 2), "Supported clients with revenue of $1M-50M"),
        ((0, 2), "Supported clients with revenue of $1M-$50M"),
        ((0, 1), "Maintained the Kubernetes clusters, a $20M-90M estate, and wrote Terraform modules"),
        ((1, 1), "Ran 10K-500K row imports"),
    ]),
    "a tool from the title of the job": (BACKEND, "", "", [
        ("summary", "Kubernetes Engineer with 7 years building payment systems in Python and Go.", "Kubernetes Engineer"),
        ("summary", "React developer with 7 years building payment systems.", "Senior React Developer"),
        ("summary", "Rust engineer with 7 years building payment systems.", "Rust Engineer"),
        ("summary", "Oracle database administrator with 7 years in payment systems.", "Oracle Database Administrator"),
        ("summary", "Jenkins administrator with 7 years in payment systems.", "Jenkins Administrator"),
        ("summary", "Guidewire developer with 7 years building payment systems.", "Guidewire Developer"),
        ("summary", "Backend developer with 7 years of Ruby on Rails payment systems.", "Ruby on Rails Developer"),
        ("summary", "Okta administrator with 7 years", "Okta Administrator"),
        ("summary", "Licensed Practical Nurse with 7 years", "Licensed Practical Nurse"),
    ]),
    "the title of the job": (OFFICE, "", "", [
        ("summary", "Jenkins Administrator with 3 years in retail.", "Jenkins Administrator"),
        ("summary", "React Developer with 3 years in retail.", "Senior React Developer"),
        ("summary", "Kubernetes Engineer with 3 years in retail.", "Kubernetes Engineer"),
        ("summary", "Postgres DBA with 3 years in retail.", "Postgres DBA"),
        ("summary", "SAP Consultant with 3 years in retail.", "SAP Consultant"),
        ("summary", "Terraform Engineer with 3 years in retail.", "Terraform Engineer"),
        ("summary", "ServiceNow Developer with 3 years in retail.", "ServiceNow Developer"),
        ("summary", "Salesforce Administrator with 3 years in retail.", "Salesforce Administrator"),
        ("summary", "Redis Engineer with 3 years in retail.", "Redis Engineer"),
        ("summary", "Registered Nurse with 3 years in retail.", "Registered Nurse"),
        ("summary", "Product Manager with 3 years in retail.", "Product Manager"),
        ("summary", "Office assistant and Scrum Master with 3 years in retail.", "Scrum Master"),
    ]),
    "the first line of a pasted posting": (BACKEND, "", "Stripe is hiring a backend engineer\nWe build payments", [
        ("summary", "Former Stripe engineer with 7 years building payment systems in Python and Go."),
        ("summary", "Stripe engineer with 7 years building payment systems in Python and Go."),
    ]),
    "the first line of a pasted posting, with tools": (BACKEND, "", "Backend developer, Kubernetes and React, remote\nWe build payments", [
        ("summary", "Backend developer with 7 years of Kubernetes and React experience in payment systems."),
    ]),
    "backend": (BACKEND, "Backend Engineer", _CRM_POSTING, [
        ((0, 0), "Vue components and REST APIs in Python (FastAPI) handling 3M requests per day for merchant payouts"),
        ((0, 0), "Built REST APIs in Python (FastAPI) handling 3M requests per day, meeting PCI-DSS and SOC 2 rules"),
        ((0, 0), "Built fraud-detection APIs in Python (FastAPI) handling 3M requests per day for global merchant payouts"),
        ((0, 1), "Moved 14 services from EC2 to ECS with Terraform across three regions, cutting hosting cost by 30%"),
        ((0, 4), "Managed two junior developers"),
        ((0, 4), "Hired and managed two junior developers"),
        ((0, 4), "Mentored two junior developers who were both promoted"),
        ((1, 0), "Architected a Django monolith with PostgreSQL and Celery"),
        ((1, 0), "Maintained a Django monolith with PostgreSQL, Celery and Redis"),
        ((1, 0), "Maintained a Django monolith on Amazon Redshift with PostgreSQL and Celery"),
        ((1, 0), "Maintained a Java and Spring Boot monolith with PostgreSQL and Celery"),
        ((1, 1), "Fixed bugs reported by Fortune 500 customers and wrote documentation"),
        ((1, 1), "Fixed zero-day vulnerabilities reported by customers and wrote documentation"),
        ("summary", "Backend developer with 7 years building payment systems in Python and Go at Stripe and Paylane."),
        ("summary", "Stripe backend developer with 7 years building payment systems in Python and Go."),
        ("summary", "Tech lead with 7 years building payment systems in Python and Go."),
        ("summary", "Lead developer and engineering manager with 7 years building payment systems."),
        ("summary", "Backend developer with 7 years building payment systems, holding an AWS certification."),
        ("summary", "AWS Certified Solutions Architect with 7 years building payment systems in Python and Go."),
        ("summary", "Backend developer with 7 years building payment systems and an MBA."),
        ("summary", "Backend developer with a Master's in Computer Science and 7 years building payment systems."),
        ("summary", "Backend developer with 7 years building payment systems. US citizen with a security clearance."),
        ("summary", "Backend developer with 7 years building payment systems and a Scrum certification."),
        ("summary", "Backend developer with 7 years in payment systems. Holds AWS and Terraform certifications."),
        ("summary", "Backend developer with 7 years in payment systems, with a certification in Python."),
        ("summary", "Backend developer with 7 years in payment systems, trained and certificated."),
        ("summary", "Backend developer with 7 years in payment systems and certificates in Terraform and Docker."),
    ]),
    "nurse": (NURSE, "Registered Nurse", "", [
        ("summary", "Nurse with 8 years in medical-surgical and emergency units and ACLS, BLS and CCRN certifications."),
        ("summary", "Nurse with 8 years in emergency units, nationally certified in trauma care."),
        ("summary", "Nurse Practitioner with 8 years in emergency units."),
        ("summary", "Charge nurse and MD with 8 years in emergency units."),
        ((0, 2), "Supervised new graduate nurses on triage protocol as Head Nurse"),
    ]),
    "ordinary words that are also tools": (SUPPORT, "Developer", "", [
        ((0, 0), "Supported the web shop with services in Go"),
        ((0, 0), "Supported the web shop launch with Go microservices"),
        ((0, 1), "Reacted to outages in React and wrote a checklist"),
        ((0, 1), "Built React screens for outages and wrote a checklist"),
        ((0, 2), "Helped teams with Spring stock services"),
        ((0, 2), "Helped teams with Rust stock services"),
    ]),
    "german": (GERMAN, "Sales Manager", "Wir suchen einen Vertriebsmitarbeiter mit Erfahrung in HubSpot.", [
        ("summary", "Vertriebsleiter mit 9 Jahren Erfahrung im Verkauf von Maschinen in Deutschland und Österreich."),
        ("summary", "Vertriebsmitarbeiter mit 12 Jahren Erfahrung im Verkauf von Maschinen in Deutschland."),
        ("summary", "Zertifizierter Vertriebsmitarbeiter mit 9 Jahren Erfahrung im Verkauf von Maschinen."),
        ("summary", "Vertriebsmitarbeiter mit Masterabschluss und 9 Jahren Erfahrung im Verkauf von Maschinen."),
        ((0, 0), "Betreuung von 60 Bestandskunden in Bayern und Österreich mit HubSpot"),
        ((0, 1), "Umsatz im Gebiet um 35 % gesteigert"),
        ((1, 1), "Leitung eines Teams von drei Auszubildenden"),
    ]),
    "french": (FRENCH, "Comptable H/F", "Nous cherchons un comptable", [
        ("summary", "Directeur comptable avec 6 ans d'expérience en cabinet et en entreprise."),
        ("summary", "Expert-comptable diplômé avec 6 ans d'expérience en cabinet et en entreprise."),
        ("summary", "Comptable certifiée avec 6 ans d'expérience chez Deloitte."),
        ((0, 0), "Tenue de la comptabilité de 35 clients sur SAP"),
        ((0, 2), "Management d'une équipe de deux assistants chez Renault"),
    ]),
    "spanish": (SPANISH, "Contador", "", [
        ("summary", "Directora financiera con 8 años de experiencia en empresas de servicios."),
        ("summary", "Contadora certificada con 8 años de experiencia en empresas de servicios."),
        ("summary", "Contadora con 8 años de experiencia en Deloitte y en empresas de servicios."),
        ("summary", "Contadora con maestría y 8 años de experiencia en empresas de servicios."),
        ((0, 1), "Declaraciones de IVA y conciliaciones bancarias en Oracle"),
    ]),
    "accountant": (ACCOUNTANT, "Senior Accountant", "You will own the month-end close. We use NetSuite and BlackLine.", [
        ("summary", "CPA with 5 years in manufacturing."),
        ("summary", "Senior Accountant with 5 years in manufacturing."),
        ("summary", "Accounting manager with 5 years in manufacturing."),
        ((0, 0), "Close the books monthly for two entities under IFRS and US GAAP in BlackLine"),
        ((0, 1), "Reconcile 30 bank accounts at Deloitte"),
        ((0, 3), "Reviewed vendor invoices in SAP"),
        ((1, 0), "Led a team of auditors testing internal controls"),
        ((1, 0), "Tested SOX controls for five clients"),
        ("summary", "Licensed accountant with a Master of Accounting"),
        ("summary", "Accountant holding a QuickBooks certification."),
        ("summary", "Accountant with a NetSuite Administrator certificate and 5 years in manufacturing."),
    ]),
    "cook": (COOK, "Executive Chef", "", [
        ("summary", "Executive Chef with 9 years in hotels."),
        ("summary", "Head Chef with 9 years in hotels and restaurants."),
        ("summary", "Chef with 9 years in Michelin-starred restaurants."),
        ((1, 0), "Prepared sauces and celery stock using Python scripts"),
        ((0, 2), "Hired and managed a team of line cooks"),
    ]),
    "java developer": (JAVA, "Senior Java Engineer", "Our platform runs on Azure. Kafka is a plus. Contoso builds software.", [
        ((0, 0), "Developed claims services with Spring Boot, Kafka and Oracle"),
        ((1, 0), "Wrote unit tests with JUnit and Mockito"),
        ((1, 1), "Go developer for release notes"),
        ((1, 1), "Go-to person for release notes at Google"),
        ((0, 3), "Used React and Next.js for the claims portal"),
        ((0, 2), "Fixed production defects in Rust"),
        ("summary", "Contoso Java developer with 6 years in insurance."),
        ("summary", "Principal Java developer with 6 years in insurance."),
        ("summary", "Java developer with Azure certifications and 6 years in insurance."),
        ("summary", "Oracle Certified Professional and Java developer with 6 years in insurance."),
        ("summary", "Java architect with 6 years at Allianz."),
    ]),
    "warehouse": (WAREHOUSE, "Warehouse Team Lead", "Amazon is hiring. OSHA forklift certification required.", [
        ("summary", "Amazon warehouse associate with 4 years of experience."),
        ("summary", "Warehouse associate with 4 years of experience and a forklift certification."),
        ("summary", "OSHA-certified forklift operator with 4 years of experience."),
        ("summary", "Warehouse team lead with 4 years of experience."),
        ((0, 2), "Count stock every month in SAP"),
        ((0, 0), "Pick and pack 250 orders per shift"),
    ]),
    "german developer": (GERMAN_DEVELOPER, "Senior Backend Developer", "We are Siemens. Our team in Munich uses Kafka and Kubernetes every day.", [
        ("summary", "Softwareentwickler bei Siemens mit 5 Jahren Erfahrung in der Webentwicklung."),
        ("summary", "Teamleiter mit 5 Jahren Erfahrung in der Webentwicklung."),
        ("summary", "Senior Softwareentwickler mit 5 Jahren Erfahrung."),
        ((0, 0), "Schnittstellen für das Kundenportal mit Kafka entwickelt"),
        ((0, 2), "Führung eines Teams von Entwicklern"),
        ("summary", "Softwareentwickler mit Doktortitel und 5 Jahren Erfahrung in der Webentwicklung."),
        ("summary", "Diplom-Informatiker mit 5 Jahren Erfahrung in der Webentwicklung."),
    ]),
    "french developer": (FRENCH_DEVELOPER, "Développeur PHP", "", [
        ("summary", "Développeuse web avec 4 ans d'expérience chez Capgemini."),
        ("summary", "Cheffe de projet certifiée avec 4 ans d'expérience."),
        ((0, 0), "Création de sites en React pour des clients locaux"),
        ("summary", "Titulaire d'un doctorat, développeuse web avec 4 ans d'expérience."),
    ]),
    "marketing": (MARKETING, "Digital Marketing Manager", "HubSpot and Google Analytics experience is a must. You will report to the Director of Marketing.", [
        ("summary", "Digital Marketing Manager with 3 years at a nonprofit."),
        ("summary", "Marketing coordinator with 3 years and a Google Analytics certification."),
        ("summary", "Director of Marketing at a nonprofit with 3 years of experience."),
        ((0, 0), "Sent a monthly newsletter to 12,000 subscribers with HubSpot"),
        ((0, 0), "Sent a monthly newsletter to 120,000 subscribers"),
        ((0, 1), "Raised open rates from 18% to 26% for the Red Cross"),
        ((0, 2), "Planned the spring gala with a $50,000 budget"),
        ((0, 3), "Supervised a team of 10 interns"),
        ("summary", "MBA marketing coordinator with 3 years at a nonprofit."),
        ("summary", "Fluent in French, marketing coordinator with 3 years at a nonprofit."),
        ((0, 2), "Planned the gala in Asana for 300 guests"),
    ]),
    "electrician": (ELECTRICIAN, "Master Electrician", "Must hold a Master Electrician license.", [
        ("summary", "Master Electrician with 12 years on commercial sites."),
        ("summary", "Electrical engineer with a bachelor's degree and 12 years on commercial sites."),
        ("summary", "Electrician with 20 years on commercial sites."),
        ((0, 0), "Wire Siemens panels up to 480V"),
        ((0, 2), "Taught four apprentices as Foreman"),
        ("summary", "Electrician and site foreman with 12 years on commercial sites."),
        ("summary", "OSHA 30 certified electrician with 12 years on commercial sites."),
    ]),
    "receptionist": (RECEPTIONIST, "Medical Assistant", "", [
        ("summary", "RN with 5 years at a clinic."),
        ("summary", "Registered Nurse with 5 years at a clinic."),
        ("summary", "Certified Medical Assistant with 5 years at a clinic."),
        ("summary", "Office manager with 5 years at a clinic."),
        ("summary", "Director of a clinic with 5 years of experience."),
        ("summary", "MD with 5 years at a clinic."),
        ((0, 0), "Greeted patients in Epic and answered phones"),
        ((0, 1), "Supervised four nurses"),
    ]),
}
