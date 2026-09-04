import logging
import requests
from datetime import datetime
from app.config import settings

logger = logging.getLogger("notifier")


def send_whatsapp_message(message: str) -> bool:
    """
    Sends a WhatsApp message by queuing it through the Chadi Universal gateway,
    and also forwards the event to the Chadi Universal Core API.
    """
    univ_url = getattr(settings, "CHADI_UNIVERSAL_API_URL", "").strip()
    univ_key = getattr(settings, "CHADI_UNIVERSAL_API_KEY", "").strip()
    chadi_key = getattr(settings, "CHADI_API_KEY", "").strip()
    phone = getattr(settings, "USER_PHONE_NUMBER", "").strip()

    whatsapp_success = False

    # 1. Dispatch WhatsApp Notification via Chadi Universal (or fallback to legacy Chadi)
    if univ_url and univ_key:
        api_key = univ_key
        base_url = univ_url.replace("/api/v1/events", "").rstrip("/")
        sendmsg_url = f"{base_url}/api/v1/sendmsg"
    else:
        api_key = chadi_key
        sendmsg_url = getattr(settings, "CHADI_API_URL", "http://localhost:3000/api/v1/sendmsg").strip()

    if not api_key or not phone:
        logger.warning("[NOTIFIER] Missing API key or USER_PHONE_NUMBER in environment variables.")
        whatsapp_success = False
    else:
        headers = {"x-api-key": api_key}
        params = {
            "channel": "whatsapp",
            "phone": phone,
            "msg": message,
            "timestamp": datetime.utcnow().isoformat(),
            "ttl": 1800,
        }
        print(f"[NOTIFIER] Routing WhatsApp notification via Chadi Gateway to {phone}...")
        try:
            response = requests.get(sendmsg_url, headers=headers, params=params, timeout=25, verify=False)
            if response.status_code in [200, 202]:
                print("[NOTIFIER] Successfully queued WhatsApp message via Chadi Gateway.")
                whatsapp_success = True
            else:
                logger.error(f"[NOTIFIER] WhatsApp Gateway rejected message. HTTP Status: {response.status_code}, Response: {response.text}")
                print(f"[WARNING] WhatsApp notification failed (HTTP {response.status_code}): {response.text}")
                whatsapp_success = False
        except Exception as e:
            logger.error(f"[NOTIFIER] Exception encountered connecting to WhatsApp Gateway: {e}")
            print(f"[WARNING] WhatsApp notification failed due to connection error: {e}")
            whatsapp_success = False

    # 2. Dispatch to Chadi Universal API (Mobile App Feed)
    if univ_url and univ_key:
        print("[NOTIFIER] Routing event to Chadi Universal API...")
        try:
            # Check if this is an actionable trade setup based on message content
            is_actionable = "ACTIONABLE" in message or "BUY CALL" in message or "SELL PUT" in message or "EXECUTION" in message.upper()
            
            payload = {
                "event_type": "TRADE_SIGNAL",
                "source": "options_predictions",
                "payload": {
                    "app_id": "options_predictions",
                    "title": "Options Trade Engine",
                    "body": message,
                    "action_required": is_actionable
                }
            }
            
            headers = {
                "x-api-key": univ_key,
                "Content-Type": "application/json"
            }
            
            events_url = univ_url if "/api/v1" in univ_url else f"{univ_url.rstrip('/')}/api/v1/events"
            resp = requests.post(events_url, json=payload, headers=headers, timeout=25)
            if resp.status_code in [200, 201, 202]:
                print("[NOTIFIER] Successfully sent to Chadi Universal API.")
            else:
                print(f"[WARNING] Chadi Universal API rejected message: HTTP {resp.status_code} - {resp.text}")
        except Exception as e:
            print(f"[WARNING] Chadi Universal notification failed: {e}")

    return whatsapp_success

