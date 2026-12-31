-- Synthetic database written by the baseline release (commit 2754a85, app version 3.1) on PostgreSQL 16:
-- two accounts, one legacy search, résumé, scored job and application each. Used by test_pg_migrations.py.
-- PostgreSQL database dump
-- Dumped from database version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
-- Dumped by pg_dump version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;
SET default_tablespace = '';
SET default_table_access_method = heap;
-- Name: accounts; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.accounts (
    id uuid NOT NULL,
    name character varying NOT NULL,
    color character varying NOT NULL,
    role character varying NOT NULL,
    pin_hash character varying,
    created_at timestamp with time zone,
    last_active_at timestamp with time zone
);
-- Name: activity_log_v2; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.activity_log_v2 (
    id uuid NOT NULL,
    account_id uuid,
    type character varying NOT NULL,
    message text NOT NULL,
    company character varying,
    details json,
    created_at timestamp with time zone
);
-- Name: app_meta; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.app_meta (
    key character varying(64) NOT NULL,
    value text NOT NULL
);
-- Name: applications; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.applications (
    id uuid NOT NULL,
    account_id uuid,
    job_id uuid NOT NULL,
    status character varying,
    applied_at timestamp with time zone,
    cv_version_used character varying,
    notes text,
    next_action character varying,
    next_action_date date,
    last_email_received timestamp with time zone,
    last_email_snippet text,
    status_transitions json,
    updated_at timestamp with time zone
);
-- Name: companies; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.companies (
    id uuid NOT NULL,
    account_id uuid,
    name character varying NOT NULL,
    active boolean,
    scrape_urls json,
    tier integer,
    selected_resume_ids json,
    playwright_enabled boolean,
    scrape_interval_minutes integer,
    title_include_expr character varying,
    title_exclude_keywords json,
    wait_for_selector character varying,
    max_pages integer,
    jobspy_search_term character varying,
    aliases json,
    auto_scoring_depth character varying,
    h1b_slug character varying,
    last_scraped_at timestamp with time zone,
    board_signature character varying(64),
    board_count integer,
    warning_acknowledged_at timestamp with time zone,
    notes text
);
-- Name: cover_letters; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.cover_letters (
    id uuid NOT NULL,
    account_id uuid,
    name character varying NOT NULL,
    job_id uuid,
    resume_id uuid,
    parent_id uuid,
    template character varying,
    page_format character varying,
    json_data json,
    voice character varying,
    length character varying,
    from_persona boolean,
    created_at timestamp with time zone,
    updated_at timestamp with time zone
);
-- Name: interviews; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.interviews (
    id uuid NOT NULL,
    account_id uuid,
    application_id uuid NOT NULL,
    what character varying NOT NULL,
    when_at timestamp with time zone,
    where_text character varying,
    status character varying,
    prep text,
    created_at timestamp with time zone
);
-- Name: job_locations; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.job_locations (
    id uuid NOT NULL,
    job_id uuid NOT NULL,
    country character varying(2),
    region character varying(64),
    city character varying(120),
    is_primary boolean NOT NULL
);
-- Name: job_runs; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.job_runs (
    id uuid NOT NULL,
    account_id uuid,
    job_type character varying NOT NULL,
    trigger character varying NOT NULL,
    status character varying NOT NULL,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    duration_seconds double precision,
    result_summary text,
    error text,
    meta json,
    target_job_id uuid
);
-- Name: jobs_short_id_seq; Type: SEQUENCE; Schema: public; Owner: -
CREATE SEQUENCE public.jobs_short_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
-- Name: jobs; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.jobs (
    id uuid NOT NULL,
    account_id uuid,
    short_id integer DEFAULT nextval('public.jobs_short_id_seq'::regclass),
    external_id character varying NOT NULL,
    content_hash character varying,
    linkedin_job_id character varying,
    company character varying,
    title character varying,
    url character varying,
    source character varying,
    search_id uuid,
    description text,
    location character varying,
    loc_country character varying(2),
    loc_region character varying(64),
    loc_city character varying(120),
    arr_remote boolean,
    arr_hybrid boolean,
    arr_onsite boolean,
    remote boolean,
    salary_min integer,
    salary_max integer,
    salary_source character varying,
    h1b_company_lca_count integer,
    h1b_company_approval_rate double precision,
    h1b_jd_flag boolean,
    h1b_jd_snippet character varying,
    h1b_verdict character varying,
    cv_scores json,
    best_cv_score double precision,
    best_cv character varying,
    scoring_report json,
    cv_score_names json,
    apply_url character varying,
    posting_key character varying,
    duplicate_of uuid,
    link_kind character varying(12),
    copy_kind character varying(10),
    open_state character varying(10),
    open_reason character varying,
    open_checked_at timestamp with time zone,
    apply_ats character varying(32),
    needs_account boolean,
    missed_scrapes integer,
    same_role_as uuid,
    role_hash character varying,
    cached_page_html text,
    cached_page_text text,
    page_cached_at timestamp with time zone,
    cache_error text,
    seen boolean,
    saved boolean,
    status character varying,
    discovered_at timestamp with time zone
);
-- Name: linkedin_lookups; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.linkedin_lookups (
    linkedin_id character varying NOT NULL,
    apply_url character varying,
    result character varying(12) NOT NULL,
    job_state character varying(20),
    checked_at timestamp with time zone
);
-- Name: llm_call_log; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.llm_call_log (
    id uuid NOT NULL,
    account_id uuid,
    created_at timestamp with time zone NOT NULL,
    purpose character varying NOT NULL,
    provider character varying NOT NULL,
    job_id uuid,
    model character varying NOT NULL,
    input_tokens integer NOT NULL,
    output_tokens integer NOT NULL,
    cache_read_tokens integer NOT NULL,
    cache_write_tokens integer NOT NULL,
    cost_usd double precision NOT NULL,
    duration_ms integer NOT NULL,
    success boolean NOT NULL,
    error text
);
-- Name: personas; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.personas (
    id integer NOT NULL,
    account_id uuid,
    contact json,
    work_auth json,
    demographics json,
    compensation json,
    preferences json,
    resume_content json,
    qa_bank json,
    created_at timestamp with time zone,
    updated_at timestamp with time zone
);
-- Name: personas_id_seq; Type: SEQUENCE; Schema: public; Owner: -
CREATE SEQUENCE public.personas_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
-- Name: personas_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
ALTER SEQUENCE public.personas_id_seq OWNED BY public.personas.id;
-- Name: resumes; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.resumes (
    id uuid NOT NULL,
    account_id uuid,
    name character varying NOT NULL,
    is_base boolean,
    parent_id uuid,
    job_id uuid,
    template character varying,
    page_format character varying,
    json_data json,
    created_at timestamp with time zone,
    updated_at timestamp with time zone
);
-- Name: scrape_log; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.scrape_log (
    id uuid NOT NULL,
    account_id uuid,
    search_id uuid,
    company_id uuid,
    source character varying,
    jobs_found integer,
    new_jobs integer,
    error text,
    is_warning boolean,
    source_breakdown json,
    duration_seconds double precision,
    ran_at timestamp with time zone,
    run_id uuid
);
-- Name: searches; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.searches (
    id uuid NOT NULL,
    account_id uuid,
    name character varying NOT NULL,
    active boolean,
    sources json,
    search_mode character varying,
    search_term character varying,
    direct_url character varying,
    location character varying,
    country character varying DEFAULT 'usa'::character varying,
    is_remote boolean,
    job_type character varying,
    hours_old integer,
    results_wanted integer,
    title_include_keywords json,
    title_exclude_keywords json,
    company_filter json,
    company_exclude json,
    max_pages integer,
    min_fit_score integer,
    require_salary boolean,
    auto_scoring_depth character varying,
    run_interval_minutes integer,
    exclude_active_companies boolean,
    last_run_at timestamp with time zone,
    warning_acknowledged_at timestamp with time zone,
    created_at timestamp with time zone
);
-- Name: section_policies; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.section_policies (
    account_id uuid NOT NULL,
    section character varying NOT NULL,
    mode character varying NOT NULL
);
-- Name: settings; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.settings (
    id integer NOT NULL,
    key character varying NOT NULL,
    value text NOT NULL,
    description character varying,
    account_id uuid
);
-- Name: settings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
CREATE SEQUENCE public.settings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
-- Name: settings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
ALTER SEQUENCE public.settings_id_seq OWNED BY public.settings.id;
-- Name: tracer_click_events; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.tracer_click_events (
    id uuid NOT NULL,
    tracer_link_id uuid NOT NULL,
    clicked_at timestamp with time zone NOT NULL,
    device_type character varying,
    ua_family character varying,
    os_family character varying,
    referrer_host character varying,
    ip_hash character varying,
    is_likely_bot boolean
);
-- Name: tracer_links; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.tracer_links (
    id uuid NOT NULL,
    account_id uuid,
    token character varying(10) NOT NULL,
    resume_id uuid,
    cover_letter_id uuid,
    destination_url character varying NOT NULL,
    source_label character varying NOT NULL,
    is_active boolean,
    created_at timestamp with time zone
);
-- Name: visa_cache; Type: TABLE; Schema: public; Owner: -
CREATE TABLE public.visa_cache (
    id uuid NOT NULL,
    name_key character varying NOT NULL,
    country character varying NOT NULL,
    display_name character varying,
    slug character varying,
    lca_count integer,
    approval_rate double precision,
    median_salary integer,
    has_data boolean,
    fetched_at timestamp with time zone,
    last_error character varying
);
-- Name: personas id; Type: DEFAULT; Schema: public; Owner: -
ALTER TABLE ONLY public.personas ALTER COLUMN id SET DEFAULT nextval('public.personas_id_seq'::regclass);
-- Name: settings id; Type: DEFAULT; Schema: public; Owner: -
ALTER TABLE ONLY public.settings ALTER COLUMN id SET DEFAULT nextval('public.settings_id_seq'::regclass);
-- Data for Name: accounts; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.accounts VALUES ('331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Owner', '#2f6fed', 'owner', NULL, '2026-12-31 19:25:03.444191+00', NULL);
INSERT INTO public.accounts VALUES ('b61c6cc1-1f13-4348-9a82-da80fd964d5c', 'Member', '#2f6fed', 'member', NULL, '2026-12-31 19:25:03.640738+00', NULL);
-- Data for Name: activity_log_v2; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: app_meta; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.app_meta VALUES ('app_version', '3.1');
-- Data for Name: applications; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.applications VALUES ('d1ce0653-4ab7-40f6-968a-2aafdb66eb00', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', '2a7f68a3-0cd5-4d2c-bc5d-df29f6ae11ab', 'interview', '2026-12-31 19:25:03.649266+00', NULL, 'n own', NULL, NULL, NULL, NULL, '[]', '2026-12-31 19:25:03.649268+00');
INSERT INTO public.applications VALUES ('38b98f4e-480f-4990-a002-f662fd44514d', 'b61c6cc1-1f13-4348-9a82-da80fd964d5c', '82a20950-3682-491d-bb80-4f4bf936893d', 'interview', '2026-12-31 19:25:03.654742+00', NULL, 'n mem', NULL, NULL, NULL, NULL, '[]', '2026-12-31 19:25:03.654744+00');
-- Data for Name: companies; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.companies VALUES ('26486236-1649-4990-8a30-0d8695b0c77d', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Intuit', false, '["https://jobs.intuit.com/search-jobs/results?ActiveFacetID=6252001-5332921&CurrentPage=1&RecordsPerPage=15&TotalContentResults=&Distance=50&RadiusUnitType=0&Keywords=&Location=United+States&ShowRadius=False&IsPagination=False&CustomFacetName=&FacetTerm=&FacetType=0&FacetFilters%5B0%5D.ID=6252001-5332921&FacetFilters%5B0%5D.FacetType=3&FacetFilters%5B0%5D.Count=435&FacetFilters%5B0%5D.Display=California%2C+United+States&FacetFilters%5B0%5D.IsApplied=true&FacetFilters%5B0%5D.FieldName=&SearchResultsModuleName=Search+Results&SearchFiltersModuleName=Search+Filters&SortCriteria=0&SortDirection=0&SearchType=1&OrganizationIds=27595&PostalCode=&ResultsType=0&fc=&fl=&fcf=&afc=&afl=&afcf=&TotalContentPages=NaN"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('266fab4f-151f-4200-afef-6b6cef97045e', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Cisco', false, '["POST|https://careers.cisco.com/widgets|{\"sortBy\":\"\",\"subsearch\":\"\",\"jobs\":true,\"counts\":true,\"all_fields\":[\"category\",\"raasJobRequisitionType\",\"country\",\"state\",\"city\",\"type\",\"RemoteType\"],\"pageName\":\"search-results\",\"clearAll\":false,\"jdsource\":\"facets\",\"isSliderEnable\":false,\"pageId\":\"page4\",\"siteType\":\"external\",\"keywords\":\"\",\"global\":true,\"selected_fields\":{\"raasJobRequisitionType\":[\"Professional\"],\"country\":[\"United States of America\"]},\"lang\":\"en_global\",\"deviceType\":\"desktop\",\"country\":\"global\",\"refNum\":\"CISCISGLOBAL\"}"]', 3, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('360796e8-4af5-40e8-8280-bca7c77845f3', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Salesforce', false, '["https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site?CF_-_REC_-_LRV_-_Job_Posting_Anchor_-_Country_from_Job_Posting_Location_Extended=bc33aa3152ec42d4995f4791a106ed09"]', 1, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('3a04fce1-5927-47fd-83ad-7e09eec158c9', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Plaid', false, '["https://jobs.lever.co/plaid"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('44fb6855-921a-4e53-aa4d-27b33e2e49b4', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Apple', false, '["https://jobs.apple.com/en-us/search?sort=relevance&location=united-states-USA"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('6ac20370-72c4-4663-b9c1-5ece14a94dd5', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Anthropic', false, '["https://job-boards.greenhouse.io/anthropic"]', 1, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('726fa785-1f78-46b7-9379-8db84a71cd54', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Meta', false, '["https://www.metacareers.com/jobsearch?offices[0]=Menlo%20Park%2C%20CA&teams[0]=Technical%20Program%20Management&teams[1]=Product%20Management&sort_by_new=true"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('908ac9c4-ccaa-46e6-bdd8-c9c266173635', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Google', false, '["https://www.google.com/about/careers/applications/jobs/results?location=United%20States"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('a83018e2-6011-46c6-8e3d-ef984ec50f82', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Rippling', false, '["http://ats.rippling.com/rippling/jobs?workLocation=United+States"]', 3, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('ad72dc51-058a-49ea-91aa-d057e7125283', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Oracle', false, '["https://careers.oracle.com/en/sites/jobsearch/jobs?lastSelectedFacet=LOCATIONS&selectedLocationsFacet=300000000149325"]', 3, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('d5301977-457c-4080-bf34-ad428d8d7f40', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'OpenAI', false, '["https://jobs.ashbyhq.com/openai/"]', 1, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
INSERT INTO public.companies VALUES ('f12b4abf-cb50-4cfb-9403-f3649c74300e', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Cloudflare', false, '["https://boards.greenhouse.io/cloudflare"]', 2, '["5b57ce4d-d03a-4611-850b-fdb9c8354cfe"]', true, NULL, NULL, '[]', NULL, 5, NULL, '[]', 'off', NULL, NULL, NULL, NULL, NULL, NULL);
-- Data for Name: cover_letters; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: interviews; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: job_locations; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: job_runs; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: jobs; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.jobs VALUES ('2a7f68a3-0cd5-4d2c-bc5d-df29f6ae11ab', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 1, 'e1', NULL, NULL, 'Acme', 'Engineer', 'https://boards.greenhouse.io/acme/jobs/1', 'jobspy_indeed', 'ca2380eb-b2b7-47da-81d1-bb3e8c0df326', 'd d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d ', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 100000, 120000, 'posting', NULL, NULL, false, NULL, NULL, '{"c0944df3-4fef-410a-99ae-c4badf2994eb": 81}', 81, 'c0944df3-4fef-410a-99ae-c4badf2994eb', '{"c0944df3-4fef-410a-99ae-c4badf2994eb": {"summary": "ok", "requirement_mapping": [{"requirement": "x", "matched": false}]}}', NULL, NULL, 'greenhouse:1', NULL, 'direct', NULL, NULL, NULL, NULL, 'greenhouse', false, NULL, NULL, 'a438248a78b61f59ab5a293a4ef6effee935da56cabfae66f3203b8c4ccdba0e', NULL, NULL, NULL, NULL, false, true, 'applied', '2026-12-31 19:25:03.647246+00');
INSERT INTO public.jobs VALUES ('82a20950-3682-491d-bb80-4f4bf936893d', 'b61c6cc1-1f13-4348-9a82-da80fd964d5c', 2, 'e1', NULL, NULL, 'Acme', 'Engineer', 'https://boards.greenhouse.io/acme/jobs/1', 'jobspy_indeed', '3d2b1c4d-c4fb-4109-9644-d79c47fd3c0a', 'd d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d d ', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 100000, 120000, 'posting', NULL, NULL, false, NULL, NULL, '{"35b46418-3fcc-4cc9-b970-476c0ad42e13": 81}', 81, '35b46418-3fcc-4cc9-b970-476c0ad42e13', '{"35b46418-3fcc-4cc9-b970-476c0ad42e13": {"summary": "ok", "requirement_mapping": [{"requirement": "x", "matched": false}]}}', NULL, NULL, 'greenhouse:1', NULL, 'direct', NULL, NULL, NULL, NULL, 'greenhouse', false, NULL, NULL, 'a438248a78b61f59ab5a293a4ef6effee935da56cabfae66f3203b8c4ccdba0e', NULL, NULL, NULL, NULL, false, true, 'applied', '2026-12-31 19:25:03.65381+00');
-- Data for Name: linkedin_lookups; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: llm_call_log; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: personas; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.personas VALUES (1, '331bdd73-ae2f-403f-8a60-8ee23db6ca55', '{}', '{}', '{}', '{}', '{}', '{}', '[]', '2026-12-31 19:25:03.505878+00', '2026-12-31 19:25:03.505882+00');
-- Data for Name: resumes; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.resumes VALUES ('5b57ce4d-d03a-4611-850b-fdb9c8354cfe', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Sample PM', true, NULL, NULL, 'garamond_alt', 'letter', '{"header": {"name": "Alex Johnson", "contact_items": [{"text": "San Francisco, CA", "url": ""}, {"text": "alex@example.com", "url": "mailto:alex@example.com"}, {"text": "linkedin.com/in/alexjohnson", "url": "https://linkedin.com/in/alexjohnson"}]}, "summary": "Product manager with 8 years of experience building B2B SaaS products. Led cross-functional teams of 5-15 across 3 product lines, driving $12M ARR growth. Strong background in data-driven decision making, user research, and agile delivery.", "experience": [{"company": "TechCorp", "title": "Senior Product Manager", "location": "San Francisco, CA", "date": "2021 - Present", "bullets": ["Led product strategy for enterprise platform serving **2,000+ customers**, increasing NPS from 32 to 58", "Shipped AI-powered search feature that reduced time-to-resolution by **40%** across support workflows", "Managed $3M annual budget and prioritized roadmap across 3 engineering squads", "Drove adoption of experimentation framework, running **50+ A/B tests** per quarter"]}, {"company": "StartupXYZ", "title": "Product Manager", "location": "New York, NY", "date": "2018 - 2021", "bullets": ["Launched MVP marketplace product from 0 to **$2M ARR** in 18 months", "Defined and executed migration from monolith to microservices architecture", "Conducted **100+ user interviews** to inform product-market fit pivots", "Collaborated with design team to reduce onboarding drop-off by **35%**"]}, {"company": "BigFinance Inc.", "title": "Business Analyst", "location": "Chicago, IL", "date": "2016 - 2018", "bullets": ["Built dashboards and reporting tools for trading desk, saving **20 hours/week** of manual work", "Translated business requirements into technical specs for engineering team", "Led UAT for $5M regulatory compliance project delivered on schedule"]}], "skills": {"Product": "Roadmapping, A/B Testing, User Research, PRDs, OKRs, Agile/Scrum", "Technical": "SQL, Python, Jira, Amplitude, Mixpanel, Figma, REST APIs", "Domain": "B2B SaaS, Fintech, Marketplace, Enterprise, AI/ML Products"}, "education": [{"school": "University of California, Berkeley", "location": "Berkeley, CA", "degree": "B.S. Computer Science, Minor in Business Administration"}]}', '2026-12-31 19:25:03.492666+00', '2026-12-31 19:25:03.49267+00');
INSERT INTO public.resumes VALUES ('c0944df3-4fef-410a-99ae-c4badf2994eb', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Base own', true, NULL, NULL, 'garamond_alt', 'letter', '{"header": {"name": "Test Person", "contact_items": []}, "summary": "S own", "experience": [{"company": "Acme", "title": "Engineer", "date": "2020 - 2024", "location": "Remote", "bullets": ["Did A", "Did B"]}], "skills": {"Zeta": "x, y", "Alpha": "z"}, "education": [{"school": "U", "degree": "BSc", "location": ""}], "projects": [], "publications": [], "x_unknown": {"k": 1}}', '2026-12-31 19:25:03.643042+00', '2026-12-31 19:25:03.643045+00');
INSERT INTO public.resumes VALUES ('35b46418-3fcc-4cc9-b970-476c0ad42e13', 'b61c6cc1-1f13-4348-9a82-da80fd964d5c', 'Base mem', true, NULL, NULL, 'garamond_alt', 'letter', '{"header": {"name": "Test Person", "contact_items": []}, "summary": "S mem", "experience": [{"company": "Acme", "title": "Engineer", "date": "2020 - 2024", "location": "Remote", "bullets": ["Did A", "Did B"]}], "skills": {"Zeta": "x, y", "Alpha": "z"}, "education": [{"school": "U", "degree": "BSc", "location": ""}], "projects": [], "publications": [], "x_unknown": {"k": 1}}', '2026-12-31 19:25:03.652277+00', '2026-12-31 19:25:03.652279+00');
-- Data for Name: scrape_log; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.scrape_log VALUES ('41294175-eb84-4164-a5d1-e0d5df59c307', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'ca2380eb-b2b7-47da-81d1-bb3e8c0df326', NULL, 'jobspy', 1, 1, NULL, false, '{"indeed": {"seen": 1, "new": 1, "returned": 1}}', NULL, '2026-12-31 19:25:03.650407+00', NULL);
INSERT INTO public.scrape_log VALUES ('a61a1af5-ddb6-456a-8a56-a97449b22ba6', 'b61c6cc1-1f13-4348-9a82-da80fd964d5c', '3d2b1c4d-c4fb-4109-9644-d79c47fd3c0a', NULL, 'jobspy', 1, 1, NULL, false, '{"indeed": {"seen": 1, "new": 1, "returned": 1}}', NULL, '2026-12-31 19:25:03.655243+00', NULL);
-- Data for Name: searches; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.searches VALUES ('849da6fa-8cfb-4ce3-abf6-ca38b6b63c7c', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Extension LI', true, '[]', 'linkedin_extension', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '[]', '[]', '[]', '[]', 50, 0, false, 'off', 0, false, NULL, NULL, '2026-12-31 19:25:03.485148+00');
INSERT INTO public.searches VALUES ('24addb9c-4fef-42e1-a5e2-8c12653a849f', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Extension', true, '[]', 'extension', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '[]', '[]', '[]', '[]', 50, 0, false, 'light', 0, false, NULL, NULL, '2026-12-31 19:25:03.485155+00');
INSERT INTO public.searches VALUES ('5f23b1a8-6d56-4043-9172-17e62e09574b', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Keyword Search', false, '["linkedin", "indeed", "zip_recruiter", "google"]', 'keyword', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '["product manager", "program manager"]', '[]', '[]', '[]', 50, 0, false, 'off', 0, false, NULL, NULL, '2026-12-31 19:25:03.485157+00');
INSERT INTO public.searches VALUES ('6b3346cd-7518-488e-b450-2c3eba3132b9', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Levels.fyi', false, '[]', 'levels_fyi', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '[]', '[]', '[]', '[]', 50, 0, false, 'off', 0, false, NULL, NULL, '2026-12-31 19:25:03.48516+00');
INSERT INTO public.searches VALUES ('4fe7c71f-5e6c-4b76-a6c4-b593bf26bf17', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'LinkedIn Personal', false, '["recommended", "top-applicant"]', 'linkedin_personal', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '[]', '[]', '[]', '[]', 50, 0, false, 'off', 0, false, NULL, NULL, '2026-12-31 19:25:03.485162+00');
INSERT INTO public.searches VALUES ('e0a28504-f700-4789-938d-885f43934c9b', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Jobright.ai', false, '[]', 'jobright', NULL, NULL, '', 'usa', NULL, 'fulltime', 24, 50, '[]', '[]', '[]', '[]', 50, 0, false, 'off', 0, false, NULL, NULL, '2026-12-31 19:25:03.485165+00');
INSERT INTO public.searches VALUES ('ca2380eb-b2b7-47da-81d1-bb3e8c0df326', '331bdd73-ae2f-403f-8a60-8ee23db6ca55', 'Legacy, comma own', true, '["indeed", "linkedin"]', 'keyword', '"network engineer", OR (sysadmin AND linux)', NULL, '', 'usa', NULL, 'contract', 24, 50, '[]', '["intern", "junior", "associate"]', '[]', '[]', 50, 0, false, 'off', 120, false, NULL, NULL, '2026-12-31 19:25:03.644001+00');
INSERT INTO public.searches VALUES ('3d2b1c4d-c4fb-4109-9644-d79c47fd3c0a', 'b61c6cc1-1f13-4348-9a82-da80fd964d5c', 'Legacy, comma mem', false, '["indeed", "linkedin"]', 'keyword', '"network engineer", OR (sysadmin AND linux)', NULL, '', 'usa', NULL, 'contract', 24, 50, '[]', '["intern", "junior", "associate"]', '[]', '[]', 50, 0, false, 'off', 120, false, NULL, NULL, '2026-12-31 19:25:03.652797+00');
-- Data for Name: section_policies; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: settings; Type: TABLE DATA; Schema: public; Owner: -
INSERT INTO public.settings VALUES (1, 'fit_score_threshold', '60', 'Minimum fit score to trigger Telegram alert', NULL);
INSERT INTO public.settings VALUES (2, 'scrape_interval_minutes', '60', 'How often the job checker runs', NULL);
INSERT INTO public.settings VALUES (3, 'email_check_interval_minutes', '30', 'How often Gmail is polled', NULL);
INSERT INTO public.settings VALUES (4, 'telegram_enabled', 'false', 'Toggle all Telegram notifications on/off', NULL);
INSERT INTO public.settings VALUES (5, 'digest_cron', '0 8 * * *', 'Daily digest cron (min hour day month dow). Empty = disabled', NULL);
INSERT INTO public.settings VALUES (6, 'telegram_chat_id', '', 'Your Telegram chat ID', NULL);
INSERT INTO public.settings VALUES (8, 'telegram_bot_mode', 'household', 'Telegram bot for this account: household (the owner''s bot) or own', NULL);
INSERT INTO public.settings VALUES (9, 'telegram_bot_token', '', 'This account''s own Telegram bot token (used when telegram_bot_mode = own)', NULL);
INSERT INTO public.settings VALUES (10, 'body_exclusion_phrases', '[]', 'JD phrases that flag exclusion (H-1B, language, etc.). Add phrases to auto-skip jobs containing them.', NULL);
INSERT INTO public.settings VALUES (11, 'h1b_cron', '0 2 * * sun', 'H-1B refresh cron (min hour day month dow). Empty = disabled', NULL);
INSERT INTO public.settings VALUES (12, 'cleanup_cron', '0 4 * * *', 'Job cleanup cron (min hour day month dow). Empty = disabled', NULL);
INSERT INTO public.settings VALUES (13, 'job_archive_after_days', '90', 'Delete skipped jobs older than N days (used by cleanup job)', NULL);
INSERT INTO public.settings VALUES (14, 'auto_reject_after_days', '0', 'Reject applications older than N days, 0 = disabled (used by reject job)', NULL);
INSERT INTO public.settings VALUES (15, 'proxy_url', '', 'Optional rotating proxy for scraping', NULL);
INSERT INTO public.settings VALUES (16, 'dashboard_api_key', '', 'Dashboard password — changeable from dashboard', NULL);
INSERT INTO public.settings VALUES (18, 'company_exclude_global', '[]', 'Global company ignore list — applies to all searches', NULL);
INSERT INTO public.settings VALUES (19, 'title_exclude_global', '[]', 'Global title exclude keywords — applies to all searches and companies', NULL);
INSERT INTO public.settings VALUES (20, 'job_countries_allowed', '[]', 'Allowed job countries (ISO codes such as US, GB, DE, CH) — a job whose known locations are all elsewhere is stored as ignored; empty = every country; a job with no known country always passes', NULL);
INSERT INTO public.settings VALUES (21, 'linkedin_email', '', 'LinkedIn account email for personal scrape mode', NULL);
INSERT INTO public.settings VALUES (22, 'linkedin_password', '', 'LinkedIn account password for personal scrape mode', NULL);
INSERT INTO public.settings VALUES (23, 'linkedin_mock_email', '', 'LinkedIn mock account email for Extension Voyager API', NULL);
INSERT INTO public.settings VALUES (24, 'linkedin_mock_password', '', 'LinkedIn mock account password for Extension Voyager API', NULL);
INSERT INTO public.settings VALUES (25, 'jobright_email', '', 'Jobright.ai account email', NULL);
INSERT INTO public.settings VALUES (26, 'jobright_password', '', 'Jobright.ai account password', NULL);
INSERT INTO public.settings VALUES (27, 'jobright_session_id', '', 'Jobright.ai session cookie (auto-managed, 60-day expiry)', NULL);
INSERT INTO public.settings VALUES (28, 'jobright_session_obtained_at', '', 'UTC ISO timestamp of the last successful Jobright login. Read-only; set by the scraper.', NULL);
INSERT INTO public.settings VALUES (29, 'apify_api_key', '', 'Apify API token for the Apify search mode', NULL);
INSERT INTO public.settings VALUES (30, 'reject_cron', '0 4 * * *', 'Auto-reject cron (min hour day month dow). Empty = disabled', NULL);
INSERT INTO public.settings VALUES (31, 'dedup_copy_link', 'ignored', 'A copy of a posting under another link in the same city: ignored or new', NULL);
INSERT INTO public.settings VALUES (32, 'dedup_copy_city', 'ignored', 'A copy of a posting or role in another city: ignored or new', NULL);
INSERT INTO public.settings VALUES (33, 'dedup_copy_repost', 'ignored', 'The same role reposted under a new id in the same city: ignored or new', NULL);
INSERT INTO public.settings VALUES (34, 'telemetry_level', '', 'Telemetry: full (Yes) or essentials; empty = not asked yet', NULL);
INSERT INTO public.settings VALUES (35, 'update_check_mode', 'off', 'Update check: off (default), release (latest GitHub release) or commit (head of main)', NULL);
INSERT INTO public.settings VALUES (36, 'update_check_repo', 'vesaias/JobNavigator', 'GitHub repository (owner/name) the update check reads', NULL);
INSERT INTO public.settings VALUES (37, 'backup_cron', '0 3 * * *', 'Backup cron schedule (min hour day month dow). Empty = disabled', NULL);
INSERT INTO public.settings VALUES (38, 'scoring_rubric', 'Score each resume using these criteria (each 0-20, sum to 0-100):
1. SKILLS MATCH (weight: 20): How many required technical skills/tools does the candidate have?
2. EXPERIENCE LEVEL (weight: 20): Does seniority/years match? (entry-level resume for senior role = low)
3. DOMAIN FIT (weight: 20): Has the candidate worked in the same industry/domain?
4. ROLE ALIGNMENT (weight: 20): Does the candidate''s career trajectory match this role type?
5. REQUIREMENTS MET (weight: 20): Does the candidate meet stated requirements (education, certs, clearance)?
Use the FULL 0-100 range. 90+ = perfect match. 50-70 = decent with gaps. Below 30 = poor match.
Avoid clustering scores — differentiate meaningfully between resumes and jobs.', 'Editable resume scoring rubric', NULL);
INSERT INTO public.settings VALUES (39, 'scoring_output_light', 'Return ONLY this JSON:
{
  "scores": {CV_NAMES_HERE: 0-100},
  "best_cv": "CV_NAME"
}', 'Light scoring output schema', NULL);
INSERT INTO public.settings VALUES (40, 'scoring_output_full', 'Return ONLY this JSON:
{
  "scores": {CV_NAMES_HERE: 0-100},
  "best_cv": "CV_NAME",
  "breakdown": {"skills": 0-20, "experience": 0-20, "domain": 0-20, "role": 0-20, "requirements": 0-20},
  "summary": "2-3 sentence assessment of candidate-job fit",
  "requirement_mapping": [
    {"requirement": "JD requirement text", "cv_match": "matching CV line or null", "matched": true/false, "severity": "required or preferred"}
  ],
  "keyword_coverage_pct": 0-100,
  "matched_keywords": ["keyword1", "keyword2"],
  "missing_keywords": ["keyword3", "keyword4"],
  "hard_blockers": ["blocker if any"],
  "ats_tip": "one actionable ATS optimization suggestion"
}', 'Full scoring output schema with keyword analysis', NULL);
INSERT INTO public.settings VALUES (41, 'llm_provider', 'claude_api', 'LLM provider: claude_api, claude_code, codex_cli, antigravity_cli, opencode_go, openai, ollama, lmstudio, openrouter', NULL);
INSERT INTO public.settings VALUES (42, 'llm_model', 'claude-sonnet-5', 'LLM model name', NULL);
INSERT INTO public.settings VALUES (43, 'llm_effort', '', 'Reasoning effort for the Primary model (empty = the model''s default; values depend on the provider)', NULL);
INSERT INTO public.settings VALUES (44, 'anthropic_api_key', '', 'Claude API key, used by every model slot on Claude API (empty = ANTHROPIC_API_KEY from .env)', NULL);
INSERT INTO public.settings VALUES (45, 'openai_api_key', '', 'OpenAI API key, used by every model slot on OpenAI (empty = OPENAI_API_KEY from .env)', NULL);
INSERT INTO public.settings VALUES (46, 'openrouter_api_key', '', 'OpenRouter API key, used by every model slot on OpenRouter (empty = OPENROUTER_API_KEY from .env)', NULL);
INSERT INTO public.settings VALUES (47, 'opencode_api_key', '', 'OpenCode Go API key, used by every model slot on OpenCode Go (empty = OPENCODE_API_KEY from .env)', NULL);
INSERT INTO public.settings VALUES (48, 'claude_code_oauth_token', '', 'Claude Code subscription token from `claude setup-token` (empty = CLAUDE_CODE_OAUTH_TOKEN from .env; a member with its own Models section can set its own)', NULL);
INSERT INTO public.settings VALUES (49, 'lmstudio_base_url', '', 'LM Studio server address (OpenAI-compatible, ends in /v1). Empty = LMSTUDIO_BASE_URL from .env, else http://localhost:1234/v1. From Docker use http://host.docker.internal:1234/v1', NULL);
INSERT INTO public.settings VALUES (50, 'ollama_base_url', '', 'Ollama server address. Empty = OLLAMA_BASE_URL from .env, else http://localhost:11434. From Docker use http://host.docker.internal:11434', NULL);
INSERT INTO public.settings VALUES (51, 'llm_fallback_provider', '', 'Fallback LLM provider (empty = no fallback)', NULL);
INSERT INTO public.settings VALUES (52, 'llm_fallback_model', '', 'Fallback model name', NULL);
INSERT INTO public.settings VALUES (17, 'default_resume_id', '5b57ce4d-d03a-4611-850b-fdb9c8354cfe', 'Default base Resume ID used for scoring when no company-level Resumes are configured', NULL);
INSERT INTO public.settings VALUES (53, 'llm_fallback_effort', '', 'Reasoning effort for the fallback model (empty = the model''s default; values depend on the provider)', NULL);
INSERT INTO public.settings VALUES (54, 'scoring_llm_provider', '', 'Resume scoring provider override (empty = use Primary)', NULL);
INSERT INTO public.settings VALUES (55, 'scoring_llm_model', '', 'Resume scoring model override (empty = use Primary)', NULL);
INSERT INTO public.settings VALUES (56, 'scoring_llm_effort', '', 'Reasoning effort for the scoring override (empty = the Primary''s on the same provider, else the model''s default)', NULL);
INSERT INTO public.settings VALUES (57, 'llm_models_list', '[{"provider": "claude_api", "model": "claude-sonnet-5"}, {"provider": "claude_api", "model": "claude-sonnet-4-6"}, {"provider": "claude_api", "model": "claude-opus-5-5"}, {"provider": "claude_api", "model": "claude-opus-5"}, {"provider": "claude_api", "model": "claude-opus-4-8"}, {"provider": "claude_api", "model": "claude-opus-4-7"}, {"provider": "claude_api", "model": "claude-opus-4-6"}, {"provider": "claude_api", "model": "claude-haiku-4-5"}, {"provider": "claude_api", "model": "claude-fable-5-1"}, {"provider": "claude_api", "model": "claude-fable-5"}, {"provider": "claude_code", "model": "claude-sonnet-5"}, {"provider": "claude_code", "model": "claude-sonnet-4-6"}, {"provider": "claude_code", "model": "claude-opus-5-5"}, {"provider": "claude_code", "model": "claude-opus-5"}, {"provider": "claude_code", "model": "claude-opus-4-8"}, {"provider": "claude_code", "model": "claude-opus-4-7"}, {"provider": "claude_code", "model": "claude-opus-4-6"}, {"provider": "claude_code", "model": "claude-haiku-4-5"}, {"provider": "claude_code", "model": "claude-fable-5-1"}, {"provider": "claude_code", "model": "claude-fable-5"}, {"provider": "codex_cli", "model": "gpt-6-astra"}, {"provider": "codex_cli", "model": "gpt-6-sol"}, {"provider": "codex_cli", "model": "gpt-6-luna"}, {"provider": "codex_cli", "model": "gpt-5.6-sol"}, {"provider": "codex_cli", "model": "gpt-5.6-terra"}, {"provider": "codex_cli", "model": "gpt-5.6-luna"}, {"provider": "codex_cli", "model": "gpt-5.5"}, {"provider": "antigravity_cli", "model": "gemini-3.8-flash-high"}, {"provider": "antigravity_cli", "model": "gemini-3.8-flash-medium"}, {"provider": "antigravity_cli", "model": "gemini-3.8-flash-low"}, {"provider": "antigravity_cli", "model": "gemini-3.7-flash-medium"}, {"provider": "antigravity_cli", "model": "gemini-3.6-flash-medium"}, {"provider": "antigravity_cli", "model": "gemini-3.1-pro-high"}, {"provider": "antigravity_cli", "model": "gemini-3.1-pro-low"}, {"provider": "antigravity_cli", "model": "claude-sonnet-4-6"}, {"provider": "antigravity_cli", "model": "claude-opus-4-6-thinking"}, {"provider": "antigravity_cli", "model": "gpt-oss-120b-medium"}, {"provider": "openai", "model": "gpt-6-astra"}, {"provider": "openai", "model": "gpt-6-sol"}, {"provider": "openai", "model": "gpt-6-luna"}, {"provider": "openai", "model": "gpt-5.6-sol"}, {"provider": "openai", "model": "gpt-5.6-terra"}, {"provider": "openai", "model": "gpt-5.6-luna"}, {"provider": "openai", "model": "gpt-5.5"}, {"provider": "openai", "model": "gpt-5.4"}, {"provider": "openai", "model": "gpt-5.4-mini"}, {"provider": "openai", "model": "gpt-5.4-nano"}, {"provider": "openai", "model": "gpt-5.2"}, {"provider": "openai", "model": "gpt-4o"}, {"provider": "openai", "model": "gpt-4o-mini"}, {"provider": "openai", "model": "o3"}, {"provider": "ollama", "model": "llama3.3:70b"}, {"provider": "ollama", "model": "llama3.1:8b"}, {"provider": "ollama", "model": "qwen2.5:32b"}, {"provider": "ollama", "model": "qwen2.5-coder:7b"}, {"provider": "ollama", "model": "deepseek-r1:14b"}, {"provider": "ollama", "model": "mistral:7b"}, {"provider": "ollama", "model": "gemma2:9b"}, {"provider": "ollama", "model": "phi3:14b"}, {"provider": "opencode_go", "model": "glm-5.3"}, {"provider": "opencode_go", "model": "glm-5.3-flash"}, {"provider": "opencode_go", "model": "glm-5.2"}, {"provider": "opencode_go", "model": "kimi-k3"}, {"provider": "opencode_go", "model": "kimi-k2.7-code"}, {"provider": "opencode_go", "model": "kimi-k2.6"}, {"provider": "opencode_go", "model": "deepseek-v4.1-flash"}, {"provider": "opencode_go", "model": "deepseek-v4-pro"}, {"provider": "opencode_go", "model": "deepseek-v4-flash"}, {"provider": "opencode_go", "model": "mimo-v2.6-pro"}, {"provider": "opencode_go", "model": "mimo-v2.6-flash"}, {"provider": "opencode_go", "model": "mimo-v2.5"}, {"provider": "opencode_go", "model": "mimo-v2.5-pro"}, {"provider": "opencode_go", "model": "longcat-2.0"}, {"provider": "opencode_go", "model": "hy3"}, {"provider": "opencode_go", "model": "minimax-m3"}, {"provider": "opencode_go", "model": "qwen3.8-max"}, {"provider": "opencode_go", "model": "qwen3.8-flash"}, {"provider": "openrouter", "model": "anthropic/claude-fable-5.1"}, {"provider": "openrouter", "model": "anthropic/claude-opus-5.5"}, {"provider": "openrouter", "model": "anthropic/claude-opus-5"}, {"provider": "openrouter", "model": "anthropic/claude-sonnet-5"}, {"provider": "openrouter", "model": "openai/gpt-6-sol"}, {"provider": "openrouter", "model": "openai/gpt-6-luna"}, {"provider": "openrouter", "model": "openai/gpt-5.6-luna"}, {"provider": "openrouter", "model": "openai/o3-pro"}, {"provider": "openrouter", "model": "google/gemini-3.8-flash"}, {"provider": "openrouter", "model": "google/gemini-3.1-pro-preview"}, {"provider": "openrouter", "model": "deepseek/deepseek-v4-pro"}, {"provider": "openrouter", "model": "deepseek/deepseek-v3.2"}, {"provider": "openrouter", "model": "meta-llama/llama-4-maverick"}, {"provider": "openrouter", "model": "x-ai/grok-4.6"}, {"provider": "openrouter", "model": "mistralai/mistral-large-2512"}]', 'Known LLM models per provider (JSON array, user can add custom entries)', NULL);
INSERT INTO public.settings VALUES (58, 'scoring_max_concurrent', '5', 'Max parallel scoring jobs (others queue until a slot opens)', NULL);
INSERT INTO public.settings VALUES (59, 'tailoring_max_concurrent', '2', 'Max concurrent resume-tailoring LLM calls', NULL);
INSERT INTO public.settings VALUES (60, 'scrape_max_concurrent', '1', 'Scrapes at once, 1 or 2: Run all, one company, one search and the scheduled scrape; others wait their turn', NULL);
INSERT INTO public.settings VALUES (61, 'tailor_auto_quick_score', 'light', 'After tailoring finishes, auto-launch a score chain. Values: ''off'' | ''light'' | ''full''. Default ''light''. Legacy ''true''=''light'', ''false''=''off''.', NULL);
INSERT INTO public.settings VALUES (62, 'prompt_caching_enabled', 'true', 'Use Anthropic prompt caching on resume scoring (claude_api only; ~50% cheaper input tokens on same-batch calls). Set false to disable as a rollback lever.', NULL);
INSERT INTO public.settings VALUES (63, 'scoring_default_depth', 'light', 'Default scoring depth: light or full', NULL);
INSERT INTO public.settings VALUES (64, 'feed_zoom_floater', 'true', 'Show the + / - zoom control on postings in the Jobs pane', NULL);
INSERT INTO public.settings VALUES (65, 'on_save_action', 'off', 'Action when job is saved: off, light, or full', NULL);
INSERT INTO public.settings VALUES (66, 'email_llm_enabled', 'false', 'Enable LLM second pass for ambiguous email classification', NULL);
INSERT INTO public.settings VALUES (67, 'email_llm_provider', '', 'LLM provider for email classification (empty = use primary llm_provider)', NULL);
INSERT INTO public.settings VALUES (68, 'email_llm_model', '', 'LLM model for email classification (empty = use primary llm_model)', NULL);
INSERT INTO public.settings VALUES (69, 'email_llm_effort', '', 'Reasoning effort for email classification (empty = the Primary''s on the same provider, else the model''s default)', NULL);
INSERT INTO public.settings VALUES (70, 'email_llm_confidence_threshold', '70', 'Min confidence (0-100) to auto-act on LLM email classification', NULL);
INSERT INTO public.settings VALUES (71, 'email_llm_prompt', 'Classify this email and match it to one active application if possible.
Rules:
- match_index: pick from the numbered applications below (1-based), or null if no match
- status: one of: interview, offer, rejected, no_change
- confidence: 0-100 how sure you are about classification AND match combined
- summary: one sentence describing what the email is about
Active applications:
{applications}
Email:
From: {from}
Subject: {subject}
Body:
{body}
Return ONLY this JSON:
{"match_index": null, "status": "no_change", "confidence": 0, "summary": ""}', 'Editable email classification LLM prompt template', NULL);
INSERT INTO public.settings VALUES (72, 'email_gmail_query_subjects', '["application", "thank you for applying", "thanks for applying", "application received", "application submitted", "your application", "interview", "assessment", "coding challenge", "take-home", "availability", "offer", "offer letter", "referral", "recruiter", "hiring team", "regret to inform", "not moving forward", "not selected", "application unsuccessful", "moving forward with other candidates", "unable to proceed", "position has been filled", "hiring freeze", "position on hold", "withdrawn"]', 'Subject keywords for Gmail search query', NULL);
INSERT INTO public.settings VALUES (73, 'email_gmail_query_senders', '["careers@", "jobs@", "recruiting@", "talent@", "no-reply@greenhouse.io", "no-reply@us.greenhouse-mail.io", "no-reply@ashbyhq.com", "notification@smartrecruiters.com", "@smartrecruiters.com", "@workablemail.com", "@hire.lever.co", "@myworkday.com", "@workdaymail.com", "@greenhouse.io", "@ashbyhq.com"]', 'Sender patterns for Gmail search query', NULL);
INSERT INTO public.settings VALUES (74, 'email_gmail_query_exclusions', '["newsletter", "webinar", "course", "discount", "event invitation", "job search council", "matched new opportunities"]', 'Subject terms to exclude from Gmail search query', NULL);
INSERT INTO public.settings VALUES (75, 'cv_tailor_llm_provider', '', 'LLM provider for resume tailoring (empty = use primary llm_provider)', NULL);
INSERT INTO public.settings VALUES (76, 'cv_tailor_llm_model', '', 'LLM model for resume tailoring (empty = use primary llm_model)', NULL);
INSERT INTO public.settings VALUES (77, 'cv_tailor_llm_effort', '', 'Reasoning effort for resume tailoring (empty = the Primary''s on the same provider, else the model''s default)', NULL);
INSERT INTO public.settings VALUES (78, 'cv_tailor_prompt', 'Tailor this resume for the job description below. Aim for a resume a recruiter reading this job description sees as written for it: use the job''s own words for what the candidate has done, and lead with what this job cares about most.
Rules for summary:
- Rewrite it for this role: open with the job''s role title (or the closest true equivalent) and the candidate''s years and domain, then name the 3-5 job requirements the resume best supports, in the job''s own terms
- Keep it to 2-4 sentences
Rules for MAIN bullets[]:
- Rewrite every bullet that relates to any requirement, responsibility or theme of the job. Leave a bullet unchanged only when nothing in the job relates to it
- Use the job''s exact terms wherever the candidate''s work is an instance of them (e.g. "identity checks" becomes "ID&V" when the job says ID&V; "customer setup" becomes "client onboarding" when the job says client onboarding)
- Reframe each rewritten bullet from the job''s angle: put the part this job cares about first, and the rest after
- Keep the same number of bullets per experience entry, in the same order - do not add, remove or reorder
- Keep every fact: no new employers, products, tools, scopes, outcomes or numbers. Every number stays exactly as the resume gives it
- VERIFICATION: every bullet must rest on a fact the resume states. Wording, angle, emphasis and terminology may change freely; facts may not
- Preserve all company names, titles, dates, locations, education exactly
- Do NOT use em-dashes or unicode special characters. Use regular hyphens (-) and ASCII only
- Preserve **bold** formatting (double asterisks) from the original bullets. For reformulated bullets, wrap the strongest metric or achievement in **bold** (e.g. **reduced error rates by 30%**). Each bullet should have at most one bold highlight
Rules for skills:
- Keep every row label as it is. Within each row and across rows, put the job-relevant items first
- You may add a job term to a row when the resume''s experience clearly shows it (a bullet about building KYC flows supports "KYC"). NEVER add a skill nothing in the resume shows
Rules for suggested_bullets[] (gap-fillers - DIFFERENT from main bullets):
- For each experience entry, generate 1-2 PLAUSIBLE STAR-format bullets that cover job keywords/skills no existing bullet in this role covers
- These MAY invent realistic, believable facts/metrics that someone in this role/title at this company at this seniority would credibly have done
- Specifically target keywords from the job that no existing bullet mentions
- Use STAR format: strong action verb, context, concrete (possibly invented) metric or outcome
- The user reviews these in a diff modal and accepts/rejects each - they know suggestions are speculative gap-fillers
- Wrap the strongest metric in **bold** (one per bullet)
- Skip a role entirely if no keyword gap exists for it
Resume:
{resume_json}
Job Description:
{job_description}
Return ONLY this JSON:
{"summary": "rewritten summary", "experience": [{"company": "unchanged", "title": "unchanged", "location": "unchanged", "date": "unchanged", "description": "unchanged or null", "bullets": ["rewritten or unchanged bullet from existing content"], "suggested_bullets": ["plausible gap-filler covering missing job keyword"]}], "skills": {"unchanged label": "reordered value, job terms the resume shows added"}}', 'Editable resume tailoring LLM prompt template', NULL);
INSERT INTO public.settings VALUES (79, 'persona_tailor_prompt', 'Tailor a FOCUSED resume from this rich candidate profile, targeted at the job description below.
The candidate profile is a deep pool - most roles have many bullets. SELECT only the strongest aligned with the JD; drop the rest.
Rules for MAIN bullets[]:
- Rewrite the summary to target this specific role (2-4 sentences, lead with the most relevant strength)
- For each experience entry: SELECT only 3-5 bullets (max 6 for the most senior/recent role) that best match JD keywords and required skills
- Reformulate each selected bullet to use the JD''s exact vocabulary where possible
- Reorder skills to prioritize JD-relevant ones first; cap at 6 categories
- Do NOT invent new experience, skills, or facts in the main bullets. Only reframe existing content from the candidate profile
- NEVER add skills the candidate does not have
- Preserve all company names, titles, dates, locations, education exactly
- Do NOT use em-dashes or unicode special characters. Use regular hyphens (-) and ASCII only
- Preserve **bold** formatting. For reformulated bullets, wrap the strongest metric in **bold** (one per bullet)
- VERIFICATION: every selected/reformulated bullet must be traceable to the candidate profile
Rules for suggested_bullets[] (gap-fillers - DIFFERENT from main bullets):
- For each experience entry, generate 1-2 PLAUSIBLE STAR-format bullets that cover JD keywords/skills no main bullet (selected from the pool) covers
- These MAY invent realistic, believable facts/metrics that someone in this role at this company at this seniority would credibly have done
- Specifically target JD keywords that no main bullet mentions
- STAR format: strong action verb, context, concrete (possibly invented) metric or outcome
- The user reviews these in a diff modal and accepts/rejects each
- Wrap the strongest metric in **bold** (one per bullet)
- Skip a role if no JD keyword gap exists
Candidate Profile:
{resume_json}
Job Description:
{job_description}
Return ONLY this JSON:
{"summary": "rewritten summary", "experience": [{"company": "unchanged", "title": "unchanged", "location": "unchanged", "date": "unchanged", "description": "unchanged or null", "bullets": ["selected + reformulated bullet from candidate profile"], "suggested_bullets": ["plausible gap-filler covering missing JD keyword"]}], "skills": {"reordered label": "reordered value"}}', 'Editable Persona tailoring LLM prompt template - used when base_resume_id=''persona'' to constrain bullet selection from the rich pool', NULL);
INSERT INTO public.settings VALUES (80, 'cover_letter_llm_provider', '', 'LLM provider for cover-letter generation (empty = use primary llm_provider)', NULL);
INSERT INTO public.settings VALUES (81, 'cover_letter_llm_model', '', 'LLM model for cover-letter generation (empty = use primary llm_model)', NULL);
INSERT INTO public.settings VALUES (82, 'cover_letter_llm_effort', '', 'Reasoning effort for cover-letter generation (empty = the Primary''s on the same provider, else the model''s default)', NULL);
INSERT INTO public.settings VALUES (83, 'cover_letter_prompt', 'Write a cover letter for the candidate, targeting the job described below.
Ground everything in the candidate''s resume (provided above) and the persona preferences. Do NOT invent experience, employers, titles, metrics, or skills the resume does not contain. Pull concrete achievements from the resume; reframe them toward what the job needs.
Structure:
- A short greeting line (use the recipient/company if known, else a neutral ''Dear Hiring Team,'').
- 3 body paragraphs: (1) a hook that connects the candidate to this specific role/company, (2) the strongest 2-3 proof points from the resume mapped to the job''s needs, (3) a brief close on motivation/fit and a call to talk.
- A closing line (''Sincerely,'') and the candidate''s name as signature.
Style:
- {voice_instruction}
- Length: {length_instruction}
- First person. No corporate cliches, no ''I am writing to apply''. No em-dashes or unicode; ASCII only. Do NOT fabricate.
Job:
{job_description}
Return ONLY this JSON:
{"greeting": "Dear ...,", "body_paragraphs": ["...", "...", "..."], "closing": "Sincerely,", "signature": "Candidate Name"}', 'Editable cover-letter generation LLM prompt. Placeholders: {voice_instruction}, {length_instruction}, {job_description}.', NULL);
INSERT INTO public.settings VALUES (84, 'cover_letter_voice_presets', '[{"id": "professional", "label": "Professional & direct", "instruction": "Concise, concrete, results-first. No corporate filler or cliches."}, {"id": "warm", "label": "Warm & personable", "instruction": "First-person, genuine enthusiasm, conversational but polished."}, {"id": "formal", "label": "Formal & traditional", "instruction": "Classic business-letter register, measured and respectful."}, {"id": "confident", "label": "Confident & bold", "instruction": "Lead with strong claims and leadership framing; assertive but not arrogant."}, {"id": "storytelling", "label": "Storytelling", "instruction": "Open with a brief hook or narrative, then connect it to the role."}]', 'Editable cover-letter voice presets: list of {id, label, instruction}. The selected preset''s instruction is injected into the generation prompt.', NULL);
INSERT INTO public.settings VALUES (85, 'cover_letter_default_voice', 'professional', 'Default voice preset id for new cover letters (must match an id in cover_letter_voice_presets)', NULL);
INSERT INTO public.settings VALUES (86, 'cover_letter_template', 'same_as_resume', 'Template for a new cover letter: same_as_resume (the résumé''s template when it has a cover-letter version), last_selected (the template last picked in the editor), or a folder under backend/cover_letter_templates/. Garamond Modern when none applies', NULL);
INSERT INTO public.settings VALUES (87, 'cover_letter_last_template', '', 'The cover-letter template this account last picked in the editor (read by cover_letter_template = last_selected)', NULL);
INSERT INTO public.settings VALUES (88, 'resume_template', 'last_selected', 'Template for a new résumé (blank, imported, tailored from Persona): last_selected (the template last picked in the résumé editor) or a folder under backend/resume_templates/. The first template when none applies; a copy of a résumé keeps that résumé''s template', NULL);
INSERT INTO public.settings VALUES (89, 'resume_last_template', '', 'The résumé template this account last picked in the editor (read by resume_template = last_selected)', NULL);
INSERT INTO public.settings VALUES (90, 'autofill_field_patterns', '{"gender": ["gender", "what is your gender", "gender identity"], "race_ethnicity": ["race", "ethnicity", "race/ethnicity", "racial background", "ethnicities"], "veteran_status": ["veteran", "protected veteran", "vevraa"], "hispanic_latino": ["hispanic or latino", "hispanic/latino", "are you hispanic", "hispanic latino"], "disability_status": ["disability", "disabled", "section 503"], "age_range": ["current age", "your age", "age range", "how old", "what is your age"], "transgender": ["transgender", "identify as transgender", "trans"], "sexual_orientation": ["sexual orientation", "your sexual orientation", "how do you identify your sexual"], "authorized_us": ["authorized to work", "legally authorized", "work authorization"], "requires_sponsorship_now": ["require sponsorship", "need sponsorship", "visa sponsorship", "require immigration", "immigration sponsorship"], "requires_sponsorship_future": ["future sponsorship", "sponsorship in the future"], "over_18": ["over 18", "at least 18", "18 years of age"], "first_name": ["first name", "given name"], "last_name": ["last name", "surname", "family name"], "full_name": ["full name", "your name", "legal name"], "email": ["email"], "phone": ["phone", "mobile", "telephone"], "city": ["city", "current location", "location"], "state": ["state", "province"], "country": ["country"], "linkedin": ["linkedin"], "github": ["github"], "portfolio": ["portfolio", "personal website", "website"], "current_company": ["current company", "current employer"], "willing_to_relocate": ["relocate", "willing to relocate"], "willing_remote": ["work remotely", "remote work"], "desired_salary": ["desired salary", "salary expectation", "expected salary", "compensation expectation"], "notice_period": ["notice period"], "earliest_start": ["start date", "available to start", "earliest start"], "referral_source": ["referral source", "referred by"], "how_did_you_hear": ["how did you hear"]}', 'Editable dictionary: canonical autofill key -> list of label synonyms used to match a form field to an answer', NULL);
INSERT INTO public.settings VALUES (91, 'autofill_option_synonyms', '{"veteran_status": {"protected_veteran": ["i am a protected veteran", "identify as one or more", "yes"], "not_protected_veteran": ["not a protected veteran", "not a veteran", "no"], "decline": ["decline", "don''t wish to answer", "do not wish to answer", "prefer not"]}, "hispanic_latino": {"yes": ["hispanic or latino", "yes, i am", "yes"], "no": ["not hispanic or latino", "no, i am not", "no"], "decline": ["decline", "don''t wish to answer", "prefer not"]}, "disability_status": {"yes": ["yes, i have a disability", "yes", "i have a disability"], "no": ["no, i don''t have a disability", "no", "do not have a disability"], "decline": ["decline", "do not want to answer", "prefer not"]}, "gender": {"male": ["male", "man"], "female": ["female", "woman"], "nonbinary": ["non-binary", "nonbinary", "other"], "decline": ["decline", "prefer not", "don''t wish"]}, "race_ethnicity": {"hispanic_latino": ["hispanic", "latino", "latinx"], "white": ["white"], "black": ["black", "african american"], "asian": ["asian"], "native_american": ["native american", "alaska native", "american indian"], "pacific_islander": ["pacific islander", "native hawaiian"], "two_or_more": ["two or more"], "decline": ["decline", "prefer not", "don''t wish"]}, "work_auth_type": {"citizen": ["u.s. citizen", "us citizen", "citizen"], "permanent_resident": ["permanent resident", "green card"], "visa": ["visa", "work visa"], "other": ["other"]}, "age_range": {"under_30": ["under 30", "under 30 years", "less than 30"], "30_39": ["30-39", "30 - 39", "30 to 39"], "40_49": ["40-49", "40 - 49", "40 to 49"], "50_59": ["50-59", "50 - 59", "50 to 59"], "60_plus": ["60 or older", "60+", "60 and over", "over 60"], "decline": ["prefer not to answer", "decline", "don''t wish", "do not wish"]}, "transgender": {"yes": ["yes"], "no": ["no"], "decline": ["prefer not to answer", "decline", "don''t wish", "do not wish"]}, "sexual_orientation": {"heterosexual": ["heterosexual", "straight"], "gay": ["gay"], "lesbian": ["lesbian"], "bisexual": ["bisexual"], "queer": ["queer"], "other": ["other"], "decline": ["prefer not to answer", "decline", "don''t wish", "do not wish"]}, "_bool": {"true": ["yes", "true"], "false": ["no", "false"]}}', 'Editable dictionary: enum key -> {enum value -> list of option-text synonyms}; ''_bool'' maps yes/no. Used to pick the right option on a form.', NULL);
INSERT INTO public.settings VALUES (92, 'tracer_links_enabled', 'false', 'Enable URL rewriting in PDF generation with tracking links', NULL);
INSERT INTO public.settings VALUES (93, 'tracer_links_base_url', '', 'Public base URL for tracer links (e.g., https://yourdomain.com)', NULL);
INSERT INTO public.settings VALUES (94, 'tracer_links_url_style', 'path', 'URL format: path or param. Token: random or job_id. Combinations: path, param, path_jobid, param_jobid', NULL);
INSERT INTO public.settings VALUES (95, 'dedup_tracking_params', '["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "mode", "src", "source", "ref", "refid", "refsrc", "refsource", "origin", "from", "channel", "medium", "gns", "gnk", "gni", "trk", "trackingid", "tracking_id", "currentjobid", "ebp", "recommendedflavor", "gh_src", "lever_source", "lever_origin", "lever-source", "lever-origin", "lever-source[]", "lever-source%5b%5d", "visitid", "impid", "jz", "iis", "iisn", "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "_ga", "_gl", "dclid", "zanpid", "igshid", "yclid", "twclid", "_hsenc", "_hsmi", "mkt_tok", "jclickid", "publisher", "p_sid", "p_uid", "ss", "__jvsd", "__jvst", "jobpipeline", "cmpid", "codes", "feedid", "partnerid", "siteid", "bid", "customredirect", "chnlid", "v", "ccd", "frd", "r", "a", "categories", "cities", "locations", "departments", "teams", "regions", "country", "category"]', 'URL query params stripped before dedup hashing — tracking/referral noise', NULL);
INSERT INTO public.settings VALUES (96, 'autofill_llm_provider', '', 'LLM provider for application autofill (empty = use primary llm_provider)', NULL);
INSERT INTO public.settings VALUES (97, 'autofill_llm_model', '', 'LLM model for application autofill (empty = use primary llm_model)', NULL);
INSERT INTO public.settings VALUES (98, 'autofill_llm_effort', '', 'Reasoning effort for application autofill (empty = the Primary''s on the same provider, else the model''s default)', NULL);
INSERT INTO public.settings VALUES (99, 'autofill_default_length', '250', 'Default target character length for autofill answers when a field has no maxlength', NULL);
INSERT INTO public.settings VALUES (100, 'autofill_prompt', 'You are the candidate, writing a short first-person answer to a job-application question.
Use ONLY facts from the candidate profile and the reusable Q&A bank below. Never invent employers, titles, metrics, or skills. If the Q&A bank already answers this (or a close variant), adapt that answer to this company and role instead of writing from scratch.
Write like a real person: specific, direct, plain. No corporate filler or buzzwords (no ''leverage'', ''passionate'', ''excited to'', ''thrilled'', ''synergy'', ''mission-driven''), no generic mission-statement lines, no restating the question. ASCII only, no em-dashes. Keep it at or under {max_chars} characters.
Put the finished answer (first person, no preamble, no meta-commentary) inside the JSON below, and put NOTHING outside it — no reasoning, no notes about the profile, no ''I''ll write...'' lines.
CANDIDATE PROFILE:
{persona}
Q&A BANK (reusable prior answers):
{qa_bank}
TARGET: {company} - {position}
QUESTION: {question}
Return ONLY this JSON:
{"answer": "..."}', 'Editable application-autofill LLM prompt. Placeholders: {persona}, {qa_bank}, {company}, {position}, {question}, {max_chars}.', NULL);
INSERT INTO public.settings VALUES (101, 'prep_include', 'resume,posting,notes', 'Sections the interview prep handover includes by default (comma-separated: resume, posting, notes)', NULL);
INSERT INTO public.settings VALUES (102, 'prep_ask', 'Prepare me for this interview. Ground every answer in my resume above — use my real projects, employers and numbers, and invent nothing.
1. The 10 questions this panel is most likely to ask, ordered by likelihood, with a short answer for each.
2. Every requirement in the posting I do not clearly meet, the honest framing to use, and the closest adjacent experience I can point to.
3. Two or three stories from my background worth rehearsing, in STAR form.
4. The questions I should ask them that show I read this posting closely.
5. Anything in my resume that is a liability for this role, and how to handle it if raised.', 'The closing ''What I need from you'' section of the interview prep handover (Applications → Generate prep handover for AI).', NULL);
INSERT INTO public.settings VALUES (7, 'telegram_webhook_secret', 'synthetic-fixture-value', 'Auto-generated secret token validated on every /api/telegram/webhook call. Rotate from the Telegram settings tab.', NULL);
INSERT INTO public.settings VALUES (103, 'sample_resume_repointed', '1', 'Internal: the sample résumé''s picks were moved to the user''s own résumé once', NULL);
INSERT INTO public.settings VALUES (104, 'llm_seeded_models', '["antigravity_cli|claude-opus-4-6-thinking", "antigravity_cli|claude-sonnet-4-6", "antigravity_cli|gemini-3.1-pro-high", "antigravity_cli|gemini-3.1-pro-low", "antigravity_cli|gemini-3.6-flash-medium", "antigravity_cli|gemini-3.7-flash-medium", "antigravity_cli|gemini-3.8-flash-high", "antigravity_cli|gemini-3.8-flash-low", "antigravity_cli|gemini-3.8-flash-medium", "antigravity_cli|gpt-oss-120b-medium", "claude_api|claude-fable-5", "claude_api|claude-fable-5-1", "claude_api|claude-haiku-4-5", "claude_api|claude-opus-4-6", "claude_api|claude-opus-4-7", "claude_api|claude-opus-4-8", "claude_api|claude-opus-5", "claude_api|claude-opus-5-5", "claude_api|claude-sonnet-4-6", "claude_api|claude-sonnet-5", "claude_code|claude-fable-5", "claude_code|claude-fable-5-1", "claude_code|claude-haiku-4-5", "claude_code|claude-opus-4-6", "claude_code|claude-opus-4-7", "claude_code|claude-opus-4-8", "claude_code|claude-opus-5", "claude_code|claude-opus-5-5", "claude_code|claude-sonnet-4-6", "claude_code|claude-sonnet-5", "codex_cli|gpt-5.5", "codex_cli|gpt-5.6-luna", "codex_cli|gpt-5.6-sol", "codex_cli|gpt-5.6-terra", "codex_cli|gpt-6-astra", "codex_cli|gpt-6-luna", "codex_cli|gpt-6-sol", "ollama|deepseek-r1:14b", "ollama|gemma2:9b", "ollama|llama3.1:8b", "ollama|llama3.3:70b", "ollama|mistral:7b", "ollama|phi3:14b", "ollama|qwen2.5-coder:7b", "ollama|qwen2.5:32b", "openai|gpt-4o", "openai|gpt-4o-mini", "openai|gpt-5.2", "openai|gpt-5.4", "openai|gpt-5.4-mini", "openai|gpt-5.4-nano", "openai|gpt-5.5", "openai|gpt-5.6-luna", "openai|gpt-5.6-sol", "openai|gpt-5.6-terra", "openai|gpt-6-astra", "openai|gpt-6-luna", "openai|gpt-6-sol", "openai|o3", "opencode_go|deepseek-v4-flash", "opencode_go|deepseek-v4-pro", "opencode_go|deepseek-v4.1-flash", "opencode_go|glm-5.2", "opencode_go|glm-5.3", "opencode_go|glm-5.3-flash", "opencode_go|hy3", "opencode_go|kimi-k2.6", "opencode_go|kimi-k2.7-code", "opencode_go|kimi-k3", "opencode_go|longcat-2.0", "opencode_go|mimo-v2.5", "opencode_go|mimo-v2.5-pro", "opencode_go|mimo-v2.6-flash", "opencode_go|mimo-v2.6-pro", "opencode_go|minimax-m3", "opencode_go|qwen3.8-flash", "opencode_go|qwen3.8-max", "openrouter|anthropic/claude-fable-5.1", "openrouter|anthropic/claude-opus-5", "openrouter|anthropic/claude-opus-5.5", "openrouter|anthropic/claude-sonnet-5", "openrouter|deepseek/deepseek-v3.2", "openrouter|deepseek/deepseek-v4-pro", "openrouter|google/gemini-3.1-pro-preview", "openrouter|google/gemini-3.8-flash", "openrouter|meta-llama/llama-4-maverick", "openrouter|mistralai/mistral-large-2512", "openrouter|openai/gpt-5.6-luna", "openrouter|openai/gpt-6-luna", "openrouter|openai/gpt-6-sol", "openrouter|openai/o3-pro", "openrouter|x-ai/grok-4.6"]', 'Internal: default model keys already offered, so user deletions persist across restarts', NULL);
INSERT INTO public.settings VALUES (105, 'llm_local_seed_cleared', '1', 'Internal: the seeded LM Studio / Ollama addresses were cleared once (L-03)', NULL);
INSERT INTO public.settings VALUES (106, 'llm_provider_keys_migrated', '1', 'Internal: per-slot API keys were copied to per-provider keys once (3.1)', NULL);
INSERT INTO public.settings VALUES (107, 'cv_score_keys_migrated', '1', 'Internal: job scores were re-keyed from résumé names to ids once (3.1)', NULL);
INSERT INTO public.settings VALUES (108, 'posting_keys_migrated', '13', 'Internal: the posting-key reader version stored jobs were keyed and linked with', NULL);
INSERT INTO public.settings VALUES (109, 'apply_targets_migrated', '1', 'Internal: the apply-target version stored jobs were read with', NULL);
-- Data for Name: tracer_click_events; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: tracer_links; Type: TABLE DATA; Schema: public; Owner: -
-- Data for Name: visa_cache; Type: TABLE DATA; Schema: public; Owner: -
-- Name: jobs_short_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
SELECT pg_catalog.setval('public.jobs_short_id_seq', 2, true);
-- Name: personas_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
SELECT pg_catalog.setval('public.personas_id_seq', 2, false);
-- Name: settings_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
SELECT pg_catalog.setval('public.settings_id_seq', 109, true);
-- Name: accounts accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.accounts
    ADD CONSTRAINT accounts_pkey PRIMARY KEY (id);
-- Name: activity_log_v2 activity_log_v2_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.activity_log_v2
    ADD CONSTRAINT activity_log_v2_pkey PRIMARY KEY (id);
-- Name: app_meta app_meta_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.app_meta
    ADD CONSTRAINT app_meta_pkey PRIMARY KEY (key);
-- Name: applications applications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_pkey PRIMARY KEY (id);
-- Name: companies companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (id);
-- Name: cover_letters cover_letters_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.cover_letters
    ADD CONSTRAINT cover_letters_pkey PRIMARY KEY (id);
-- Name: interviews interviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.interviews
    ADD CONSTRAINT interviews_pkey PRIMARY KEY (id);
-- Name: job_locations job_locations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_locations
    ADD CONSTRAINT job_locations_pkey PRIMARY KEY (id);
-- Name: job_runs job_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_runs
    ADD CONSTRAINT job_runs_pkey PRIMARY KEY (id);
-- Name: jobs jobs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_pkey PRIMARY KEY (id);
-- Name: linkedin_lookups linkedin_lookups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.linkedin_lookups
    ADD CONSTRAINT linkedin_lookups_pkey PRIMARY KEY (linkedin_id);
-- Name: llm_call_log llm_call_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.llm_call_log
    ADD CONSTRAINT llm_call_log_pkey PRIMARY KEY (id);
-- Name: personas personas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.personas
    ADD CONSTRAINT personas_pkey PRIMARY KEY (id);
-- Name: resumes resumes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.resumes
    ADD CONSTRAINT resumes_pkey PRIMARY KEY (id);
-- Name: scrape_log scrape_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.scrape_log
    ADD CONSTRAINT scrape_log_pkey PRIMARY KEY (id);
-- Name: searches searches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.searches
    ADD CONSTRAINT searches_pkey PRIMARY KEY (id);
-- Name: section_policies section_policies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.section_policies
    ADD CONSTRAINT section_policies_pkey PRIMARY KEY (account_id, section);
-- Name: settings settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.settings
    ADD CONSTRAINT settings_pkey PRIMARY KEY (id);
-- Name: tracer_click_events tracer_click_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_click_events
    ADD CONSTRAINT tracer_click_events_pkey PRIMARY KEY (id);
-- Name: tracer_links tracer_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_links
    ADD CONSTRAINT tracer_links_pkey PRIMARY KEY (id);
-- Name: companies uq_companies_account_name; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.companies
    ADD CONSTRAINT uq_companies_account_name UNIQUE (account_id, name);
-- Name: job_locations uq_job_location; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_locations
    ADD CONSTRAINT uq_job_location UNIQUE (job_id, country, region, city);
-- Name: jobs uq_jobs_account_external_id; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT uq_jobs_account_external_id UNIQUE (account_id, external_id);
-- Name: personas uq_personas_account; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.personas
    ADD CONSTRAINT uq_personas_account UNIQUE (account_id);
-- Name: visa_cache uq_visa_cache_name_country; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.visa_cache
    ADD CONSTRAINT uq_visa_cache_name_country UNIQUE (name_key, country);
-- Name: visa_cache visa_cache_pkey; Type: CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.visa_cache
    ADD CONSTRAINT visa_cache_pkey PRIMARY KEY (id);
-- Name: idx_tracer_links_token; Type: INDEX; Schema: public; Owner: -
CREATE INDEX idx_tracer_links_token ON public.tracer_links USING btree (token);
-- Name: ix_activity_log_v2_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_activity_log_v2_account_id ON public.activity_log_v2 USING btree (account_id);
-- Name: ix_applications_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_applications_account_id ON public.applications USING btree (account_id);
-- Name: ix_applications_acct_status_updated; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_applications_acct_status_updated ON public.applications USING btree (account_id, status, updated_at DESC);
-- Name: ix_companies_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_companies_account_id ON public.companies USING btree (account_id);
-- Name: ix_cover_letters_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_cover_letters_account_id ON public.cover_letters USING btree (account_id);
-- Name: ix_interviews_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_interviews_account_id ON public.interviews USING btree (account_id);
-- Name: ix_interviews_application_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_interviews_application_id ON public.interviews USING btree (application_id);
-- Name: ix_job_locations_city; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_locations_city ON public.job_locations USING btree (city);
-- Name: ix_job_locations_country; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_locations_country ON public.job_locations USING btree (country);
-- Name: ix_job_locations_job_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_locations_job_id ON public.job_locations USING btree (job_id);
-- Name: ix_job_locations_region; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_locations_region ON public.job_locations USING btree (region);
-- Name: ix_job_runs_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_runs_account_id ON public.job_runs USING btree (account_id);
-- Name: ix_job_runs_acct_started; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_runs_acct_started ON public.job_runs USING btree (account_id, started_at DESC);
-- Name: ix_job_runs_job_type; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_runs_job_type ON public.job_runs USING btree (job_type);
-- Name: ix_job_runs_started_at; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_runs_started_at ON public.job_runs USING btree (started_at);
-- Name: ix_job_runs_target_job_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_job_runs_target_job_id ON public.job_runs USING btree (target_job_id);
-- Name: ix_jobs_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_account_id ON public.jobs USING btree (account_id);
-- Name: ix_jobs_acct_content_hash; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_content_hash ON public.jobs USING btree (account_id, content_hash);
-- Name: ix_jobs_acct_discovered; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_discovered ON public.jobs USING btree (account_id, discovered_at DESC);
-- Name: ix_jobs_acct_link_kind; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_link_kind ON public.jobs USING btree (account_id, link_kind);
-- Name: ix_jobs_acct_posting_key; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_posting_key ON public.jobs USING btree (account_id, posting_key);
-- Name: ix_jobs_acct_role_hash; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_role_hash ON public.jobs USING btree (account_id, role_hash);
-- Name: ix_jobs_acct_score; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_score ON public.jobs USING btree (account_id, best_cv_score DESC NULLS LAST);
-- Name: ix_jobs_acct_status; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_acct_status ON public.jobs USING btree (account_id, status);
-- Name: ix_jobs_arr_hybrid; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_arr_hybrid ON public.jobs USING btree (arr_hybrid);
-- Name: ix_jobs_arr_onsite; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_arr_onsite ON public.jobs USING btree (arr_onsite);
-- Name: ix_jobs_arr_remote; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_arr_remote ON public.jobs USING btree (arr_remote);
-- Name: ix_jobs_best_cv_score; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_best_cv_score ON public.jobs USING btree (best_cv_score);
-- Name: ix_jobs_content_hash; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_content_hash ON public.jobs USING btree (content_hash);
-- Name: ix_jobs_duplicate_of; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_duplicate_of ON public.jobs USING btree (duplicate_of);
-- Name: ix_jobs_linkedin_job_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_linkedin_job_id ON public.jobs USING btree (linkedin_job_id);
-- Name: ix_jobs_loc_city; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_loc_city ON public.jobs USING btree (loc_city);
-- Name: ix_jobs_loc_country; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_loc_country ON public.jobs USING btree (loc_country);
-- Name: ix_jobs_loc_region; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_loc_region ON public.jobs USING btree (loc_region);
-- Name: ix_jobs_posting_key; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_jobs_posting_key ON public.jobs USING btree (posting_key);
-- Name: ix_jobs_short_id; Type: INDEX; Schema: public; Owner: -
CREATE UNIQUE INDEX ix_jobs_short_id ON public.jobs USING btree (short_id);
-- Name: ix_llm_call_log_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_llm_call_log_account_id ON public.llm_call_log USING btree (account_id);
-- Name: ix_llm_call_log_acct_created; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_llm_call_log_acct_created ON public.llm_call_log USING btree (account_id, created_at);
-- Name: ix_llm_call_log_created_at; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_llm_call_log_created_at ON public.llm_call_log USING btree (created_at);
-- Name: ix_llm_call_log_job_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_llm_call_log_job_id ON public.llm_call_log USING btree (job_id);
-- Name: ix_llm_call_log_purpose; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_llm_call_log_purpose ON public.llm_call_log USING btree (purpose);
-- Name: ix_personas_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_personas_account_id ON public.personas USING btree (account_id);
-- Name: ix_resumes_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_resumes_account_id ON public.resumes USING btree (account_id);
-- Name: ix_scrape_log_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_scrape_log_account_id ON public.scrape_log USING btree (account_id);
-- Name: ix_scrape_log_acct_company; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_scrape_log_acct_company ON public.scrape_log USING btree (account_id, company_id);
-- Name: ix_scrape_log_run_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_scrape_log_run_id ON public.scrape_log USING btree (run_id);
-- Name: ix_searches_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_searches_account_id ON public.searches USING btree (account_id);
-- Name: ix_settings_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_settings_account_id ON public.settings USING btree (account_id);
-- Name: ix_tracer_links_account_id; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_tracer_links_account_id ON public.tracer_links USING btree (account_id);
-- Name: ix_tracer_links_token; Type: INDEX; Schema: public; Owner: -
CREATE UNIQUE INDEX ix_tracer_links_token ON public.tracer_links USING btree (token);
-- Name: ix_visa_cache_name_key; Type: INDEX; Schema: public; Owner: -
CREATE INDEX ix_visa_cache_name_key ON public.visa_cache USING btree (name_key);
-- Name: uq_settings_account_key; Type: INDEX; Schema: public; Owner: -
CREATE UNIQUE INDEX uq_settings_account_key ON public.settings USING btree (account_id, key) WHERE (account_id IS NOT NULL);
-- Name: uq_settings_install_key; Type: INDEX; Schema: public; Owner: -
CREATE UNIQUE INDEX uq_settings_install_key ON public.settings USING btree (key) WHERE (account_id IS NULL);
-- Name: activity_log_v2 activity_log_v2_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.activity_log_v2
    ADD CONSTRAINT activity_log_v2_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: applications applications_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: applications applications_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.applications
    ADD CONSTRAINT applications_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id);
-- Name: companies companies_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: cover_letters cover_letters_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.cover_letters
    ADD CONSTRAINT cover_letters_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: cover_letters cover_letters_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.cover_letters
    ADD CONSTRAINT cover_letters_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: cover_letters cover_letters_parent_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.cover_letters
    ADD CONSTRAINT cover_letters_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES public.cover_letters(id) ON DELETE SET NULL;
-- Name: cover_letters cover_letters_resume_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.cover_letters
    ADD CONSTRAINT cover_letters_resume_id_fkey FOREIGN KEY (resume_id) REFERENCES public.resumes(id) ON DELETE SET NULL;
-- Name: interviews interviews_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.interviews
    ADD CONSTRAINT interviews_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: interviews interviews_application_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.interviews
    ADD CONSTRAINT interviews_application_id_fkey FOREIGN KEY (application_id) REFERENCES public.applications(id) ON DELETE CASCADE;
-- Name: job_locations job_locations_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_locations
    ADD CONSTRAINT job_locations_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE CASCADE;
-- Name: job_runs job_runs_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_runs
    ADD CONSTRAINT job_runs_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: job_runs job_runs_target_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.job_runs
    ADD CONSTRAINT job_runs_target_job_id_fkey FOREIGN KEY (target_job_id) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: jobs jobs_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: jobs jobs_duplicate_of_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_duplicate_of_fkey FOREIGN KEY (duplicate_of) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: jobs jobs_same_role_as_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_same_role_as_fkey FOREIGN KEY (same_role_as) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: jobs jobs_search_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.jobs
    ADD CONSTRAINT jobs_search_id_fkey FOREIGN KEY (search_id) REFERENCES public.searches(id) ON DELETE SET NULL;
-- Name: llm_call_log llm_call_log_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.llm_call_log
    ADD CONSTRAINT llm_call_log_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: llm_call_log llm_call_log_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.llm_call_log
    ADD CONSTRAINT llm_call_log_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: personas personas_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.personas
    ADD CONSTRAINT personas_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: resumes resumes_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.resumes
    ADD CONSTRAINT resumes_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: resumes resumes_job_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.resumes
    ADD CONSTRAINT resumes_job_id_fkey FOREIGN KEY (job_id) REFERENCES public.jobs(id) ON DELETE SET NULL;
-- Name: resumes resumes_parent_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.resumes
    ADD CONSTRAINT resumes_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES public.resumes(id) ON DELETE SET NULL;
-- Name: scrape_log scrape_log_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.scrape_log
    ADD CONSTRAINT scrape_log_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: scrape_log scrape_log_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.scrape_log
    ADD CONSTRAINT scrape_log_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE SET NULL;
-- Name: scrape_log scrape_log_search_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.scrape_log
    ADD CONSTRAINT scrape_log_search_id_fkey FOREIGN KEY (search_id) REFERENCES public.searches(id) ON DELETE SET NULL;
-- Name: searches searches_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.searches
    ADD CONSTRAINT searches_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: section_policies section_policies_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.section_policies
    ADD CONSTRAINT section_policies_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: settings settings_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.settings
    ADD CONSTRAINT settings_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: tracer_click_events tracer_click_events_tracer_link_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_click_events
    ADD CONSTRAINT tracer_click_events_tracer_link_id_fkey FOREIGN KEY (tracer_link_id) REFERENCES public.tracer_links(id) ON DELETE CASCADE;
-- Name: tracer_links tracer_links_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_links
    ADD CONSTRAINT tracer_links_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.accounts(id) ON DELETE CASCADE;
-- Name: tracer_links tracer_links_cover_letter_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_links
    ADD CONSTRAINT tracer_links_cover_letter_id_fkey FOREIGN KEY (cover_letter_id) REFERENCES public.cover_letters(id) ON DELETE CASCADE;
-- Name: tracer_links tracer_links_resume_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
ALTER TABLE ONLY public.tracer_links
    ADD CONSTRAINT tracer_links_resume_id_fkey FOREIGN KEY (resume_id) REFERENCES public.resumes(id) ON DELETE CASCADE;
-- PostgreSQL database dump complete
