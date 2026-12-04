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
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11 or later" /></a>
  <a href="https://opencv.org/"><img src="https://img.shields.io/badge/Computer%20Vision-OpenCV-5C3EE8?logo=opencv&logoColor=white" alt="OpenCV" /></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI" /></a>
  <a href="https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System"><img src="https://img.shields.io/badge/Repository-GitHub-181717?logo=github&logoColor=white" alt="GitHub repository" /></a>
</p>

<p align="center">
  <strong>Detect. Locate. Identify duplicates.</strong><br />
  An AI-assisted workflow for more structured and efficient road-damage reporting.
</p>

---

## Overview

**RoadRescue** is an AI-powered road inspection and damage-reporting project focused on improving how road defects are detected, documented, and organized.

Road damage—including potholes and surface cracks—can affect road safety, transportation efficiency, and infrastructure durability. Conventional reporting workflows may rely on manual inspection and fragmented submissions, making it difficult to maintain a consistent view of reported issues.

RoadRescue aims to connect computer-vision-based damage detection with geographical reporting and duplicate identification. The initial development scope is intentionally limited to three capabilities that form the project's minimum viable product (MVP).

> **Project status:** RoadRescue is under active development. The features and architecture described below define the intended MVP; they should not be interpreted as completed functionality until implementation and testing are documented.

## Problem

Road inspection and reporting workflows can encounter several operational challenges:

- **Manual identification:** Reviewing road images and documenting visible defects can require substantial human effort.
- **Fragmented records:** Reports submitted through different channels may be difficult to consolidate.
- **Insufficient location context:** A damage report is less useful when its geographical location is missing or imprecise.
- **Duplicate submissions:** Multiple reports may describe the same physical defect, creating redundant records and review effort.

RoadRescue addresses these challenges by structuring the reporting process around image analysis, location data, and duplicate checks.

## Initial MVP Scope

The first release is focused on the following three features.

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

### 1. AI-Based Road Damage Detection

The detection component will process uploaded road images using a computer vision model.

Planned capabilities:
- Detect visible road damage in supported image inputs.
- Classify detected defects into supported categories.
- Return model confidence information alongside detection results.

### 2. Location-Based Damage Mapping

Each report will be associated with geographical information supplied with the submission.

Planned capabilities:
- Store latitude and longitude with the report.
- Display reports on an interactive map.
- Support geographical exploration of reported defects.

**Location data note:** Image-based damage detection does not, by itself, establish the image's GPS location. Coordinates must be supplied through device metadata or the reporting workflow. Dataset images without location metadata will require separately provided or clearly labelled demonstration coordinates.

### 3. Duplicate Report Identification

The reporting component will compare incoming submissions with existing records to identify possible duplicates.

Planned capabilities:
- Compare geographical proximity.
- Compare predicted damage categories and available report attributes.
- Flag likely matches for review rather than silently discarding submissions.

## System Architecture

The following diagram illustrates the proposed MVP architecture. It is a design reference and will be updated as implementation decisions are finalized.

<p align="center">
  <img src="docs/assets/roadrescue-architecture.svg" alt="RoadRescue initial MVP architecture diagram" width="100%" />
</p>

### Report Processing Workflow

```mermaid
flowchart TD
    A["Road image and location submitted"] --> B["API validation"]
    B --> C["Computer vision inference"]
    C --> D{"Damage detected?"}
    D -->|No| E["Return detection result"]
    D -->|Yes| F["Create structured report"]
    F --> G["Store report and coordinates"]
    G --> H["Compare with existing reports"]
    H --> I{"Potential duplicate?"}
    I -->|Yes| J["Flag for review"]
    I -->|No| K["Register as a new report"]
    J --> L["Update map and dashboard"]
    K --> L
```

## Technology Direction

The following stack is under consideration for the MVP. Final selections will depend on model compatibility, implementation effort, and integration testing.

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

## Repository Structure

The repository is expected to adopt a modular structure as implementation progresses.

```text
.
├── app/
│   ├── api/                 # API routes and request handling
│   ├── detection/           # Image processing and damage detection
│   ├── reports/             # Report management and duplicate checks
│   ├── mapping/             # Geographical visualization
│   └── main.py
├── dashboard/               # User-facing report dashboard
├── data/                    # Dataset documentation and metadata
├── models/                  # Model configuration and documentation
├── tests/                   # Automated tests
├── docs/
│   └── assets/              # Repository visuals and diagrams
├── .gitignore
├── README.md
└── requirements.txt         # To be added when dependencies are selected
```

*This is the planned structure. Files and directories will be added as their corresponding components are implemented.*

## Getting Started

The application setup instructions will be published once the initial implementation and dependency list are available.

### Prerequisites

- Git
- Python 3.11 or later
- pip

### Clone the repository

```bash
git clone https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System.git
cd AI-Powered-Road-Inspection-Damage-Reporting-System
```

### Create a virtual environment

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

*Dependency installation and application run commands will be added after the project configuration and entry point are in place.*

## Development Roadmap

| Milestone | Scope | Status |
|---|---|---|
| Project definition | Problem statement and MVP scope | In progress |
| Damage detection | Image inference and damage classification | Planned |
| Location mapping | Coordinate storage and interactive map | Planned |
| Duplicate identification | Similarity checks across existing reports | Planned |
| Integration and validation | Connect modules and test end-to-end workflow | Planned |
| Agentic capabilities | Tool orchestration and explainable investigation | Future direction |

### Potential Future Extensions

The following capabilities are outside the initial three-feature MVP and may be considered after its completion:

- Damage severity assessment.
- Risk-aware maintenance prioritization.
- Budget-aware repair planning.
- Maintenance crew allocation.
- Work-order generation and repair progress tracking.

## Sustainability Relevance

RoadRescue is aligned with sustainable infrastructure objectives by aiming to:

- Improve visibility into reported road defects.
- Reduce redundant review through duplicate identification.
- Organize location-specific information for infrastructure teams.
- Support more informed maintenance workflows as the project evolves.

These are intended benefits; their measurable impact will need to be evaluated through testing and real-world validation.

## Team

RoadRescue is being developed by a student engineering team. Team members and their technical responsibilities will be listed here as the team structure is finalized.

## Contributing

Contributions are welcome. To propose a change:

1. Fork the repository.
2. Create a focused feature branch.
3. Implement the change with appropriate documentation.
4. Add or update tests where applicable.
5. Open a pull request describing the change and its validation.

Please keep contributions aligned with the current MVP scope and document any proposed architectural changes.

## Project Information

- **Repository:** [hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System)
- **Project domain:** Computer Vision and Intelligent Infrastructure
- **Hackathon track:** Agentic AI & Autonomous Intelligent Systems
- **Theme:** Artificial Intelligence for Sustainable Innovation

---

<p align="center">
  <strong>RoadRescue</strong><br />
  <sub>Building a clearer picture of road conditions through intelligent reporting.</sub>
</p>
