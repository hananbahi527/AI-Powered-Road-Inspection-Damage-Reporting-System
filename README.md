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
  <sub>Beginner-friendly MVP stack:</sub><br />
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11 or later" /></a>
  <a href="https://docs.ultralytics.com/"><img src="https://img.shields.io/badge/AI-YOLO-8A2BE2?logoColor=white" alt="YOLO" /></a>
  <a href="https://opencv.org/"><img src="https://img.shields.io/badge/Computer%20Vision-OpenCV-5C3EE8?logo=opencv&logoColor=white" alt="OpenCV" /></a>
  <a href="https://streamlit.io/"><img src="https://img.shields.io/badge/Interface-Streamlit-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit" /></a>
  <a href="https://www.sqlite.org/"><img src="https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite" /></a>
  <a href="https://python-visualization.github.io/folium/"><img src="https://img.shields.io/badge/Maps-Folium-16866A" alt="Folium" /></a>
</p>

<p align="center">
  <strong>Detect. Locate. Identify duplicates.</strong><br />
  An AI-assisted workflow that turns a road photo and a location into a structured road-damage report.
</p>

> [!IMPORTANT]
> **RoadRescue is under active development.** This README describes the planned MVP, not functionality that is already complete. Check the [GitHub issues](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues) for implementation tasks and update the status table as work is completed and tested.

---

## Contents

- [Overview](#overview)
- [The problem](#the-problem)
- [MVP scope](#mvp-scope)
- [How the MVP will work](#how-the-mvp-will-work)
- [Technology stack](#technology-stack)
- [Learning and implementation approach](#learning-and-implementation-approach)
- [Proposed report data](#proposed-report-data)
- [Data and model](#data-and-model)
- [Testing and evaluation](#testing-and-evaluation)
- [GitHub tasks](#github-tasks)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Roadmap and future extensions](#roadmap-and-future-extensions)
- [Privacy and responsible use](#privacy-and-responsible-use)
- [Sustainability relevance](#sustainability-relevance)
- [Project Team](#project-team)
- [License](#license)
- [Project information](#project-information)

## Overview

**RoadRescue** is an AI-powered road inspection and damage-reporting system. It aims to make it easier to identify visible road defects, record where they are, and organize reports for review.

A user will be able to submit a road image, enter its location, and receive a structured report. The MVP will:

1. use a pretrained computer-vision model to detect supported road damage,
2. save the detection and location as a report,
3. display geolocated reports on an interactive map, and
4. flag reports that may describe the same damage so a person can review them.

The project is being developed as a learning-focused student hackathon project. The team will learn the required tools while implementing the system, starting with a small working version and adding complexity only when needed.

## The problem

Road inspection and reporting workflows can face several challenges:

| Challenge | Why it matters |
|---|---|
| Manual identification | Reviewing photos and documenting defects takes time. |
| Fragmented records | Reports from different people can be difficult to organize. |
| Missing location context | A damage report is difficult to act on without a useful location. |
| Duplicate submissions | Multiple people may report the same defect, creating redundant records and review work. |

RoadRescue aims to organize reports around image-based detection, location information, and duplicate warnings.

## MVP scope

The first version focuses on three core capabilities.

### 1. Road damage detection

The application will accept a road image and run a **pretrained object-detection model** (YOLO is the initial candidate).

Planned first-version behavior:
- Load an image and run the pretrained model.
- Display supported damage labels and prediction results.
- Show bounding boxes and confidence scores when provided by the model.
- Handle invalid image files with a clear message.

**Beginner-friendly scope:** use an existing pretrained model. The team will not train a model from scratch or fine-tune one as a requirement for the first MVP. The selected model's supported classes and limitations will be documented.

### 2. Geotagged damage reports

Each report will connect the submitted image and detection result to a location.

Planned first-version behavior:
- Let the user enter latitude and longitude manually.
- Validate latitude (−90 to 90) and longitude (−180 to 180).
- Record the submission date and time.
- Store the image reference, coordinates, and detection information together.

> [!NOTE]
> Detecting damage in an image does **not** reveal where the image was taken. The first version uses manually entered coordinates. Automatic GPS access and image EXIF extraction are optional future improvements, not MVP requirements. Coordinates used with public sample images must be clearly labelled as demonstration data.

### 3. Interactive damage map

The application will display saved reports that have valid coordinates.

Planned first-version behavior:
- Display a map with a marker for each geolocated report.
- Show basic report details when a marker is selected.
- Exclude reports without valid coordinates.
- Refresh the map to show newly saved reports.

### 4. Possible duplicate identification

The application will flag reports that may describe the same road issue.

Planned first-version behavior:
- Compare a new report's coordinates with saved reports.
- Compare damage categories when available.
- Use a simple, documented distance threshold.
- Show a warning and a reference to the potentially matching report.

**Beginner-friendly scope:** start with location proximity and damage category. Image similarity, embeddings, and advanced machine learning are not required for the MVP. A match is only a warning for human review; reports must never be automatically deleted or merged.

## How the MVP will work

The initial end-to-end workflow is:

```mermaid
flowchart TD
    A["User uploads a road image"] --> B["Pretrained YOLO model"]
    B --> C["Display damage detections"]
    C --> D["User enters coordinates"]
    D --> E["Create structured report"]
    E --> F["Save report in SQLite"]
    F --> G["Check nearby reports for possible duplicates"]
    G --> H["Show report and any warning"]
    H --> I["Display geolocated report on map"]
```

The first implementation will connect components through straightforward Python functions. A separate API service is not required to make the initial workflow work.

## Technology stack

The team will learn and apply these technologies as the project develops. The stack is intentionally kept small for the first working version.

| Area | Initial technology | What it will be used for |
|---|---|---|
| Programming | Python | Main application logic |
| Version control | Git and GitHub | Collaboration, issues, branches, and code review |
| Object detection | Pretrained YOLO model | Detect supported road damage |
| Image processing | OpenCV | Read and prepare images when needed |
| Data handling | Python data structures; NumPy if needed | Handle detection and report data |
| Report storage | SQLite | Save and retrieve reports locally |
| User interface | Streamlit | Image upload, report forms, and results |
| Interactive map | Folium | Display report locations |

### Optional technologies — only when needed

| Technology | Possible purpose | When to consider it |
|---|---|---|
| FastAPI | Separate REST API and backend endpoints | If components need a dedicated API |
| Pandas | Tabular report analysis | If data handling becomes more complex |
| Pytest | Automated tests | As core functions are implemented |
| Docker | Reproducible packaging and deployment | After the local application works |
| PostgreSQL | Server-based database | If the project outgrows local SQLite storage |

We will not add tools just to make the stack look larger. The priority is a working, understandable application.

## Learning and implementation approach

The team has basic Python and Git/GitHub knowledge and introductory exposure to some other tools. No one is expected to know the entire stack before contributing.

For each component, the intended workflow is:

1. **Understand:** learn the concept and why the project needs it.
2. **Practice:** complete a small example outside the main application.
3. **Implement:** apply the concept to the relevant project task.
4. **Test and explain:** verify the result and understand the code well enough to explain it.

Tasks are documented as independent GitHub issues. They are not permanently assigned to specific team members, so the team can divide work as membership and availability change.

## Proposed report data

The report structure will be agreed on before the components are integrated. The following fields are a starting point:

| Field | Description |
|---|---|
| `id` | Unique report identifier |
| `created_at` | Submission date and time |
| `image_path` | Reference to the submitted image |
| `latitude`, `longitude` | User-provided location |
| `location_source` | For example, `user` or `demo` |
| `detections` | Detected damage labels, boxes, and confidence scores |
| `possible_duplicate_of` | Reference to a potentially matching report, if any |

Field names and storage details may change during implementation.

## Data and model

- **Model approach:** begin with a pretrained road-damage object detector. YOLO is the initial candidate, subject to checking model compatibility and supported classes.
- **Dataset:** public road-damage datasets such as [RDD2022](https://github.com/sekilab/RoadDamageDetector) may be used for sample testing. The final dataset, licence, class labels, and usage will be documented once selected.
- **Model training:** custom training and fine-tuning are outside the initial MVP requirements.
- **Model files:** large model weights should not be committed to Git. Document how to obtain the selected model and keep local weights out of version control.

## Testing and evaluation

The team will start with practical, repeatable checks:

| Component | Initial checks |
|---|---|
| Detection | Test valid road images, images without visible damage, and invalid files. |
| Reports | Test valid, invalid, and missing coordinates. |
| Storage | Save reports, restart the app, and confirm reports remain available. |
| Map | Confirm markers use the saved coordinates and invalid locations are excluded. |
| Duplicate check | Test one likely match and one clearly different report. |
| End-to-end | Complete the image-to-report-to-map workflow through the interface. |

Model accuracy and duplicate-detection metrics may be added when the team has a suitable labelled evaluation set. Results must be measured and reported honestly; they must not be claimed before testing.

## GitHub tasks

The implementation is tracked through these issues:

| Issue | Task |
|---|---|
| [#1 — Road Damage Detection](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/1) | Run a pretrained model on road images and return structured detections. |
| [#2 — Geotagged Damage Reports](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/2) | Create reports with manually entered, validated coordinates. |
| [#3 — Interactive Damage Map](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/3) | Display saved geolocated reports on a map. |
| [#4 — Duplicate Report Detection](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/4) | Flag possible duplicates using simple matching rules. |
| [#5 — Report Storage and Database](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/5) | Save and retrieve reports using SQLite. |
| [#6 — Dashboard and Application Integration](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/6) | Build the Streamlit interface and connect the MVP components. |
| [#7 — MVP Testing and Demo Preparation](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues/7) | Test the complete workflow and prepare a demo video of no more than five minutes. |

## Repository structure

The structure below is a proposed organization. Folders will be added as implementation progresses.

```text
.
├── app/
│   ├── detection/           # Image loading and damage detection
│   ├── reports/             # Report creation, storage, duplicate checks
│   ├── mapping/             # Map generation
│   └── main.py              # Application entry point
├── dashboard/               # Streamlit interface (if kept separate)
├── data/                    # Dataset documentation and sample metadata
├── models/                  # Model configuration and instructions (not weights)
├── tests/                   # Tests for implemented components
├── docs/
│   └── assets/              # Project visuals and diagrams
├── .gitignore
├── README.md
└── requirements.txt         # Dependencies selected during implementation
```

## Getting started

The application is still under development, so a complete run command will be added when the entry point and dependencies are ready.

**Prerequisites:** Git, Python 3.11 or later, and pip.

### 1. Clone the repository

```bash
git clone https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System.git
cd AI-Powered-Road-Inspection-Damage-Reporting-System
```

### 2. Create and activate a virtual environment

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

### 3. Install dependencies

A project-specific `requirements.txt` and run instructions will be added once the initial implementation and package choices are in place. Avoid installing every optional technology before it is needed.

## Roadmap and future extensions

| Milestone | Goal | Status |
|---|---|---|
| Project definition | Define the problem, MVP, and implementation issues | In progress |
| Damage detection | Run a pretrained model on road images | Planned |
| Report creation and storage | Save image, detections, and validated coordinates | Planned |
| Interactive map | Display saved geolocated reports | Planned |
| Duplicate identification | Flag likely matches for review | Planned |
| Integration and testing | Demonstrate the complete workflow | Planned |
| Agentic AI layer | Explore an agent that orchestrates working tools and explains its actions | Future |

### Possible future extensions

After the MVP is functional, the project may explore:
- Automatic GPS and image EXIF extraction.
- Image similarity for stronger duplicate suggestions.
- Damage severity assessment.
- Risk-aware maintenance prioritization.
- Budget-aware repair planning and crew allocation.
- FastAPI, Docker, and cloud deployment.
- An agentic layer that coordinates the detection, reporting, and duplicate-checking tools.

The Agentic AI track is part of the project's direction, but the team will first build and test the underlying capabilities. The agentic layer is not a prerequisite for the initial working MVP.

## Privacy and responsible use

Road photos and GPS coordinates can contain personal information.

- Images may show faces, licence plates, or private property. Consider blurring these before any public deployment.
- Location data should be used to locate reported road damage, not to track report submitters.
- Model predictions can be wrong. RoadRescue is intended to support human review, not replace professional inspection or maintenance decisions.
- Possible duplicate matches must remain reviewable by a person.

## Sustainability relevance

RoadRescue aims to support sustainable infrastructure by:
- Making reported road defects easier to locate and review.
- Reducing redundant review work through duplicate warnings.
- Organizing location-specific information for infrastructure teams.
- Supporting better-informed maintenance decisions as the project develops.

These are intended benefits; measurable impact requires testing and real-world validation.

## Project Team

RoadRescue is developed by a three-member student engineering team.

| Name | Responsibility | GitHub |
|---|---|---|
| **[Hanan Bahi](https://github.com/hananbahi527)** | Project Lead | [hananbahi527](https://github.com/hananbahi527) |
| **[Mohamed Ghrabawy](https://github.com/M-Ghrabawy)** | Project Team Member | [M-Ghrabawy](https://github.com/M-Ghrabawy) |
| **[Abdullah MoMasoud](https://github.com/AbdullahMoMasoud)** | Project Team Member | [AbdullahMoMasoud](https://github.com/AbdullahMoMasoud) |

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
