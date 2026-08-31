# LIDSS: Location Intelligence Decision Support System (MVP)

**LIDSS** is an automated decision-support platform engineered to evaluate and rank business expansion locations for corporate strategists, management consultants, and industrial investors. It replaces brittle, manual Excel models with an explainable, data-driven, and RAG-grounded multi-criteria decision framework.

---

## 1. Architecture in Simple Terms

LIDSS operates across **four core layers**:

```mermaid
graph TD
    A[Input Data & Policies<br/>PDF, CSV, Excel, TXT] --> B[Ingestion & RAG Engine<br/>Document Loader + Text Chunker + Vector Store]
    B --> C[Zero-Hallucination Extraction Agent<br/>Context Retrieval + JSON Extraction + Confidence Scoring]
    C --> D[Data Governance & Validator<br/>Confidence Threshold &lt; 80% &rarr; Human Review + Overrides]
    D --> E[Deterministic Scoring Engine<br/>Higher-is-Better / Lower-is-Better / Qualitative]
    E --> F[Ranking & Recommendation Engine<br/>Category Rollups + Key Drivers + Trade-offs]
    F --> G[Interactive Streamlit UI & Downloadable Reports<br/>Leaderboard, Charts, Markdown, HTML, CSV]
```

### The 4 Main Engine Layers:
1. **Metadata & Sector Layer**: Configures industry sectors based on the **National Industrial Classification (NIC)** catalog and organizes criteria in a hierarchical model:
   $$\text{Sector} \rightarrow \text{Category} \rightarrow \text{Parameter Group} \rightarrow \text{Sub-Parameter} \rightarrow \text{Metric}$$
2. **Document Ingestion & RAG Layer**: Loads state industrial policies, tariff schedules, and infrastructure reports, splits them into contextual chunks, and indexes them in ChromaDB or an in-memory fallback store.
3. **Deterministic Scoring Engine**: Converts disparate raw units ($MW$, $km$, $INR$, $\%$, $Days$) into normalized $[0.0, 10.0]$ benchmark scores using mathematical formulas:
   - **Higher is Better ($H$):** $\text{Normalized Score} = \min\left(10, 10 \times \frac{\text{Actual Value}}{\text{Reference Value}}\right)$
   - **Lower is Better ($L$):** $\text{Normalized Score} = \min\left(10, 10 \times \frac{\text{Reference Value}}{\text{Actual Value}}\right)$
   - **Qualitative ($QUAL$):** Direct score bounded to $[0, 10]$
   - **Weighted Score:** $\text{Weighted Score} = \text{Normalized Score} \times \text{Metric Weight}$
4. **Ranking & Recommendation Synthesizer**: Aggregates metric contributions to sub-parameters, parameter groups, and categories. Automatically isolates top strengths, key bottlenecks/risks, and outputs an evidence-backed narrative.

---

## 2. Complete Project File Structure  
// Needs editing in project strructure

```text
lidss_mvp/
├── app.py                      # Main Streamlit UI entrypoint & navigation router
├── requirements.txt            # Python package dependencies
├── .env.example                # Template for API keys and configuration
├── README.md                   # Complete architectural & operational guide
├── data/
│   ├── sample_sectors.csv      # NIC classification catalog (Divisions 20, 23, 231, 2310, etc.)
│   ├── sample_locations.csv    # Candidate location profiles (Gujarat, Maharashtra, etc.)
│   ├── sample_parameters.csv   # 20+ hierarchical evaluation metrics across 6 categories
│   └── sample_metric_values.csv# Pre-seeded structured ground-truth benchmarks
├── documents/
│   ├── sample_pdfs/
│   │   └── gujarat_industrial_profile.txt  # Bundled report for RAG testing
│   └── uploads/                # User uploaded PDFs, Excel, CSVs
├── src/
│   ├── __init__.py
│   ├── config.py               # Settings, environment paths, LLM provider routing
│   ├── database.py             # SQLite metadata tables, seeders, and audit log
│   ├── models.py               # Pydantic schemas for metrics, locations, and scores
│   ├── ingestion/
│   │   ├── __init__.py
│   │   ├── document_loader.py  # PDF, CSV, Excel, TXT reader
│   │   ├── chunker.py          # Semantic passage chunking with overlap
│   │   └── vector_store.py     # ChromaDB & In-memory TF-IDF vector manager
│   ├── extraction/
│   │   ├── __init__.py
│   │   ├── retrieval.py        # Semantic query builder for metric matching
│   │   ├── extraction_agent.py # Zero-hallucination extraction agent & mock fallback
│   │   └── validation.py       # Confidence checking (<80% => needs review)
│   ├── scoring/
│   │   ├── __init__.py
│   │   ├── scoring_engine.py   # Deterministic normalization and rollup logic
│   │   ├── weighting.py        # Weight validation (100%) and normalization
│   │   └── ranking.py          # Candidate ranking, top drivers, and recommendation text
│   ├── reporting/
│   │   ├── __init__.py
│   │   └── report_generator.py # Markdown, HTML, and CSV export builders
│   └── ui/
│       ├── __init__.py
│       ├── components.py       # KPI cards, status pills, Plotly charts
│       └── pages.py            # Complete 10-step wizard & dashboard pages
└── tests/
    ├── __init__.py
    ├── run_tests.py            # Built-in test runner using standard unittest
    ├── test_scoring_engine.py  # Unit tests for normalization formulas
    ├── test_weighting.py       # Unit tests for weight sums and normalizers
    └── test_ranking.py         # Unit tests for ranking logic and driver detection
```

---

## 3. Step-by-Step Setup Instructions

### Prerequisites:
- Python 3.10 or higher installed on your machine.
- Optional: An OpenAI API key if you wish to run live LLM extraction. (The app runs 100% locally out-of-the-box in Sample/Mock Mode if no key is provided).

### Step 1: Open Terminal & Navigate to Project
```bash
cd "c:\Users\Arunima Banerjee\Downloads\Location_assessment\lidss_mvp"
```

### Step 2: Create and Activate Virtual Environment (Recommended)
```bash
# Windows PowerShell / Command Prompt
python -m venv venv
venv\Scripts\activate
```

### Step 3: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 4: Configure Environment (Optional)
If you want to use OpenAI or Azure OpenAI for live AI extractions:
1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Open `.env` and set:
   ```ini
   LLM_PROVIDER=openai
   OPENAI_API_KEY=sk-your-actual-api-key-here
   ```
*(If left untouched, the system automatically uses deterministic mock/benchmark data seamlessly without needing any API key!)*

---

## 4. How to Run the App

Start the Streamlit web dashboard:
```bash
streamlit run app.py
```
Your default browser will automatically open: `http://localhost:8501`.

---

## 5. Running the Unit Tests

Execute the built-in test suite to verify scoring formulas, weight validation, and ranking logic:
```bash
python tests/run_tests.py
```

---

## 6. Main 10-Step User Workflow

1. **🏠 Home & Project Setup**: Name your assessment project and verify data connection.
2. **🏭 Sector Selection**: Pick an industry from the National Industrial Classification (e.g. *Class 2310 - Manufacture of glass and glass products*).
3. **📍 Location Selection**: Select candidate states (e.g. *Gujarat, Maharashtra, Karnataka, Tamil Nadu*).
4. **⚖️ Parameters & Weights**: View criteria hierarchy, adjust sliders, and click *Auto-Normalize* to ensure total weight equals 100%.
5. **📄 Document Upload & RAG**: Upload state policy PDFs/CSVs or index the pre-bundled Gujarat profile report.
6. **🤖 AI Metric Extraction**: Run RAG extraction with confidence scores, trace documents, and record manual overrides.
7. **🧮 Score Calculation**: Inspect intermediate normalization tables with complete step-by-step formula visibility.
8. **📊 Ranking Dashboard**: View candidate leaderboard (#1 ranked badge), category grouped bar charts, radar profiles, top drivers, and trade-offs.
9. **📋 Recommendation Report**: Review audit-ready synthesized narrative and download **Markdown**, **HTML**, or **CSV** scorecards.
10. **⚙️ Admin & Metadata**: Add custom metrics, edit reference benchmark values, or reload defaults.

---

## 7. Data Governance & Security Rules

- **Zero-Hallucination Policy**: If a metric is not found in documents, the extraction agent records `missing` rather than fabricating values.
- **Human-in-the-Loop Review**: Any metric extracted with confidence $< 80\%$ is highlighted with a `⚠️ Needs Review` badge.
- **Audit Trail**: Every metric value preserves:
  - Source document filename
  - Page number or chunk ID
  - Extraction timestamp
  - Manual override flag and consultant justification
- **Data Privacy Warning**: Real confidential enterprise client data should **never** be uploaded to third-party LLMs without strict compliance approvals and enterprise NDAs.

---

## 8. Known Limitations of the MVP

- Uses single-node local SQLite for metadata storage (not distributed PostgreSQL).
- Vector store defaults to local persistent ChromaDB / in-memory TF-IDF index.
- PDF parsing extracts text; complex scanned non-searchable PDFs require OCR (e.g. Tesseract/Azure Form Recognizer).
- Single-user session state model (not multi-tenant).

---

## 9. Future Roadmap for Enterprise Version

- 🔐 **Authentication & Enterprise IAM**: Integration with Microsoft Entra ID (Azure AD), SAML 2.0, and Role-Based Access Control (RBAC - Consultant vs Admin).
- ☁️ **Azure Cloud Native Deployment**: Containerized deployment on Azure Container Apps or AKS with Azure App Service.
- 📈 **Power BI & Executive BI Integration**: Direct OData / REST API connector to push LIDSS scorecards into enterprise Power BI dashboards.
- 📑 **Advanced Document OCR & Table Extraction**: Azure AI Document Intelligence for extracting dense nested tables from scanned government gazettes.
- 👥 **Multi-Tenant Collaboration**: Project sharing, peer review workflows, and version-controlled location scenarios.
