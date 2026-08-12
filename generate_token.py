import os
import json
from google_auth_oauthlib.flow import InstalledAppFlow

CLIENT_SECRETS_FILE = "desktop_client.json"

SCOPES = ['https://www.googleapis.com/auth/drive.file', 'https://www.googleapis.com/auth/drive']

def main():
    if not os.path.exists(CLIENT_SECRETS_FILE):
        print(f"Error: {CLIENT_SECRETS_FILE} tidak ditemukan!")
        return
    
    with open(CLIENT_SECRETS_FILE) as f:
        client_config = json.load(f)
    
    client_data = client_config.get("web") or client_config.get("installed")
    
    installed_config = {
        "installed": {
            "client_id": client_data["client_id"],
            "client_secret": client_data["client_secret"],
            "auth_uri": client_data["auth_uri"],
            "token_uri": client_data["token_uri"],
            "redirect_uris": ["http://localhost", "urn:ietf:wg:oauth:2.0:oob"]
        }
    }
    
    print("Membuka browser untuk otorisasi Google...")
    
    flow = InstalledAppFlow.from_client_config(installed_config, scopes=SCOPES)
    creds = flow.run_local_server(port=0)

    with open('token.json', 'w') as token_file:
        token_file.write(creds.to_json())
        
    print("Berhasil! File 'token.json' telah dibuat.")
    print("Sekarang website dapat mengupload file secara otomatis!")

if __name__ == '__main__':
    main()
