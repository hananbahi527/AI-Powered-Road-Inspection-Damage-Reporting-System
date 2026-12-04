<!-- Project banner -->
<p align="center">
  <img src="docs/assets/roadrescue-banner.svg" alt="RoadRescue — AI-Powered Road Inspection and Damage Reporting System" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System">
    <img src="https://img.shields.io/badge/Project-RoadRescue-102A3A?style=for-the-badge" alt="RoadRescue" />
  </a>
  <img src="https://img.shields.io/badge/Status-Under%20Development-D97706?style=for-the-badge" alt="Under Development" />
  <img src="https://img.shields.io/badge/Focus-Sustainable%20Infrastructure-16866A?style=for-the-badge" alt="Sustainable Infrastructure" />
  <img src="https://img.shields.io/badge/Track-Agentic%20AI-356AC3?style=for-the-badge" alt="Agentic AI" />
</p>

<p align="center">
  <sub>Planned stack (not final):</sub><br />
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11 or later" /></a>
  <a href="https://opencv.org/"><img src="https://img.shields.io/badge/Computer%20Vision-OpenCV-5C3EE8?logo=opencv&logoColor=white" alt="OpenCV" /></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI" /></a>
  <a href="https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System"><img src="https://img.shields.io/badge/Repository-GitHub-181717?logo=github&logoColor=white" alt="GitHub repository" /></a>
</p>

<p align="center">
  <strong>Detect. Locate. Identify duplicates.</strong><br />
  An AI-assisted workflow that turns a road photo and a location into a structured, de-duplicated damage report.
</p>

> [!IMPORTANT]
> **RoadRescue is under active development.** Everything below describes the *intended* MVP. Nothing should be read as working functionality until its implementation and test results are documented in this repository. The [Status at a glance](#status-at-a-glance) table is the single source of truth for what exists today.

---

## Contents

- [Status at a glance](#status-at-a-glance)
- [Overview](#overview)
- [The problem](#the-problem)
- [MVP scope](#mvp-scope)
- [Where the agentic AI fits](#where-the-agentic-ai-fits)
- [System architecture](#system-architecture)
- [Proposed report data model](#proposed-report-data-model)
- [Data and model](#data-and-model)
- [Evaluation plan](#evaluation-plan)
- [Technology direction](#technology-direction)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Roadmap](#roadmap)
- [Privacy and responsible use](#privacy-and-responsible-use)
- [Sustainability relevance](#sustainability-relevance)
- [Team](#team)
- [Contributing](#contributing)
- [License](#license)
- [Project information](#project-information)

---

## Status at a glance

| Component | State | Notes |
|---|---|---|
| Problem statement and MVP scope | 🟡 In progress | This README |
| Damage detection | ⚪ Planned | Model and dataset not yet selected |
| Location mapping | ⚪ Planned | |
| Duplicate identification | ⚪ Planned | |
| API and dashboard | ⚪ Planned | |
| Tests | ⚪ Planned | |

<sub>🟢 Working and tested · 🟡 In progress · ⚪ Planned. Update this table as each piece lands.</sub>

## Overview

**RoadRescue** is an AI-powered road inspection and damage-reporting system. It aims to improve how road defects such as potholes and cracks are **detected**, **located**, and **organized** for the teams who maintain roads.

A user submits a road image together with its location. RoadRescue will:

1. run a computer-vision model to detect and classify visible damage,
2. place the resulting report on an interactive map, and
3. check whether the same defect has already been reported, flagging likely duplicates for human review.

The first release is deliberately limited to these three capabilities, which together form the project's minimum viable product (MVP).

## The problem

Road inspection and reporting workflows commonly face four issues:

| Issue | Why it matters |
|---|---|
| **Manual identification** | Reviewing photos and documenting defects takes significant human effort. |
| **Fragmented records** | Reports arriving through different channels are hard to consolidate. |
| **Missing location context** | A report without a precise location is hard to act on. |
| **Duplicate submissions** | Many people may report the same pothole, creating redundant records and review work. |

RoadRescue addresses these by structuring every report around three things: image analysis, location data, and a duplicate check.

## MVP scope

<table>
  <tr>
    <td width="33%" align="center">
      <h3>01 · Damage Detection</h3>
      <img src="https://img.shields.io/badge/Computer-Vision-5C3EE8?style=flat-square" alt="Computer Vision" />
      <p>Analyze submitted road images and classify supported damage types, such as potholes and cracks.</p>
    </td>
    <td width="33%" align="center">
      <h3>02 · Location Mapping</h3>
      <img src="https://img.shields.io/badge/Geospatial-Reporting-16866A?style=flat-square" alt="Geospatial Reporting" />
      <p>Associate reports with supplied GPS coordinates and display them on an interactive map.</p>
    </td>
    <td width="33%" align="center">
      <h3>03 · Duplicate Identification</h3>
      <img src="https://img.shields.io/badge/Record-Matching-D97706?style=flat-square" alt="Record Matching" />
      <p>Compare report location and damage information to flag potentially duplicated submissions.</p>
    </td>
  </tr>
</table>

### 1. AI-based road damage detection

The detection component will process uploaded road images with a computer-vision model.

**Planned capabilities**
- Detect visible road damage in supported image inputs.
- Classify each detection into a supported category (initially potholes and cracks).
- Return a bounding box and confidence score for every detection.

**Done when** a submitted image returns a list of detections (category, box, confidence) through the API, and detection accuracy on a held-out test set is reported in this README.

### 2. Location-based damage mapping

Each report will carry the geographical location supplied with the submission.

**Planned capabilities**
- Store latitude and longitude with every report.
- Read coordinates from the image's EXIF GPS metadata when present, or accept them from the reporting form.
- Display reports on an interactive map, coloured by damage category.

> [!NOTE]
> Detecting damage in an image does **not** tell us where the image was taken. Coordinates must come from device metadata or the reporting workflow. Public dataset images usually have no location, so any coordinates attached to them for demos will be clearly labelled as **demonstration data**.

**Done when** a stored report appears at its correct position on the map, and reports without valid coordinates are rejected with a clear error.

### 3. Duplicate report identification

The reporting component will compare each incoming report with existing ones.

**Planned capabilities**
- Find existing reports within a set distance of the new one.
- Compare damage category and other available attributes.
- **Flag** likely matches for review. Submissions are never silently discarded.

**Proposed first approach** *(subject to change)*: treat two reports as a potential duplicate when they are within a distance threshold of each other (for example, 10–20 m, computed with the haversine formula) **and** share the same damage category. The threshold will be tuned against test data, and image similarity may be added later.

**Done when** a second report of the same defect is flagged as a potential duplicate, and duplicate precision and recall on a labelled test set are reported here.

## Where the agentic AI fits

RoadRescue is entered in the **Agentic AI** track. The three MVP features are the tools an agent needs; the agentic layer is what will connect them.

The intended direction *(planned, not yet designed in detail)* is an agent that, for each new report, decides which tools to call and in what order:

```mermaid
flowchart LR
    R["New report"] --> AG(("RoadRescue agent"))
    AG -->|"calls"| T1["Damage detection tool"]
    AG -->|"calls"| T2["Location and map tool"]
    AG -->|"calls"| T3["Duplicate check tool"]
    AG --> X["Explanation of each decision"]
    X --> H["Human reviewer"]
```

Key principles for this layer:

- **Explainable:** every decision the agent makes (for example, "flagged as a duplicate of report #42, 8 m away, same category") is recorded with its reasons.
- **Human in the loop:** the agent recommends; a person confirms merges, rejections and any maintenance action.
- **MVP first:** the agent is built only after the three tools work on their own.

## System architecture

The diagram below shows the proposed MVP architecture. It is a design reference and will be updated as implementation decisions are made.

<p align="center">
  <img src="docs/assets/roadrescue-architecture.svg" alt="RoadRescue initial MVP architecture diagram" width="100%" />
</p>

### Report processing workflow

```mermaid
flowchart TD
    A["Road image and location submitted"] --> B["API validation"]
    B --> C["Computer vision inference"]
    C --> D{"Damage detected?"}
    D -->|No| E["Return 'no damage detected' result"]
    D -->|Yes| F["Create structured report"]
    F --> G["Store report and coordinates"]
    G --> H["Compare with nearby existing reports"]
    H --> I{"Potential duplicate?"}
    I -->|Yes| J["Flag for human review"]
    I -->|No| K["Register as a new report"]
    J --> L["Update map and dashboard"]
    K --> L
```

## Proposed report data model

*A starting point for discussion; field names and types may change.*

| Field | Type | Description |
|---|---|---|
| `id` | integer | Unique report identifier |
| `created_at` | timestamp | When the report was submitted |
| `image_path` | text | Location of the stored image |
| `latitude`, `longitude` | float | Where the damage is (WGS 84) |
| `location_source` | text | `exif`, `user`, or `demo` |
| `damage_type` | text | Predicted category, such as `pothole` or `crack` |
| `confidence` | float | Model confidence, 0 to 1 |
| `bounding_boxes` | JSON | Detected regions in the image |
| `status` | text | `new`, `possible_duplicate`, `confirmed_duplicate`, or `resolved` |
| `duplicate_of` | integer, nullable | The report this one may duplicate |

## Data and model

- **Model:** a pretrained object detector (YOLO is the leading candidate) fine-tuned on road damage images.
- **Dataset:** not yet selected. Public road-damage datasets such as RDD2022 are being considered; the chosen dataset, its licence, its class labels and how it was split will be documented here before training.
- **Model files:** trained weights will not be committed to Git. The `models/` folder will hold configuration and a description of how to obtain or reproduce them.

## Evaluation plan

Results will be added here as they become available, with the test data they were measured on.

| Component | Metric | Result |
|---|---|---|
| Damage detection | mAP@0.5, per-class precision and recall | Not yet measured |
| Duplicate identification | Precision and recall on labelled duplicate pairs | Not yet measured |
| End-to-end | Time from submission to report on map | Not yet measured |

## Technology direction

The stack below is under consideration. Final choices depend on model compatibility, implementation effort, and integration testing.

| Area | Candidate technology | Intended role |
|---|---|---|
| Core development | Python 3.11+ | Application logic and data processing |
| Image processing | OpenCV | Image preprocessing |
| Damage detection | YOLO or another suitable pretrained detector | Object detection and classification |
| API | FastAPI | Report submission and backend endpoints |
| Initial storage | SQLite | Structured report persistence |
| Dashboard | Streamlit | Report review and visualization |
| Mapping | Folium | Interactive geographical map |
| Collaboration | Git and GitHub | Version control and team workflow |

## Repository structure

*Planned structure. Folders are added as their components are implemented.*

```text
.
├── app/
│   ├── api/                 # API routes and request handling
│   ├── detection/           # Image processing and damage detection
│   ├── reports/             # Report storage and duplicate checks
│   ├── mapping/             # Geographical visualization
│   └── main.py              # Application entry point
├── dashboard/               # Report review dashboard
├── data/                    # Dataset documentation and metadata (no raw data in Git)
├── models/                  # Model configuration and documentation (no weights in Git)
├── tests/                   # Automated tests
├── docs/
│   └── assets/              # Repository visuals and diagrams
├── .gitignore
├── README.md
└── requirements.txt         # Added once dependencies are selected
```

## Getting started

> [!NOTE]
> There is no runnable application yet. The steps below prepare a development environment; install and run commands will be added once `requirements.txt` and the entry point exist.

**Prerequisites:** Git, Python 3.11 or later, and pip.

**1. Clone the repository**

```bash
git clone https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System.git
cd AI-Powered-Road-Inspection-Damage-Reporting-System
```

**2. Create and activate a virtual environment**

<details open>
<summary>Linux / macOS</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
```

</details>

<details>
<summary>Windows (PowerShell)</summary>

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

</details>

**3. Install dependencies and run** *(coming soon)*

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| Project definition | Problem statement and MVP scope | 🟡 In progress |
| Damage detection | Image inference and damage classification | ⚪ Planned |
| Location mapping | Coordinate storage and interactive map | ⚪ Planned |
| Duplicate identification | Proximity and category checks across reports | ⚪ Planned |
| Integration and validation | Connect modules and test the end-to-end workflow | ⚪ Planned |
| Agentic layer | Agent that orchestrates the three tools and explains its decisions | ⚪ Future |

### Possible future extensions

Outside the three-feature MVP, to be considered after it is complete:

- Damage severity assessment.
- Risk-aware maintenance prioritization.
- Budget-aware repair planning.
- Maintenance crew allocation.
- Work-order generation and repair progress tracking.

## Privacy and responsible use

Road photos and GPS coordinates can contain personal information.

- Images may show faces, licence plates or private property. Blurring these before storage is planned for any deployment beyond demos.
- Location data will be used only to place damage reports, not to track the people who submit them.
- Model predictions can be wrong. RoadRescue supports human decisions about road maintenance; it does not replace them.

## Sustainability relevance

RoadRescue supports sustainable infrastructure goals by aiming to:

- Improve visibility into reported road defects so they can be repaired earlier, before they worsen.
- Reduce redundant review effort through duplicate identification.
- Give infrastructure teams organized, location-specific information.
- Support better-informed maintenance decisions as the project grows.

These are intended benefits. Their measurable impact still needs to be evaluated through testing and real-world validation.

## Team

RoadRescue is being built by a student engineering team.

| Team Member | Role | GitHub Profile |
|---|---|---|
| [Hanan Bahi](https://github.com/hananbahi527) | Team Lead | [@hananbahi527](https://github.com/hananbahi527) |
| [Mohamed Ghrabawy](https://github.com/M-Ghrabawy) | Team Member | [@M-Ghrabawy](https://github.com/M-Ghrabawy) |
| [Abdullah MoMasoud](https://github.com/AbdullahMoMasoud) | Team Member | [@AbdullahMoMasoud](https://github.com/AbdullahMoMasoud) |

## Contributing

Contributions are welcome. Please keep them within the current MVP scope.

1. **Team members:** create a branch from `main` (for example, `feature/duplicate-check`). **External contributors:** fork the repository first.
2. Make a focused change, with documentation for anything new.
3. Add or update tests where applicable.
4. Open a pull request that describes the change and how you validated it.

Please open an issue to discuss any architectural change before implementing it.

## License

A license has not been chosen yet. Until one is added, all rights are reserved by the authors.

## Project information

- **Repository:** [hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System)
- **Domain:** Computer Vision and Intelligent Infrastructure
- **Hackathon track:** Agentic AI & Autonomous Intelligent Systems
- **Theme:** Artificial Intelligence for Sustainable Innovation

---

<p align="center">
  <strong>RoadRescue</strong><br />
  <sub>Building a clearer picture of road conditions through intelligent reporting.</sub>
</p>
