"""The citizen page, served at the app's root (/).

Everything it draws lives in app/dashboard.py; this file exists so the page has
its own address, and app.py registers it.
"""

from app.dashboard import citizen_page

citizen_page()
