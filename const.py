"""Constants for Inverclyde Bin Collections integration."""

DOMAIN = "inverclyde_bins"

CONF_POSTCODE = "postcode"

# The server's known IP address — used to bypass DNS resolution, which can fail
# inside Docker containers for .gov.uk domains.
SERVER_HOST = "maps.inverclyde.gov.uk"
SERVER_IP = "194.81.222.110"

BASE_URL = f"https://{SERVER_HOST}/noticeboard8"
QUICKSEARCH_URL = f"{BASE_URL}/quicksearch.asmx/GetMoreResults"
LOCAL_KNOWLEDGE_URL = f"{BASE_URL}/LocalKnowledge.asmx/AboutTheLocationForOverlay"

# The overlay number for bin collections on the Inverclyde noticeboard
BIN_OVERLAY_NO = 20
# The local knowledge ID for the Inverclyde noticeboard
LOCAL_KNOWLEDGE_ID = 3
# QuickSearch ID for address search
SEARCH_ID = 7

UPDATE_INTERVAL_HOURS = 12

# Attribute names returned by the API
ATTR_UPLIFT_DAY = "uplift_day"
ATTR_TOP_BIN_DATE = "top_bin_date2"
ATTR_BOTTOM_BIN_DATE = "bottom_bin_date2"
ATTR_TOP_BIN_GRAPHIC = "top_bin_graphic"
ATTR_BOTTOM_BIN_GRAPHIC = "bottom_bin_graphic"

# Sensor names
SENSOR_NEXT_COLLECTION = "next_collection"
SENSOR_FOLLOWING_COLLECTION = "following_collection"
