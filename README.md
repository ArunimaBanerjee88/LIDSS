<div align="center">

# ATLASS AI

### Location Intelligence Decision Support System

**Evidence-led location assessment, transparent benchmarking, and structured investment decision support.**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![JavaScript](https://img.shields.io/badge/Frontend-JavaScript-F7DF1E?logo=javascript&logoColor=black)
![Ollama](https://img.shields.io/badge/Local_AI-Ollama-000000)
![Status](https://img.shields.io/badge/Status-Active_Development-orange)

</div>

---

## Overview

**Atlass AI** is a location intelligence platform designed to support business expansion, industrial investment screening, and geographic opportunity assessment across India.

The platform brings sector classification, candidate selection, evidence extraction, weighted scoring, and comparative reporting into a unified assessment workflow. It enables analysts to evaluate locations against explicit business priorities and trace individual score contributions back to their underlying evidence.

Atlass combines **deterministic calculation** with **AI-assisted evidence research**. The scoring engine applies defined mathematical rules; local language-model services support selected research, recovery, and reporting tasks.

The result is an explainable assessment that identifies leading locations, material trade-offs, evidence gaps, and priorities for further due diligence.

> **Development status:** Atlass is under active development. It is intended to support screening and analytical review. Rankings do not establish property availability, regulatory approval, investment returns, or site suitability without further verification.

---

## Contents

- [Business Context](#business-context)
- [Core Capabilities](#core-capabilities)
- [System Architecture](#system-architecture)
- [Assessment Workflow](#assessment-workflow)
- [Evaluation Framework](#evaluation-framework)
- [Scoring Methodology](#scoring-methodology)
- [Evidence and Validation](#evidence-and-validation)
- [AI Research Components](#ai-research-components)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Local Installation](#local-installation)
- [Configuration](#configuration)
- [Running the Application](#running-the-application)
- [Operating Without Ollama](#operating-without-ollama)
- [Data and Persistence](#data-and-persistence)
- [Reporting and Exports](#reporting-and-exports)
- [Testing](#testing)
- [Deployment Considerations](#deployment-considerations)
- [Current Limitations](#current-limitations)
- [Development Priorities](#development-priorities)
- [Contribution Guidelines](#contribution-guidelines)
- [Maintainer](#maintainer)
- [License](#license)

---

## Business Context

Location selection requires a consistent comparison of infrastructure, operating resources, workforce availability, industry concentration, regulatory conditions, and incentives.

These inputs frequently originate from different agencies, reporting periods, geographic levels, and document formats. Without a common assessment framework, the resulting recommendation can become difficult to reproduce or defend.

Atlass addresses this challenge by connecting:

1. **Business scope** — the economic activity and candidate geographies.
2. **Decision priorities** — the factors and weights that define the assessment.
3. **Supporting evidence** — the measurements, sources, and reporting periods.
4. **Calculation logic** — the rules used to transform evidence into scores.
5. **Decision outputs** — rankings, comparative analysis, and recommendations.

### Intended Users

| User | Primary Use |
|---|---|
| Corporate strategy teams | Screen locations for expansion and investment |
| Site-selection analysts | Compare states and districts using a common framework |
| Management consultants | Prepare transparent, evidence-supported assessments |
| Operations teams | Review infrastructure and resource readiness |
| Investment reviewers | Challenge priorities, assumptions, and evidence quality |
| Sector specialists | Validate the relevance of metrics and interpretation of results |

### Typical Applications

- Industrial and manufacturing location screening
- State-level expansion prioritisation
- District-level shortlist evaluation
- Infrastructure and logistics comparison
- Workforce and ecosystem assessment
- Sector-specific opportunity evaluation
- Preparation for detailed site due diligence

---

## Core Capabilities

### Sector-Aligned Assessment

- NIC-based economic activity selection.
- Cascading Section, Division, and Group selectors.
- Parameter discovery based on sector and geographic scope.
- Shared baseline factors supplemented by sector-specific additions.

### Geographic Benchmarking

- State-to-state comparison.
- District-to-district comparison.
- Independent state and district assessments within a combined workflow.
- Location profiles and infrastructure context.

### Configurable Evaluation Framework

- Hierarchical organisation of categories, parameter groups, and metrics.
- Editable metric weights.
- Weight allocation and normalisation controls.
- Identification-only fields excluded from numerical scoring.
- Custom evaluation-factor support, subject to current persistence limitations.

### Evidence Extraction and Review

- Structured extraction from configured spreadsheets and documents.
- Geographic support for facility identification and proximity measures.
- Location-specific evidence records.
- Source, period, confidence, and extraction-status tracking.
- Manual resolution of selected missing values.

### Explainable Scoring

- Defined higher-is-better, lower-is-better, and qualitative rules.
- Dynamic benchmarks derived from selected candidates.
- Metric-level weighted contributions.
- Category-level comparison.
- Visible treatment of missing and invalid evidence.

### Comparative Analytics

- Composite-score leaderboards.
- Category performance charts.
- Radar profiles.
- Head-to-head comparisons.
- Parameter contribution analysis.
- Calculation audit tables.

### AI-Assisted Research

- Recovery research for selected extraction failures.
- User-triggered recent-data discovery.
- Port and airport capacity-expansion research.
- Official industrial-location research for the leading geography.
- Local-model support for executive presentation narratives.

### Management Deliverables

- Executive PowerPoint presentations.
- Assessment PDF reports.
- Extraction spreadsheets.
- Scoring and recommendation table exports.

---

## System Architecture

```mermaid
flowchart TD
    A[Business Assessment Setup] --> B[NIC Classification]
    B --> C[Candidate Geography Selection]
    C --> D[Parameter Discovery and Weight Allocation]

    E[Configured Documents and Spreadsheets] --> F[Deterministic Extraction]
    G[Official Web Sources] --> F
    H[Geographic and Proximity Inputs] --> F

    D --> F
    F --> I[Evidence Validation]

    I --> J[Accepted Metric Records]
    I --> K[Missing or Review-Required Records]

    K --> L[Optional AI Recovery or Analyst Resolution]
    L --> I

    J --> M[Canonical Scoring Service]
    D --> M

    M --> N[Rankings and Comparative Analytics]
    N --> O[Recommendation]
    O --> P[Optional Industrial Site Research]
    N --> Q[PDF, PowerPoint and Excel Outputs]

    R[(SQLite Project and Evidence Store)] <--> A
    R <--> J
    R <--> M
```

### Architectural Responsibilities

| Layer | Responsibility |
|---|---|
| Web interface | Project navigation, assessment inputs, evidence review, visualisation, and exports |
| FastAPI application | HTTP endpoints, workflow coordination, extraction execution, and report delivery |
| Parameter registry | Sector-specific metric discovery and metadata resolution |
| Extraction services | Structured value retrieval from configured evidence sources |
| Validation layer | Metric identity, numeric validity, units, geography, confidence, and evidence checks |
| Scoring service | Weight normalisation, benchmark computation, scoring, and ranking |
| AI services | Bounded evidence research and selected narrative-generation tasks |
| Persistence layer | Projects, extracted values, evidence, source memory, and research-attempt records |
| Reporting layer | Presentation, PDF, and spreadsheet deliverables |

The current browser interface is implemented with HTML, CSS, JavaScript, and Plotly. FastAPI serves the dashboard and application endpoints.

---

## Assessment Workflow

### Project Setup and History

Create a named assessment or reopen a saved project.

The project record maintains the classification, selected locations, weight settings, and saved assessment context.

### Stage 1 — NIC Classification

Select the economic activity through the application's NIC hierarchy:

```text
Section → Division → Group
```

Users may stop at a broader classification level when appropriate. The selected activity determines the applicable parameter family.

### Stage 2 — Location Selection

Select candidate states and, where required, districts within those states.

Choose one of three comparison modes:

| Mode | Behaviour |
|---|---|
| State | Compares selected states |
| District | Compares selected districts |
| Both | Produces separate state and district comparisons |

State and district values are not combined into a single mixed-geography ranking.

### Stage 3 — Parameter Registry

Review the active evaluation factors, their definitions, units, scoring directions, and importance.

Allocate weights across scoring metrics and confirm that the displayed total equals **100%** before applying the assessment configuration.

Identification-only records provide context and do not receive scoring weight.

### Stage 4 — Extraction

Run the extraction pipeline for the selected candidates and metrics.

Review:

- Extracted values and units
- Reporting periods
- Source references
- Associated facilities
- Extraction status
- Confidence indicators
- Missing or review-required records

Optional research services can assist with selected recovery and recent-data tasks.

### Stage 5 — Calculate Score

Execute the scoring workflow and inspect the resulting arithmetic.

The calculation views expose raw values, benchmarks, normalised scores, weights, weighted contributions, and excluded evidence.

### Stage 6 — Benchmarking

Compare candidates through leaderboards, category charts, radar profiles, head-to-head matrices, and contribution tables.

Use drilldowns to understand why candidates differ.

### Stage 7 — Recommendation

Review the leading geography, its principal strengths, measured weaknesses, and evidence completeness.

Where available, activate additional research into officially listed industrial locations within the leading geography.

### Executive Report Hub

Generate assessment outputs from the saved project configuration and current evidence.

Recalculate and save changes before exporting a final deliverable.

---

## Evaluation Framework

The configured registry contains **284 explicitly defined rows across 22 parameter families**.

The manufacturing family supplies a shared baseline of **79 rows**. Other families inherit this baseline and add their own sector-specific measures. The active project list varies with NIC applicability, geographic filtering, and user configuration.

Additional recent-period rows and custom factors can extend the configured list.

### Shared Evaluation Themes

| Theme | Business Focus |
|---|---|
| Logistics and Connectivity | Port access, airport connectivity, freight activity, and road infrastructure |
| Utilities and Operating Resources | Electricity, groundwater, warehousing, and related operating conditions |
| Manufacturing Ecosystem | Economic scale, industry presence, output, and investment indicators |
| Manpower Availability | Existing workforce and technical or vocational training capacity |
| Regulatory Compliance | Configured establishment and operating-consent fees and timelines |
| Incentives Analysis | Configured baseline and supplementary incentive factors |

### Parameter Families

The registry includes:

- Agriculture
- Mining
- Manufacturing
- Energy
- Utilities
- Construction
- Trade
- Logistics
- Hospitality
- Media
- Information technology
- Finance
- Real estate
- Professional services
- Administrative and support services
- Government
- Education
- Healthcare
- Arts and recreation
- Other services
- Household activities
- Extraterritorial organisations

> Registry coverage does not imply complete evidence availability for every sector and location. Analysts should review inherited factors for relevance before approving weights.

### Metric Metadata

A metric can include:

- Unique metric code
- Name and definition
- Category and parameter group
- Sub-parameter
- Unit
- Scoring direction
- Geographic applicability
- NIC applicability
- Default and current weights
- Reference value
- Source agency and document
- Source URL
- Expected table or evidence location
- Reporting year
- Extraction method
- Reason for inclusion

---

## Scoring Methodology

Atlass applies a defined multi-criteria scoring framework.

### 1. Weight Allocation

Weights express the relative importance of active scoring metrics.

The canonical scoring service normalises the allocation across scoring factors. Identification fields are assigned zero scoring weight.

If all scoring weights are zero, the service can fall back to an equal allocation. Applied weights should therefore be reviewed explicitly.

### 2. Benchmark Selection

For eligible extracted records among the selected candidates:

- **Higher-is-better metrics:** use the maximum available value.
- **Lower-is-better metrics:** use the minimum available value.
- **Qualitative metrics:** use the rating directly during scoring.

Where no eligible candidate value is available, a configured reference may remain.

Benchmarks are relative to the selected comparison. Changing the candidate set can change the reference and the resulting scores.

### 3. Normalisation

Let:

- \(x\) = actual metric value
- \(r\) = reference benchmark
- \(s\) = normalised score

**Higher is better**

```text
s = min(10, max(0, 10 × x / r))
```

**Lower is better**

```text
s = min(10, max(0, 10 × r / x))
```

**Qualitative rating**

```text
s = min(10, max(0, x))
```

### Boundary Conditions

- Missing or invalid numerical evidence contributes zero.
- Identification-only values do not enter numeric scoring.
- Negative actual values or non-positive references return zero under the H/L rules.
- For a lower-is-better metric with a positive reference, an actual value of zero receives 10.
- A zero reference requires review because the non-positive-reference rule applies.

Although some internal interfaces retain the argument name `diminishing_returns`, the current numerical scoring function uses the capped ratio rules described above.

### 4. Weighted Contribution

```text
Metric contribution = normalised score × assigned weight fraction
```

For example:

```text
Normalised score = 8.0
Assigned weight  = 10%

Contribution = 8.0 × 0.10 = 0.80
```

### 5. Composite Score

```text
Composite score = sum of metric contributions
```

With complete valid evidence and weights totalling 100%, the maximum composite score is 10.

Missing evidence receives zero effective weight and contributes zero. The remaining weights are not redistributed to compensate for gaps in the composite total.

Consequently, a lower total can reflect weaker measured performance, incomplete evidence, or both.

### 6. Category Scores

```text
Category score =
    sum of valid weighted contributions within the category
    ÷
    sum of effective weights within the category
```

Category scores provide a comparable 0–10 view of available category evidence. They are distinct from category contributions to the overall composite.

### 7. Ranking and Interpretation

Candidates are ranked by composite score. The current implementation assigns the same rank to adjacent rounded totals that differ by less than `0.005`.

Measured weaknesses are identified from eligible metrics scoring below 5. Missing evidence is reported separately.

A leading score indicates the strongest measured result within the selected assessment—not an absolute certification of location suitability.

---

## Evidence and Validation

The application retains structured evidence records to support review and traceability.

Depending on the extraction path, records can contain:

| Attribute | Purpose |
|---|---|
| Location and geography | Identifies the assessed candidate and comparison level |
| Metric code and name | Links the value to its intended measure |
| Actual value and unit | Preserves the measurement used in scoring |
| Reporting year | Indicates the evidence period |
| Source agency and document | Identifies the evidence origin |
| Source URL and locator | Supports retrieval of the underlying passage or table |
| Confidence | Indicates extraction-quality assessment |
| Extraction status | Distinguishes accepted, missing, and review-required records |
| Manual override flag | Identifies analyst-supplied input |
| Explanation and provenance | Describes how the record was obtained |

### Validation Principles

The validation layer checks applicable combinations of:

- Metric identity
- Numeric type and finite values
- Unit compatibility
- Geographic consistency
- Reporting-period information
- Source and evidence relationships
- Confidence
- Identification-only treatment

### Confidence Handling

The active validation logic uses the following thresholds:

| Confidence | Treatment |
|---|---|
| 90% and above | Accepted when other validation requirements are satisfied |
| 70–89% | Can remain usable with a review flag |
| Below 70% | Excluded from numeric scoring |

Other validation failures can exclude a value regardless of its confidence.

Confidence is an extraction-quality signal. It is not a probability of commercial success or a substitute for source verification.

---

## AI Research Components

### Agent 1 — Evidence Recovery and Recent-Data Research

Agent 1 supports selected research tasks when deterministic extraction is incomplete or when an analyst requests more recent evidence.

Its responsibilities include:

- Source discovery
- Evidence retrieval
- Structured candidate extraction through the local model
- Independent validation of candidate values
- Recording successful and unsuccessful attempts
- Recent-period research for supported metrics
- Planned port and airport capacity-expansion research

When accepted recent periods are added to scoring, the original metric's importance is divided across the original and added periods. This preserves the total weight of that metric family.

### Agent 2 — Industrial Location Research

Agent 2 researches possible industrial locations within the leading geography.

The server recalculates the winning candidate before initiating the search. Findings must be supported by official-source listing evidence.

Results are research leads for further investigation. They do not establish:

- Land availability
- Ownership or title
- Allotment status
- Regulatory approval
- Exact plot boundaries
- Suitability for the proposed investment

### Local Model Runtime

The current local-model integration uses:

```text
Runtime: Ollama
Default model: qwen2.5:3b
Default endpoint: http://127.0.0.1:11434
```

The model and endpoint can be configured through environment variables.

---

## Technology Stack

| Component | Technology |
|---|---|
| Application language | Python |
| Backend framework | FastAPI |
| Application server | Uvicorn |
| Frontend | HTML, CSS, JavaScript |
| Interactive visualisation | Plotly.js |
| Data processing | pandas, NumPy |
| Data validation models | Pydantic |
| Local database | SQLite |
| Configuration | YAML and environment variables |
| Excel processing | openpyxl |
| PDF ingestion | pypdf, pdfplumber |
| PDF reporting | ReportLab |
| Presentation generation | python-pptx |
| Local AI inference | Ollama and Qwen |
| Geographic processing | Configured GIS inputs and optional geospatial dependencies |
| Container packaging | Docker |

The repository also contains document retrieval and vector-store infrastructure, including optional Chroma integration and an in-memory fallback. These components should not be confused with the current deterministic extraction path.

---

## Repository Structure

```text
lidss_mvp/
├── config/
│   ├── parameter_registry.yaml
│   ├── nic_sectors.yaml
│   ├── location_selection.yaml
│   ├── location_schema.yaml
│   ├── data_sources.yaml
│   ├── recent_data_sources.yaml
│   └── scoring_rules.yaml
│
├── data/
│   ├── lidss_storage.db
│   ├── cache/
│   └── chroma_db/
│
├── documents/
│   ├── source_registry.yaml
│   └── uploads/
│
├── src/
│   ├── server.py
│   ├── config.py
│   ├── models.py
│   ├── database.py
│   ├── database_locations.py
│   │
│   ├── ui/
│   │   └── static/
│   │       ├── index.html
│   │       ├── app.js
│   │       └── styles.css
│   │
│   ├── ingestion/
│   │   ├── document_loader.py
│   │   ├── source_loader.py
│   │   ├── nic_parser.py
│   │   ├── asi_extractor.py
│   │   ├── chunker.py
│   │   └── vector_store.py
│   │
│   ├── extraction/
│   │   ├── extraction_agent.py
│   │   ├── parameter_registry.py
│   │   ├── pdf_etl_fixed.py
│   │   ├── validation.py
│   │   ├── retrieval.py
│   │   ├── source_fetcher.py
│   │   ├── adapters/
│   │   └── gis/
│   │
│   ├── scoring/
│   │   ├── scoring_service.py
│   │   ├── scoring_engine.py
│   │   ├── ranking.py
│   │   ├── weighting.py
│   │   └── validator.py
│   │
│   ├── ai_intelligence/
│   │   ├── ollama_service.py
│   │   ├── ai_routes.py
│   │   ├── recovery_agent.py
│   │   ├── agent1_discovery.py
│   │   ├── recent_data_discovery.py
│   │   ├── port_year_discovery.py
│   │   ├── capacity_expansion.py
│   │   ├── capacity_worker.py
│   │   ├── infrastructure_catalog.py
│   │   └── site_recommendation_agent.py
│   │
│   └── reporting/
│       ├── ppt_generator.py
│       └── pdf_generator.py
│
├── tests/
├── templates/
├── run_dashboard.py
├── requirements.txt
├── Dockerfile
├── .dockerignore
└── .env.example
```

Local databases, source documents, caches, and model files may not be included in a source-only checkout.

---

## Local Installation

### Prerequisites

- Python 3.11 recommended
- Git, if retrieving the project through version control
- Access to the required source documents and configuration files
- Ollama only for the model-dependent features
- Docker Desktop or Docker Engine only if using containers

### 1. Open the Project Directory

```powershell
cd path\to\lidss_mvp
```

### 2. Create a Virtual Environment

```powershell
python -m venv venv
```

### 3. Activate the Environment

**Windows PowerShell**

```powershell
.\venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
source venv/bin/activate
```

### 4. Install Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The current backend also requires packages that are not consistently declared in the existing dependency manifest:

```bash
python -m pip install python-multipart requests send2trash
```

For optional geographic workflows, install the geospatial dependencies required by the selected extraction path:

```bash
python -m pip install geopandas shapely pyogrio
```

A clean-environment installation should be validated before deployment. The dependency manifest is not yet a fully pinned, reproducible production environment.

### 5. Prepare Environment Configuration

Copy `.env.example` to `.env`.

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
cp .env.example .env
```

Update only the settings required for the intended runtime.

### 6. Provide Source Data

Verify that configured documents and spreadsheets are available at their expected paths.

A successful application startup does not imply that all extraction sources are present.

---

## Configuration

Key runtime settings include:

| Variable | Purpose | Default or Example |
|---|---|---|
| `ENVIRONMENT` | Runtime environment label | `development` |
| `SQLITE_DB_PATH` | SQLite database location | `data/lidss_storage.db` |
| `CHROMA_PERSIST_DIR` | Optional vector-store persistence | `data/chroma_db` |
| `VECTOR_DB_TYPE` | Retrieval-store selection | `chroma` |
| `LIDSS_OLLAMA_MODEL` | Local language model | `qwen2.5:3b` |
| `OLLAMA_HOST` | Ollama server endpoint | `http://127.0.0.1:11434` |
| `LIDSS_OLLAMA_TIMEOUT_SECONDS` | Model request timeout | `42` |
| `LIDSS_RECOVERY_DEADLINE_SECONDS` | Recovery research deadline | Defined in `.env.example` |
| `LIDSS_DATA_CACHE` | Infrastructure research cache | `data/cache` |

Example:

```dotenv
ENVIRONMENT=development
SQLITE_DB_PATH=data/lidss_storage.db
CHROMA_PERSIST_DIR=data/chroma_db

LIDSS_OLLAMA_MODEL=qwen2.5:3b
OLLAMA_HOST=http://127.0.0.1:11434
LIDSS_OLLAMA_TIMEOUT_SECONDS=42

LIDSS_DATA_CACHE=data/cache
```

### Configuration Notes

- Several source paths are defined in YAML files.
- Some upload paths remain fixed in the current implementation; setting an upload-related environment variable alone does not relocate every write path.
- OpenAI and Azure settings remain in the configuration layer, but they do not automatically replace the current Ollama research integration.
- `LLM_PROVIDER=mock` should not be interpreted as a guarantee that missing production evidence will be populated with sample values.

---

## Running the Application

### Local Dashboard Launcher

```bash
python run_dashboard.py
```

Open:

```text
http://localhost:8000
```

The launcher starts the FastAPI application and attempts to open the dashboard in a browser.

The current launcher binds to `0.0.0.0`, making the application potentially reachable through the host's network interfaces, subject to firewall and network settings.

### Explicit Local-Only Startup

To bind only to the local machine:

```bash
python -m uvicorn src.server:app --host 127.0.0.1 --port 8000
```

### Explicit Network Startup

```bash
python -m uvicorn src.server:app --host 0.0.0.0 --port 8000
```

### API Documentation

When the server is running:

```text
http://localhost:8000/docs
```

### Optional Ollama Setup

Install Ollama and pull the configured model:

```bash
ollama pull qwen2.5:3b
```

Ensure the Ollama service is running. Where it is not already managed by the desktop installation:

```bash
ollama serve
```

---

## Operating Without Ollama

Atlass can run its core web interface and deterministic assessment components without deploying a local language model.

| Capability | Without Ollama |
|---|---|
| Project creation and retrieval | Available |
| NIC and location selection | Available |
| Parameter configuration | Available |
| Deterministic source extraction | Available where configured evidence is accessible |
| Scoring and ranking | Available |
| Comparative charts and audit tables | Available |
| Excel exports | Available |
| PDF reporting | Available through the non-model reporting path |
| AI recovery and recent-data research | Unavailable or unable to complete |
| Agent 2 site research | Unavailable |
| Current PowerPoint narrative generation | Requires the configured local model |

The interface does not yet provide a unified feature flag that hides every model-dependent action. Users should expect those actions to report unavailable services or fail when Ollama is offline.

---

## Data and Persistence

The default application database is:

```text
data/lidss_storage.db
```

It stores project configuration and assessment-related records, including extracted metrics and research history.

Supporting assets include:

```text
documents/uploads/
data/cache/
data/chroma_db/
```

### Persistence Requirements

For a hosted deployment:

1. Store the active database on durable storage.
2. Preserve user uploads and required evidence files.
3. Keep database backups separate from the active database.
4. Verify that restore procedures work.
5. Confirm that saved projects survive application restarts and redeployments.

A database copied into a container image is an initial copy, not durable runtime storage.

The current application relies on SQLite-specific schema and query behaviour. Moving to PostgreSQL or another database requires application changes and migration testing; it is not a connection-string-only change.

### Geographic Source Files

Selected GIS workflows rely on large local files, including district boundaries and road-network data.

These files should be distributed through an appropriate data-storage mechanism rather than assumed to fit within every source repository or serverless deployment bundle.

---

## Reporting and Exports

| Format | Intended Use |
|---|---|
| PowerPoint | Executive presentation and assessment narrative |
| PDF | Readable assessment report |
| Extraction Excel | Evidence review and reconciliation |
| Scoring Excel | Calculation audit and comparative analysis |
| Recommendation Excel | Review of recommendation tables |

### Report Behaviour

- Report generation uses the saved project context and recalculated assessment.
- A regenerated report may differ from an earlier export if candidates, weights, evidence, or periods have changed.
- Retain dated exports when a fixed decision record is required.
- The current dual-level report path uses district results for the principal exported assessment; combined state-and-district reporting requires further work.
- Some report content and filenames retain legacy EY/LIDSS branding.

---

## Testing

The repository includes tests for:

- Scoring and weight handling
- Ranking and measured-risk identification
- NIC classification integrity
- Parameter-family inheritance
- Extraction and validation
- Project-level evidence isolation
- Schema migration
- State and district assessment separation
- Recent-data research
- Capacity-expansion research
- Agent 2 evidence checks and winner locking

### Run Test Discovery

```bash
python -m unittest discover -s tests -p "test_*.py"
```

### Run a Focused Test Module

```bash
python -m unittest tests.test_scoring_engine
```

### Legacy Test Runner

```bash
python tests/run_tests.py
```

The legacy runner contains expectations associated with earlier scoring behaviour. Review failures against the current canonical scoring implementation before using that runner as a release gate.

Some tests or integration paths can depend on additional packages, local assets, or external services. The presence of a test module does not imply that the entire suite currently passes in a clean environment.

---

## Deployment Considerations

### Docker Packaging

The repository includes a Dockerfile based on Python 3.11.

Before relying on it for deployment:

- Reconcile missing runtime dependencies.
- Use an explicit server entrypoint appropriate to the hosting platform.
- Configure the required listening port.
- Separate application code from persistent runtime data.
- Exclude private databases, credentials, and unnecessary local assets from image builds.
- Test restart and restore behaviour.

### Persistent Storage

Mount or configure durable storage for the database and uploaded source files.

Only data written to the persistent storage location survives container replacement on platforms with ephemeral application filesystems.

### Ollama Connectivity

When the application runs inside Docker, `localhost` refers to the container.

An Ollama service running on the host or in another container requires an appropriate `OLLAMA_HOST` address and network configuration.

### Access Control

The current application does not provide a complete user-authentication and role-based authorisation layer.

Before providing internet access:

- Require authentication at the application or access-proxy layer.
- Restrict access to intended users.
- Use HTTPS.
- Review upload handling and source-resolution endpoints.
- Establish database and file backups.

### Operational Scope

For a limited-user handover, a single application instance with durable storage can reduce migration effort.

Deployments requiring concurrent users, multiple application replicas, or stronger tenancy separation should introduce a suitable shared database, durable job execution, and explicit user authorisation.

---

## Current Limitations

Atlass is an evolving application. The following limitations are relevant to use and deployment:

- **Authentication:** A complete user-login and role-based access model is not implemented.
- **Custom factors:** Custom metric definitions are held in shared application memory and are not established as durable, project-isolated definitions.
- **Evidence coverage:** Parameter availability does not guarantee source availability for every candidate.
- **Reporting periods:** Source years can differ and require analyst review.
- **Relative benchmarks:** Changing the candidate set can change scores.
- **Coverage reporting:** Completeness is based on row counts rather than weighted business importance.
- **Missing data:** Missing values contribute zero and can materially affect rankings.
- **Source resolution:** The automatic missing-metric resolver references a legacy extraction attribute that requires maintenance.
- **Dual-level reporting:** The current principal export path uses district results in a combined assessment.
- **PowerPoint dependency:** Current narrative generation requires the configured Ollama model.
- **Dependency management:** Requirements need consolidation and reproducibility checks.
- **Legacy components:** Older comments, configuration labels, report branding, and tests do not always reflect the current workflow.
- **Site research:** Official listings do not prove land availability or investment suitability.
- **Deployment:** The presence of a Dockerfile does not establish production readiness.

---

## Development Priorities

The following are recommended next-stage engineering priorities rather than claims of delivered functionality:

- [ ] User authentication and role-based authorisation
- [ ] Durable, project-scoped custom parameter definitions
- [ ] Consolidated and pinned dependency management
- [ ] Reliable automated missing-metric resolution
- [ ] Unified availability controls for AI-dependent features
- [ ] Combined state and district executive reporting
- [ ] Consistent Atlass branding across exported deliverables
- [ ] Persistent cloud-storage integration
- [ ] Background job execution and resumable extraction
- [ ] Evidence versioning and assessment snapshots
- [ ] Structured sensitivity and scenario comparison
- [ ] Automated backup and restore validation
- [ ] Clean-environment CI checks
- [ ] Deployment and operational handover documentation

---

## Contribution Guidelines

Changes should preserve the transparency and reproducibility of the assessment.

Before proposing a change:

1. Identify the user-visible behaviour being changed.
2. Review the affected metadata, extraction, scoring, and reporting paths.
3. Preserve source provenance and geographic consistency.
4. Avoid substituting guessed values for unavailable evidence.
5. Add or update focused tests where behaviour changes.
6. Document migration or configuration requirements.
7. Verify that dashboard outputs and exported reports remain consistent.

For scoring changes, include a worked calculation showing the expected result.

For extraction changes, provide a reproducible source example and explain the matching and validation criteria.

Do not commit credentials, private project databases, confidential uploads, or unnecessary generated artifacts.

---

## Maintainer

**Arunima Banerjee**

GitHub: [@ArunimaBanerjee88](https://github.com/ArunimaBanerjee88)

---

## License

No license file was identified in the reviewed project.

Applicable usage, distribution, and contribution rights should be confirmed with the project owner before reuse.
````
