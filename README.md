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
> **Matab runs as a demo today.** The Streamlit app, report storage, the map, the duplicate warning and the specialist notification preview are implemented and run on a live deployment. It is a student hackathon MVP, not an inspection tool. What it does not do is listed under [Demo limits](#demo-limits). Check the [GitHub issues](https://github.com/hananbahi527/AI-Powered-Road-Inspection-Damage-Reporting-System/issues) for what is still open.

---

## What works today

- **Detection.** A JPEG or PNG goes through YOLOv8s trained on RDD2022 and comes back with damage classes, confidence scores and pixel boxes, plus an annotated image.
- **Report.** The citizen marks the spot on the map, or uses the browser's location button when the browser allows it, may add an optional comment, and sends the report. Coordinates are validated before saving.
- **Storage.** Each report is saved to a SQLite file (`matab.db`): id, timestamp, image reference, detections as JSON, latitude, longitude, duplicate flag and comment.
- **Specialists page.** A map of saved reports, a table with the comment column, a damage breakdown, and a duplicate warning for reports within 25 m that share a damage type. The page asks for an access code.
- **Notification preview.** The specialist message is assembled and shown on the page. It is not sent.
- **Priority by cost.** Reports are grouped into defects, and the defects are ranked by what they cost rather than by size: damage type, how many people reported it, how long it has been open, its status, the class of the road it sits on and how many schools, hospitals or clinics are within 300 m. The last two come from OpenStreetMap. Each row shows the factors behind its score.
- **Proof of repair.** When a specialist marks a defect fixed, the person holding the report number is asked one question on the tracking page - was it actually fixed? "Yes" closes the defect, "No, still broken" puts it back with the maintenance team, and both are recorded against the defect with a timestamp. The specialists' board says, per defect, whether the fix was confirmed, disputed, or not yet checked.
- **Languages.** English by default, Arabic one click away on the EN / عربي switch at the top of either page, with a right-to-left layout.

## Demo limits

- Reports live in the database `MATAB_DATABASE_URL` names: the live demo uses a Neon Postgres database, so reports, defects, status changes and their photos survive restarts. With nothing set the app falls back to a SQLite file on the machine running it, and on Streamlit Community Cloud that disk is temporary, so a restart starts from an empty one.
- The specialist notification is prepared, never sent. No mail server or bot token is configured, the addresses are placeholders, and the app says so on the page.
- The model weights are not in the repository. The app downloads the pinned checkpoint on first use and checks its size and SHA-256 before loading it, so the first run needs network access and takes a few seconds longer.
- Detection is a research model. It misses damage and produces false positives, and it is no substitute for a person looking at the road.
- The Specialists access code is a demo gate, not authentication.

## Deferred work

Known and deliberately left for after the demo:

- **Specialists access code.** `app.py` still falls back to a hardcoded code when `MATAB_SPECIALISTS_CODE` is not set. It should fail closed with a configuration error instead.
- **Abandoned uploads.** A photo uploaded and then never sent stays in its temp folder until the browser session ends; a new upload removes it, and a saved or failed one is removed straight away.
- **Duplicate record.** A report stores whether a possible duplicate exists, not which report matched it.
- **Database tests.** There is no dedicated `tests/test_database.py`; the app-flow tests exercise the storage path indirectly.
- **PR #13.** The separate map and duplicate modules from PR #13 are not integrated. This branch ships its own map and duplicate rule in `app/reporting/logic.py`.



## Overview

**Matab** is an AI-powered road inspection and damage-reporting system. It aims to make it easier to identify visible road defects, record where they are, and organize reports for review.

A user submits a road image, marks the location on the map, and receives a structured report. The MVP:

1. uses a pretrained computer-vision model to detect supported road damage,
2. saves the detection and location as a report,
3. displays geolocated reports on an interactive map, and
4. flags reports that may describe the same damage so a person can review them.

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

The initial scope uses an existing pretrained model; training, fine-tuning, video and severity scoring are outside it.

### 2. Geotagged damage reports

Each report connects the submitted image and detection result to a location.

First-version behavior:
- Let the user set the location by tapping the map, or with the browser's location button when it is available.
- Validate latitude (−90 to 90) and longitude (−180 to 180).
- Record the submission date and time.
- Store the image reference, coordinates, and detection information together.

> [!NOTE]
> Detecting damage in an image does **not** reveal where the image was taken. The location comes from the user: a tap on the map, or the browser's location button, which works only when the browser allows it and the page is served over HTTPS. EXIF extraction is not implemented. Coordinates used with public sample images must be clearly labelled as demonstration data.

### 3. Interactive damage map

The application displays saved reports that have valid coordinates.

First-version behavior:
- Display a map with a marker for each geolocated report.
- Show basic report details when a marker is selected.
- Exclude reports without valid coordinates.
- Refresh the map to show newly saved reports.

### 4. Possible duplicate identification

The application flags reports that may describe the same road issue.

First-version behavior:
- Compare a new report's coordinates with saved reports.
- Compare damage categories when available.
- Use a simple, documented distance threshold.
- Show a warning and a reference to the potentially matching report.

**Beginner-friendly scope:** start with location proximity and damage category. Image similarity, embeddings, and advanced machine learning are not required for the MVP. A match is only a warning for human review; reports must never be automatically deleted or merged.

### 5. Prioritising defects by what they cost

Ten photos of one pothole are ten reports and one defect, so the specialists' list is a list of defects. It is ordered by what each one costs, not by how big it looks:

```
score = severity × reports × age × status × road × people
```

| factor | what it is | values |
|---|---|---|
| severity | the damage family the model found | pothole or alligator crack 3, transverse crack 2, longitudinal crack 1 |
| reports | how many people reported the same defect | `1 + log2(reports)`, capped at 8 reports (so 1..4) |
| age | how long it has been open | `1 + min(days, 30) / 30 × 0.5` (so 1..1.5) |
| status | where it is in the repair lifecycle | verified 1.1, new 1.0, assigned 0.7, fixed 0.2, confirmed and rejected 0 |
| road | the class of the road it sits on | motorway 1.6, trunk 1.5, primary 1.35, secondary 1.2, tertiary 1.1, unclassified and residential 0.9, living street 0.85, service 0.8 |
| people | schools, hospitals and clinics nearby | `1 + 0.15` each within 300 m, capped at three (so 1..1.45) |

The first four factors are what we know about the damage. The last two are what the place costs, and they are the part no other road-reporting app ranks by.

**Where the two cost factors come from.** There is no traffic feed for Egyptian roads, so the road class is the stand-in for how many vehicles a road carries - a motorway carries more than a residential street - and the nearby places are the stand-in for who is affected. Both are read from OpenStreetMap, through two public services:

- the road class, from Nominatim's reverse geocoding at street level (`app/reporting/osm_exposure.py`);
- the schools, kindergartens, colleges, universities, hospitals, clinics and doctors' surgeries within 300 m, from the Overpass API, falling back to the OpenStreetMap API's own map call when the Overpass instances are down.

Nominatim asks for at most one request a second, so each defect is asked once and the answer is kept on its row in the database for a week. That also means an OpenStreetMap outage cannot change a ranking that was already worked out.

**When a fact cannot be found.** A road we cannot identify, a class we do not rank, a lookup that failed: that factor is the neutral 1.0, and the card prints which defects were scored without it. Nothing is ranked up on a guess, and the same numbers appear in the CSV export.

Every row carries the factors behind its score, so the ranking can be defended in one line: *"this pothole is first because it is on a trunk road outside two schools, five people reported it and it has been open for 20 days."*

The multipliers are a documented MVP choice, not a measured model; they are in one place, `app/reports/defects.py`.

## How the MVP will work

The initial end-to-end workflow is:

```mermaid
flowchart TD
    A["User uploads a road image"] --> B["Pretrained YOLO model"]
    B --> C["Display damage detections"]
    C --> D["User marks the spot on the map"]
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

The report structure the app stores today:

| Field | Description |
|---|---|
| `report_id` | Unique report identifier |
| `timestamp` | Submission date and time |
| `image_path` | Reference to the submitted image |
| `latitude`, `longitude` | Location the user set on the map, validated before saving |
| `detections` | Detected damage labels, boxes and confidence scores, stored as JSON |
| `comment` | Optional note from the citizen, at most 500 characters, nullable |
| `is_duplicate` | Flag set when a nearby report shares a damage type |

Field names and storage details may change as the project develops.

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
│   ├── detection/
│   │   ├── __init__.py
│   │   └── detector.py          # YOLOv8s wrapper: load, infer, annotate
│   ├── reporting/
│   │   ├── __init__.py
│   │   └── logic.py             # map html, duplicate rule, checkpoint download
│   ├── geolocate.py             # optional device location button
│   ├── geolocate_asset/
│   │   └── index.html           # the button component the browser runs
│   ├── i18n.py                  # every string, English and Arabic
│   └── notifications.py         # builds the specialist message
├── docs/
│   └── assets/
├── tests/                       # detector, reporting, config, notifications,
│                                # languages, geolocation and the app flow
├── app.py                       # Streamlit app: citizen page and specialists page
├── config.py                    # channels and specialists, from env or secrets
├── database.py                  # SQLite storage for reports
├── packages.txt                 # system libraries for the detector on Debian
├── secrets.toml.example         # every optional setting, all off by default
├── README-DASHBOARD.md          # build notes for the dashboard package (Arabic)
├── .github/workflows/tests.yml
├── .gitignore
├── LICENSE
├── README.md
└── requirements.txt             # pinned detection and dashboard dependencies
```

## Getting started

The repository provides two things: the Streamlit app (`app.py`) and the detector as an importable Python module (`app/detection/detector.py`). The steps below set up both; [Road Damage Detection](#road-damage-detection) covers using the detector on its own.

**Prerequisites:** Git, Python 3.11 or later, and pip. On Debian or Ubuntu the detector also needs two system libraries, listed in `packages.txt` (`libgl1`, `libglib2.0-0`).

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

```bash
python -m pip install -r requirements.txt
```

`requirements.txt` pins both stacks: Ultralytics, PyTorch and Pillow for detection, Streamlit, Folium and streamlit-folium for the app.

### 4. Run the app

```bash
streamlit run app.py
```

That opens the citizen page. The first run downloads the checkpoint described under [Model and provenance](#model-and-provenance) into `models/`, checks its size and SHA-256, then loads it. Uploaded photos and the SQLite file (`matab.db`) are written next to the app and are gitignored.

Optional settings, all off by default:

- `MATAB_DB_PATH` moves the SQLite file.
- `MATAB_SPECIALISTS_CODE` sets the access code on the Specialists page. Without it the app falls back to a demo code written in `app.py`.
- The upload limit is 20 MB per photo, checked before the photo is processed (see `app/reporting/uploads.py`).
- `MATAB_CHANNEL_EMAIL`, `MATAB_CHANNEL_TELEGRAM` and the matching keys switch on real mail or bot delivery. `secrets.toml.example` lists every key: copy it to `.streamlit/secrets.toml`, or paste the same content into the app's Secrets box on Streamlit Community Cloud. With nothing set, the dashboard is the only destination and the message stays prepared.

### 5. Run the tests

```bash
python -m pytest
```

The suite covers the detector's error paths and result parsing, the reporting logic and duplicate rule, the configuration loader, the notification builder, both languages, the geolocation helper, and the app flow. Five flow tests need the checkpoint and a real road photo; they skip when the weights are absent.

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

The detector component itself has no dependency on Streamlit and does not create or persist a report, coordinates, or database record. Its fields intentionally fit the proposed report's existing `image_path` and `detections` fields.

## Roadmap and future extensions

| Milestone | Goal | Status |
|---|---|---|
| Project definition | Define the problem, MVP, and implementation issues | In progress |
| Damage detection | Run a pretrained model on road images | Implemented; runs on the live app |
| Report creation and storage | Save image, detections, and validated coordinates | Implemented; the live app uses Postgres, and each photo is stored with its report |
| Interactive map | Display saved geolocated reports | Implemented |
| Duplicate identification | Flag likely matches for review | Implemented; 25 m and the same damage type |
| Integration and testing | Demonstrate the complete workflow | Working demo; see [Demo limits](#demo-limits) |
| Agentic AI layer | Explore an agent that orchestrates working tools and explains its actions | Future |

### Possible future extensions

After the MVP is functional, the project may explore:
- Image EXIF extraction (the browser location button already covers the device case).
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
