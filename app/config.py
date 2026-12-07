PROJECT_NAME = "Matabb"

# Flexible lookup keys for report dictionaries
ID_KEYS = ("report_id", "id", "damage_id")
LAT_KEYS = ("latitude", "lat", "y")
LON_KEYS = ("longitude", "lon", "lng", "x")
CLASS_KEYS = ("damage_type", "class_name", "type", "label", "classes")
CONF_KEYS = ("confidence", "conf", "score")
TIME_KEYS = ("timestamp", "created_at", "time", "date")

# Duplicate detection settings
DUPLICATE_DISTANCE_THRESHOLD_METERS = 30.0
EARTH_RADIUS_METERS = 6371000.0

# Default map settings
DEFAULT_MAP_CENTER = (29.9792, 31.1342)
DEFAULT_MAP_ZOOM = 15

# Free map tile layers (no API key required)
MAP_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
MAP_TILES_ATTR = "Esri"
SATELLITE_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
SATELLITE_TILES_ATTR = "Esri Satellite"

# Marker colors by damage class in Folium
DAMAGE_COLORS = {
    "pothole": "red",
    "crack": "orange",
    "bump": "purple",
    "flood": "darkblue",
}
DEFAULT_MARKER_COLOR = "blue"