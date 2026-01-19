# app/core/firebase.py

import firebase_admin
from firebase_admin import credentials, messaging

_firebase_initialized = False

def init_firebase():
    global _firebase_initialized
    if not _firebase_initialized:
        cred = credentials.Certificate(
            "app/core/firebase-service-account.json"
        )
        firebase_admin.initialize_app(cred)
        _firebase_initialized = True


def send_fcm(token: str, title: str, body: str):
    init_firebase()

    message = messaging.Message(
        notification=messaging.Notification(
            title=title,
            body=body,
        ),
        token=token,
    )

    messaging.send(message)
