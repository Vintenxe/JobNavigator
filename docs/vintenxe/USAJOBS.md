# USAJOBS search

Federal job announcements from the official USAJOBS Search API, as a search mode of its own.

**Status: built against excerpts of the documentation and hand-written test data. It has never been run
with a real key.** The official documentation site (developer.usajobs.gov) could not be opened from the
development environment. Treat the first Test with your own key as the acceptance test.

## Set up

1. Ask for an API key at `https://developer.usajobs.gov/apirequest/`. Note the email address you use.
2. Settings › USAJOBS: enter that email address and the key.
3. Searches › New search › Mode **USAJOBS**. Give a keyword, an occupational series (2210 is information
   technology) or an agency code. The search starts paused.
4. Press **Test**. It asks USAJOBS, shows what would be kept and why the rest is dropped, and saves nothing.
5. When the results look right, press **Paused** to resume the search.

Nothing is sent to USAJOBS before a key and an email are saved *and* a search is tested or run.

### Keys

- Each account has its own key. A member never uses the owner's, and there is no setting that changes
  this: USAJOBS does not allow a key to be shared.
- The key is shown as dots after saving, goes only to `https://data.usajobs.gov`, and redirects are not
  followed. It appears in no log, error, export of a search or run history.
- Without the dashboard: `USAJOBS_API_KEY` and `USAJOBS_EMAIL` in `.env`, or the same names with `_FILE`
  for a mounted secret. They serve the owner's account only, and only while the Settings boxes are empty.

## What an announcement becomes

| In JobNavigator | From USAJOBS |
|---|---|
| Employer | The agency (`OrganizationName`, else the department). Empty when neither is given; never "USAJOBS" |
| Link | The announcement (`PositionURI`), one spelling. A result without one is left out |
| Posting identity | The control number in that link (`usajobs:<number>`) |
| Requisition number | `PositionID`, the agency's announcement number |
| Pay | The first range given, in US dollars, with its period. Hourly pay stays hourly |
| Posted, closes | The open and close dates. A time without a zone is read as Eastern; a closing day alone ends at 11:59 pm Eastern |
| Description | A block "USAJOBS announcement facts", then the announcement's texts |

The block holds the announcement number, agency, series, grade range, pay range, dates, hiring paths,
eligibility and clearance as stated, and the application link. It names what the search result left out.

- **Grade and pay are the range announced, not an offer**, and the text says so.
- **Hiring paths are evidence, not a verdict.** The agency decides who is eligible.
- Two announcements of one role (one for the public, one for federal employees) have different numbers
  and are applied to separately, so both stay in the feed.
- The application link is in the description, not behind the Open button: the announcement carries the
  closing date and the instructions, so that is what opens.

## Requests

Pages of up to 100 results, one second apart, at most 10 pages and at most *Results wanted* (500).
`401`/`403` is reported as a problem with that account's key and holds nobody else back. `429` stops the
USAJOBS searches of that account for as long as USAJOBS says (one hour, then longer, when it does not say);
other accounts have their own key and go on.
When a later page fails, the announcements read before it are kept and the run shows the error.

## What is verified

Quoted in excerpts of the official documentation:

- the address, and the headers `Host`, `User-Agent` (your email) and `Authorization-Key`;
- `Keyword`, `JobCategoryCode`, `Page`, `ResultsPerPage` (500 at most);
- `HiringPath` with `public`, `vet`, `nguard`, `disability`, `native`;
- `SecurityClearanceRequired` with 0 Not Required, 3 Top Secret, 4 Sensitive Compartmented Information,
  5 Q, 7 L, 8 Other;
- in the answer: `SearchResult`, `SearchResultItems`, `MatchedObjectId`, `PositionID`, `PositionTitle`,
  `PositionURI`, `ApplyURI`, `PositionRemuneration`, `ApplicationCloseDate`, `NumberOfPages`.

## What is not verified

- **`LocationName`, `Organization`, `RemunerationMinimumAmount`, `RemunerationMaximumAmount`,
  `DatePosted`.** Sent only when you fill in Location, Agency codes, pay or Posted within. For pay and age,
  a job whose own figures contradict the filter is also dropped here; a job that says nothing stays.
- **Several values in one parameter** are joined with a semicolon, as the reference says. The tutorials
  show other separators. If two series find nothing and one does, use one search per series.
- **The names of clearance codes 1, 2 and 6**, and any hiring path beyond the five above. The form offers
  the three codes as numbers only; other hiring paths are shown on a job by their code.
- **What the API returns when no hiring path is chosen.**
- Every other field of the answer (agency, places, series, grade, schedule, texts, open date) and the pay
  period codes. They are read if they are there and left unknown if not.
- That announcements close at 11:59 pm Eastern: a published guide says so, not the documentation we saw.
- Numeric rate limits.

### First Test with a real key

1. Test with a series alone: jobs should appear with an agency, a link, a closing date and pay.
2. Add a location, then a pay range: the number of results should fall.
3. Open one job and compare agency, closing date, grade, pay and clearance with the announcement.
4. Try two series at once.

## ClearanceJobs and other cleared job boards

JobNavigator has no source for ClearanceJobs or another board for cleared candidates: no public API of
theirs was confirmed while this was built, none is configured, and these sites are not scraped. Read them in your browser under your own account and their terms, and keep a job you want
with the browser extension's save button or by adding it by hand; it is then scored and tracked like any
other.
