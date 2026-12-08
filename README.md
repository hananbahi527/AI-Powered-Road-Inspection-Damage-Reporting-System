<!-- Project banner -->
<p align="center">
  <img src="docs/assets/matab-banner.svg" alt="Matab — AI-Powered Road Inspection and Damage Reporting System" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System">
    <img src="https://img.shields.io/badge/Project-Matab-102A3A?style=for-the-badge" alt="Matab" />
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
> **Matab is under active development.** The local road-damage detection component is implemented; reporting, storage, maps, and the dashboard remain planned. Check the [GitHub issues](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues) for current implementation status.

---



## Overview

**Matab** is an AI-powered road inspection and damage-reporting system. It aims to make it easier to identify visible road defects, record where they are, and organize reports for review.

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

Matab aims to organize reports around image-based detection, location information, and duplicate warnings.

## MVP scope

The first version focuses on three core capabilities.

### 1. Road damage detection

The application accepts a local JPEG or PNG and runs a pretrained YOLOv8s model trained for road damage. The detector returns validated class IDs and names, confidence scores and pixel bounding boxes where supplied by the model, and can save an annotated PNG. Invalid files and model failures produce specific exceptions. The model loads once per configured weights path and runs on CPU, using CUDA when PyTorch reports it available. See [Road Damage Detection](#road-damage-detection) for installation and use.

The initial scope uses an existing pretrained model; training, fine-tuning, video, severity scoring, and dashboard work are outside this component.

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

This tree shows the directories and files currently tracked in the repository. Downloaded weights and generated output are local ignored files and are not shown.

```text
.
├── app/
│   ├── __init__.py
│   └── detection/
│       ├── __init__.py
│       └── detector.py
├── docs/
│   └── assets/
├── tests/
│   └── test_detection.py
├── .gitignore
├── README.md
└── requirements.txt         # Pinned detection dependencies
```

## Getting started

The repository currently provides the detector as an importable Python module. The setup and inference instructions below apply to that component; the dashboard and full reporting workflow are not implemented yet.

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

Install the pinned detection dependencies from `requirements.txt`. See [Road Damage Detection](#road-damage-detection) for the local inference example and model setup.

## Road Damage Detection

### Model and provenance

Matab uses **YOLOv8s (small)**, a single-stage object detector implemented with Ultralytics. The selected checkpoint is `yolov8s_best.pt` from the Hugging Face Space [ProjectRoadDamageDetection/Automated-Road-Damage-Detection](https://huggingface.co/spaces/ProjectRoadDamageDetection/Automated-Road-Damage-Detection/tree/46f34ae). That project documents a 640 × 640 input. The verified checkpoint is 22,523,114 bytes (SHA-256 `467779780996cddd6632c318c47f21003de76a2cba2c7f7489f1372f04ff5fa2`). The publisher marks the Space MIT and describes the project as MIT-licensed; the checkpoint has no separate license file, so this is the publisher's repository-level declaration rather than an independent grant attached to the binary. Do not redistribute the weights unless their provenance and terms are confirmed.

The checkpoint's actual class mapping is: ID 0 `D00-LongitudinalCrack`, ID 1 `D10-TransverseCrack`, ID 2 `D20-AlligatorCrack`, and ID 3 `D40-Pothole`. These correspond to longitudinal crack, transverse crack, alligator crack, and pothole. The result returns the exact label stored in the checkpoint, including its suffix.

The model was fine-tuned on RDD2022. The [RDD2022 challenge page](https://crddc2022.sekilab.global/data/) confirms the four challenge categories. The Figshare record lists CC BY 4.0, while the [dataset maintainers' repository](https://github.com/sekilab/RoadDamageDetector#license) lists CC BY-SA 4.0; follow the stricter share-alike terms unless the dataset authors clarify the difference. The inference framework, [Ultralytics](https://github.com/ultralytics/ultralytics/blob/main/LICENSE), is AGPL-3.0 licensed. Matab's original project code and documentation are released under AGPL-3.0-only; this project-level choice does not relicense third-party software, model weights, datasets, or sample images. The checkpoint's separate license status and the RDD2022 dataset's conflicting license records remain unresolved. Do not redistribute those assets until their applicable terms are confirmed. Review the full third-party notices before distributing or deploying the combined application.

This checkpoint is a research/MVP model, not a validated inspection authority. It can miss damage or produce false detections, particularly on images that differ from its training distribution. The publisher's demo does not provide independently verified performance measurements; Matab makes no accuracy claim.

### Setup and weights

Python 3.11 or later is required. Create a virtual environment and install dependencies:

**Windows PowerShell**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
New-Item -ItemType Directory -Force models | Out-Null
Invoke-WebRequest -Uri "https://huggingface.co/spaces/ProjectRoadDamageDetection/Automated-Road-Damage-Detection/resolve/46f34ae/yolov8s_best.pt" -OutFile "models/road_damage_yolov8s.pt"
```

If the Windows user-profile settings directory is read-only, set writable local cache paths before running inference:

```powershell
$env:YOLO_CONFIG_DIR = "$PWD/.cache/ultralytics"
$env:MPLCONFIGDIR = "$PWD/.cache/matplotlib"
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pytest -q
mkdir -p models
curl -L "https://huggingface.co/spaces/ProjectRoadDamageDetection/Automated-Road-Damage-Detection/resolve/46f34ae/yolov8s_best.pt" -o models/road_damage_yolov8s.pt
```

On Linux/macOS with read-only user-profile settings, use writable local cache paths:

```bash
export YOLO_CONFIG_DIR="$PWD/.cache/ultralytics"
export MPLCONFIGDIR="$PWD/.cache/matplotlib"
```

The downloaded weights stay in the ignored `models/` directory. Supply another compatible checkpoint with `model_path`. CPU inference is always supported; an NVIDIA GPU is used only when the installed PyTorch build reports CUDA available, and no GPU is required.

The real-model smoke check used `norway_road_test.jpg` and `Czech_000752.jpg` from the upstream Space's [examples directory](https://huggingface.co/spaces/ProjectRoadDamageDetection/Automated-Road-Damage-Detection/tree/e01177e/examples). They were downloaded to a temporary directory for verification only and are not included in this repository. Apply the underlying dataset terms described above.

### Python API

```python
from app.detection import detect_road_damage

result = detect_road_damage(
    "samples/road.jpg",
    model_path="models/road_damage_yolov8s.pt",
    output_dir="runs/detections",
)
print(result.to_dict())
```

For a local smoke run, replace `path/to/road.jpg` with a JPEG or PNG on your machine:

```powershell
$imagePath = "path/to/road.jpg"
python -c "import sys; from app.detection import detect_road_damage; print(detect_road_damage(sys.argv[1], model_path='models/road_damage_yolov8s.pt').to_dict())" $imagePath
$outputName = "{0}_annotated.png" -f [System.IO.Path]::GetFileNameWithoutExtension($imagePath)
Start-Process (Join-Path "runs/detections" $outputName)
```

```bash
image_path="path/to/road.jpg"
python -c 'import sys; from app.detection import detect_road_damage; print(detect_road_damage(sys.argv[1], model_path="models/road_damage_yolov8s.pt").to_dict())' "$image_path"
image_name="${image_path##*/}"
image_stem="${image_name%.*}"
open "runs/detections/${image_stem}_annotated.png"  # macOS; use xdg-open on Linux
```

The return value follows the proposed Matab report names `image_path` and `detections`, with image dimensions and the optional annotated image path alongside them. A detection has `class_id`, `class_name`, `confidence`, and `bbox`; confidence or boxes remain `null` if the model does not provide them. Boxes use integer pixel `xyxy` coordinates (`x1,y1` upper-left; `x2,y2` lower-right) in the original image dimensions. Coordinates outside the image are clipped; malformed or non-finite coordinates are rejected.

Example shape (values are illustrative, not a prediction):

```json
{
  "image_path": "samples/road.jpg",
  "image_width": 1280,
  "image_height": 720,
  "detections": [
    {"class_id": 3, "class_name": "D40-Pothole", "confidence": 0.91,
     "bbox": {"x1": 120, "y1": 80, "x2": 340, "y2": 260}}
  ],
  "annotated_image_path": "runs/detections/road_annotated.png"
}
```

An annotated PNG is saved by default. Its filename is the input image stem followed by `_annotated.png`, under `runs/detections/` by default. It contains the model's boxes, class names, and confidence values when available; a zero-detection result is saved as an unchanged visual copy. The source image is never overwritten. Pass `annotate=False` to skip writing. JPEG and PNG are supported; unsupported, empty, missing, unreadable, corrupt, or larger-than-40-megapixel images raise `ImageInputError`. Invalid confidence-threshold values raise `DetectionConfigurationError`. Missing weights raise `ModelWeightsError`; loading, inference, malformed output, and annotation failures have their own `DetectionError` subclasses. Failures are raised instead of being reported as an empty detection list.

The component has no dependency on Streamlit and does not create or persist a full report, coordinates, or database record. Its fields intentionally fit the proposed report's existing `image_path` and `detections` fields.

## Roadmap and future extensions

| Milestone | Goal | Status |
|---|---|---|
| Project definition | Define the problem, MVP, and implementation issues | In progress |
| Damage detection | Run a pretrained model on road images | Implemented; local tests pass |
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
- Model predictions can be wrong. Matab is intended to support human review, not replace professional inspection or maintenance decisions.
- Possible duplicate matches must remain reviewable by a person.

## Sustainability relevance

Matab aims to support sustainable infrastructure by:
- Making reported road defects easier to locate and review.
- Reducing redundant review work through duplicate warnings.
- Organizing location-specific information for infrastructure teams.
- Supporting better-informed maintenance decisions as the project develops.

These are intended benefits; measurable impact requires testing and real-world validation.

## Project Team

Matab is developed by a three-member student engineering team.

| Name | Responsibility | GitHub |
|---|---|---|
| **[Hanan Bahi](https://github.com/hananbahi527)** | Project Lead | [hananbahi527](https://github.com/hananbahi527) |
| **[Mohamed Ghrabawy](https://github.com/M-Ghrabawy)** | Project Team Member | [M-Ghrabawy](https://github.com/M-Ghrabawy) |
| **[Abdullah MoMasoud](https://github.com/AbdullahMoMasoud)** | Project Team Member | [AbdullahMoMasoud](https://github.com/AbdullahMoMasoud) |

## License

The original code and documentation contributed by the Matab team are licensed under **GNU Affero General Public License v3.0 only (AGPL-3.0-only)**. See the complete [LICENSE](LICENSE) file. Copyright © 2026 Matab contributors.

**Important third-party licensing notice:** This project-level license applies to the Matab team's original contributions; it does not change the licenses of third-party software, model weights, datasets, or sample images. Matab uses the Ultralytics YOLO runtime, which is itself licensed under AGPL-3.0. Ultralytics publishes its licensing requirements and guidance at [Ultralytics licensing](https://www.ultralytics.com/license) and [AGPL guidance](https://docs.ultralytics.com/help/contributing/#open-sourcing-your-yolo-project-under-agpl-30). The exact obligations for a distributed or hosted combined application can depend on how its components are combined and used; review those terms before deployment.

The selected checkpoint is published in a Hugging Face Space marked MIT at the Space level, but its weights do not have a separate license file. The RDD2022 dataset also has conflicting published license information: Figshare lists CC BY 4.0, while the dataset maintainers' repository lists CC BY-SA 4.0. These provenance questions remain unresolved. **Do not redistribute the checkpoint or dataset-derived materials until their applicable terms are confirmed.** Third-party assets remain subject to their own terms. See [Data and model](#data-and-model) and [Road Damage Detection — Model and provenance](#model-and-provenance).

## Project information

- **Repository:** [hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System)
- **Domain:** Computer Vision and Intelligent Infrastructure
- **Hackathon track:** Agentic AI & Autonomous Intelligent Systems
- **Theme:** Artificial Intelligence for Sustainable Innovation

---

<p align="center">
  <strong>Matab</strong><br />
  <sub>Building a clearer picture of road conditions through intelligent reporting.</sub>
</p>
