"""The specialists' page, served at /specialists.

Everything it draws lives in app/dashboard.py; this file exists so the page has
its own address, and app.py registers it.
"""

from app.dashboard import specialists_page

specialists_page()
