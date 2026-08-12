import requests
import json
session = requests.Session()
response = session.get("http://localhost:8000/accounts/login/")
csrf_token = session.cookies['csrftoken']
