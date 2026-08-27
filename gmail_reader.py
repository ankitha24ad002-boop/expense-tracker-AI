from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from bs4 import BeautifulSoup
import base64
import re
SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']

flow = InstalledAppFlow.from_client_secrets_file(
    'credentials.json',
    SCOPES
)
creds = flow.run_local_server(port=0)
service = build('gmail', 'v1', credentials=creds)

results = service.users().messages().list(
    userId='me',
    q='(credited OR debited OR spent OR received) from:(alerts@hdfcbank.net OR no-reply@okhdfcbank.com OR donotreply@icicibank.com OR update@axisbank.com)'
).execute()

messages = results.get('messages', [])

print("Total Emails:", len(messages))

for msg in messages[:10]:

    txt = service.users().messages().get(
        userId='me',
        id=msg['id']
    ).execute()

    payload = txt['payload']

    parts = payload.get("parts")
    data = ""
    if parts:
        for part in parts:
            if part['mimeType'] == 'text/plain':
                data = part['body'].get('data')
                break
    else:
        data = payload['body'].get('data')
    db.collection("expenses").add({
        "amount": float(amount),
        "category": category,
        "description": text[:100],
        "type": transaction_type
    })
    if data:
        html = base64.urlsafe_b64decode(data).decode('utf-8')
        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text()
        print(text[:1000])
        print("\n====================")
        print(text[:1000])
        amount_match = re.search(r'(?:Rs\.?|INR|₹)\s?([\d,]+)', text)

        if amount_match:

            amount = amount_match.group(1)

            lower = text.lower()

        if "credited" in lower:
            transaction_type = "income"

        elif "debited" in lower:
            transaction_type = "expense"

        else:
            transaction_type = "unknown"

        print("FULL EMAIL:")
        print(text)
        print("AMOUNT:", amount)
        print("TYPE:", transaction_type)