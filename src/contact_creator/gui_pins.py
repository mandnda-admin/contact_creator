"""Pin GUI deps to versions known-good on Windows personal installs."""

# Streamlit 1.57+ uses Starlette/Uvicorn. starlette 1.4.0 requires
# GZipResponder(..., thread_minimum_size=...) which Streamlit does not pass yet
# → TypeError / browser Connection 500.
# Stay on Tornado-era Streamlit and keep starlette below 1.4.
STREAMLIT = "streamlit>=1.37.0,<1.57"
STARLETTE = "starlette>=0.37,<1.4"
TZDATA = "tzdata>=2024.1"

GUI_PINS = (STREAMLIT, STARLETTE, TZDATA)
